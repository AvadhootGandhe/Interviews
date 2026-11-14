"""The LLM seam.

Agents depend only on the `LLM` protocol. Two adapters satisfy it:
  - LangChainAdapter: any real provider through LangChain's ChatLiteLLM, chosen
    purely by a model string.
  - FakeLLM: scripted responses (no network).
"""
from __future__ import annotations

import json
import re
import warnings
from typing import Any, Callable, Protocol


# LangChain's with_retry only accepts `initial` for the first wait, which tenacity now
# calls deprecated (in favour of `multiplier`, which LangChain drops). Same waits; quiet it.
warnings.filterwarnings("ignore", message="The 'initial' parameter is deprecated", category=DeprecationWarning)


class LLMError(Exception):
    """The model could not be reached or gave an unusable reply."""


class LLMFormatError(LLMError):
    """The model replied, but not with valid JSON."""


class LLM(Protocol):
    def complete(
        self,
        system: str,
        messages: list[dict],
        json_schema: dict | None = None,
    ) -> str | dict:
        """Return text, or a parsed dict when `json_schema` is given.

        messages: [{"role": "user" | "assistant", "content": str}], first one "user".
        Raises LLMError (provider failure) or LLMFormatError (bad JSON after a retry).
        """
        ...


def extract_json(text: str) -> dict:
    """Pull a JSON object out of model text (handles ```json fences and chatter)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    try:
        data = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise LLMFormatError("No JSON object in model reply") from None
        try:
            data = json.loads(text[start : end + 1])
        except ValueError as exc:
            raise LLMFormatError(f"Invalid JSON in model reply: {exc}") from None
    if not isinstance(data, dict):
        raise LLMFormatError("Model reply JSON is not an object")
    return data


def _text(message: Any) -> str:
    """The reply's text. A list of parts (some providers) is joined; blank is an error."""
    content = getattr(message, "content", None)
    if isinstance(content, list):
        content = "".join(
            p if isinstance(p, str) else str(p.get("text", "")) if isinstance(p, dict) else ""
            for p in content
        )
    if not isinstance(content, str) or not content.strip():
        raise LLMError("Model returned an empty reply")
    return content


class LangChainAdapter:
    """Any real provider through LangChain's ChatLiteLLM, chosen purely by a model string.

    Provider retries and the JSON repair turn are LangChain runnables (see app/chains.py).
    """

    def __init__(
        self,
        model: str,
        temperature: float = 0.0,
        *,
        max_tokens: int = 1500,
        timeout: float = 60,
        retries: int = 2,
        api_key: str | None = None,
        chat_model: Any = None,
        name: str = "llm",
    ) -> None:
        from langchain_core.runnables import RunnableLambda

        from .chains import to_lc_messages

        self.model = model
        # Own key for this agent; None means LiteLLM reads the provider key from the env.
        self._key = {"api_key": api_key} if api_key else {}
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.retries = retries
        if chat_model is None:
            import litellm  # imported lazily so tests run without a provider
            from langchain_litellm import ChatLiteLLM

            litellm.drop_params = True  # ignore params a given model rejects
            # max_retries=0: retries come only from with_retry below, never stacked.
            chat_model = ChatLiteLLM(
                model=model, temperature=temperature, max_tokens=max_tokens,
                request_timeout=timeout, max_retries=0, **self._key,
            )
        self.chat_model = chat_model

        call = (
            RunnableLambda(lambda x: to_lc_messages(x["system"], x["messages"]))
            | chat_model
            | RunnableLambda(_text)
        )
        if retries > 0:  # waits 0.6 s, then 1.2 s, ... (no jitter)
            call = call.with_retry(
                stop_after_attempt=retries + 1,
                wait_exponential_jitter=True,
                exponential_jitter_params={"initial": 0.6, "exp_base": 2, "jitter": 0},
            )
        self._chain = call.with_config(run_name=name)

    def complete(
        self,
        system: str,
        messages: list[dict],
        json_schema: dict | None = None,
    ) -> str | dict:
        if json_schema is None:
            return self._call(system, messages)

        from langchain_core.runnables import RunnableLambda

        from .chains import BadJSON

        # Provider-agnostic JSON: put the schema in the prompt, parse the text.
        system = (
            f"{system}\n\nReturn ONLY one JSON object matching this JSON Schema. "
            f"No prose, no markdown fences.\n{json.dumps(json_schema)}"
        )

        def first(x: dict) -> dict:
            text = self._call(x["system"], x["messages"])
            try:
                return extract_json(text)
            except LLMFormatError as exc:
                raise BadJSON(str(exc), text) from None

        def repair(x: dict) -> dict:  # one corrective turn that shows the model its bad reply
            retry = [
                *x["messages"],
                {"role": "assistant", "content": x["error"].text},
                {"role": "user", "content": "That was not valid JSON. Return only valid JSON matching the schema."},
            ]
            return extract_json(self._call(x["system"], retry))

        chain = RunnableLambda(first).with_fallbacks(
            [RunnableLambda(repair)], exceptions_to_handle=(BadJSON,), exception_key="error"
        )
        return chain.invoke({"system": system, "messages": list(messages)})

    def _call(self, system: str, messages: list[dict]) -> str:
        try:
            return self._chain.invoke({"system": system, "messages": messages})
        except Exception as exc:  # provider SDKs raise many types; the last attempt's error
            raise LLMError(f"Model call failed: {exc}") from exc


class FakeLLM:
    """Scripted adapter. Each item is a str, a dict, an Exception (raised), or a
    callable (system, messages, json_schema) -> str | dict."""

    def __init__(self, responses: list[Any]) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []

    def complete(
        self,
        system: str,
        messages: list[dict],
        json_schema: dict | None = None,
    ) -> str | dict:
        self.calls.append({"system": system, "messages": messages, "json_schema": json_schema})
        if not self._responses:
            raise RuntimeError("FakeLLM script exhausted")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(system, messages, json_schema)
        return item
