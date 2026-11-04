"""The LLM seam.

Agents depend only on the `LLM` protocol. Two adapters satisfy it:
  - LiteLLMAdapter: any real provider, chosen purely by a model string.
  - FakeLLM: scripted responses for tests (no network).
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Protocol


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


class LiteLLMAdapter:
    def __init__(
        self,
        model: str,
        temperature: float = 0.0,
        *,
        max_tokens: int = 1500,
        timeout: float = 60,
        retries: int = 2,
        api_key: str | None = None,
        completion_fn: Callable[..., Any] | None = None,
    ) -> None:
        self.model = model
        # Own key for this agent; None means LiteLLM reads the provider key from the env.
        self._key = {"api_key": api_key} if api_key else {}
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.retries = retries
        if completion_fn is None:
            import litellm  # imported lazily so tests run without it

            litellm.drop_params = True  # ignore params a given model rejects
            completion_fn = litellm.completion
        self._completion = completion_fn

    def complete(
        self,
        system: str,
        messages: list[dict],
        json_schema: dict | None = None,
    ) -> str | dict:
        if json_schema is None:
            return self._call(system, messages)

        # Provider-agnostic JSON: put the schema in the prompt, parse the text.
        system = (
            f"{system}\n\nReturn ONLY one JSON object matching this JSON Schema. "
            f"No prose, no markdown fences.\n{json.dumps(json_schema)}"
        )
        text = self._call(system, messages)
        try:
            return extract_json(text)
        except LLMFormatError:
            retry = [
                *messages,
                {"role": "assistant", "content": text},
                {"role": "user", "content": "That was not valid JSON. Return only valid JSON matching the schema."},
            ]
            return extract_json(self._call(system, retry))

    def _call(self, system: str, messages: list[dict]) -> str:
        payload = [{"role": "system", "content": system}, *messages]
        last: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                response = self._completion(
                    model=self.model,
                    messages=payload,
                    temperature=self.temperature,
                    max_tokens=self.max_tokens,
                    timeout=self.timeout,
                    **self._key,
                )
                text = response.choices[0].message.content
                if text and text.strip():
                    return text
                last = LLMError("Model returned an empty reply")
            except Exception as exc:  # provider SDKs raise many types
                last = exc
            if attempt < self.retries:
                time.sleep(0.6 * (attempt + 1))
        raise LLMError(f"Model call failed: {last}") from last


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
