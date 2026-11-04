from types import SimpleNamespace

import pytest

from app.llm import FakeLLM, LiteLLMAdapter, LLMError, LLMFormatError, extract_json


def reply(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


def test_extract_json_handles_fences_and_chatter():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! {"a": 2} hope that helps') == {"a": 2}
    with pytest.raises(LLMFormatError):
        extract_json("no json here")


def test_json_mode_retries_once_on_bad_json():
    calls = []

    def fn(**kw):
        calls.append(kw)
        return reply("oops" if len(calls) == 1 else '{"ok": true}')

    llm = LiteLLMAdapter("x/y", completion_fn=fn)
    assert llm.complete("sys", [{"role": "user", "content": "hi"}], {"type": "object"}) == {"ok": True}
    assert len(calls) == 2
    assert "JSON Schema" in calls[0]["messages"][0]["content"]


def test_bad_json_twice_raises_format_error():
    llm = LiteLLMAdapter("x/y", completion_fn=lambda **kw: reply("nope"))
    with pytest.raises(LLMFormatError):
        llm.complete("sys", [{"role": "user", "content": "hi"}], {"type": "object"})


def test_provider_errors_are_retried_then_raised(monkeypatch):
    monkeypatch.setattr("app.llm.time.sleep", lambda s: None)
    n = {"c": 0}

    def fn(**kw):
        n["c"] += 1
        raise ConnectionError("down")

    llm = LiteLLMAdapter("x/y", retries=2, completion_fn=fn)
    with pytest.raises(LLMError):
        llm.complete("sys", [{"role": "user", "content": "hi"}])
    assert n["c"] == 3


def test_fake_llm_scripts_and_records():
    f = FakeLLM(["a", {"k": 1}, ValueError("boom")])
    assert f.complete("s", []) == "a"
    assert f.complete("s", []) == {"k": 1}
    with pytest.raises(ValueError):
        f.complete("s", [])
    assert len(f.calls) == 3


def test_adapter_sends_its_own_api_key_only_when_set():
    from types import SimpleNamespace

    from app.llm import LiteLLMAdapter

    seen = []

    def fake_completion(**kwargs):
        seen.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])

    LiteLLMAdapter("gemini/x", api_key="key-a", completion_fn=fake_completion).complete("s", [])
    LiteLLMAdapter("gemini/x", completion_fn=fake_completion).complete("s", [])
    assert seen[0]["api_key"] == "key-a"
    assert "api_key" not in seen[1]  # falls back to the provider key in the env
