"""LangChain building blocks for the model calls: message conversion and the retry loops.

Every loop around a model call (provider retries, JSON repair, validate-and-retry,
the report's rewrite) is a LangChain runnable built from these helpers. Each one
wraps `LLM.complete`, so the calls, their order and their count stay the same.
"""
from __future__ import annotations

from typing import Any, Callable

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable, RunnableLambda

from .llm import LLMFormatError


def to_lc_messages(system: str, messages: list[dict]) -> list[BaseMessage]:
    """The seam's {"role", "content"} dicts as LangChain messages, system first."""
    out: list[BaseMessage] = [SystemMessage(content=system)]
    for m in messages:
        cls = AIMessage if m["role"] == "assistant" else HumanMessage
        out.append(cls(content=m["content"]))
    return out


def retrying(
    fn: Callable[[Any], Any], *, attempts: int, on: tuple[type[BaseException], ...]
) -> Runnable:
    """Run fn up to `attempts` times, retrying at once on the given errors only.

    Any other error passes straight through; the last attempt's error is re-raised.
    """
    return RunnableLambda(fn).with_retry(
        retry_if_exception_type=on, stop_after_attempt=attempts, wait_exponential_jitter=False
    )


class BadJSON(LLMFormatError):
    """A reply that was not a JSON object; keeps the text so the repair turn can show it."""

    def __init__(self, message: str, text: str) -> None:
        super().__init__(message)
        self.text = text
