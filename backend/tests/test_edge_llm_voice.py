"""Edge cases for the LLM seam (app/llm.py) and voice seam (app/voice.py)."""
import json
from types import SimpleNamespace

import httpx
import pytest

from app.config import Settings
from app.llm import FakeLLM, LiteLLMAdapter, LLMError, LLMFormatError, extract_json
from app.main import default_llms, default_voice
from app.voice import DeepgramVoice, FakeVoice, VoiceError, split_for_speech

MSG = [{"role": "user", "content": "hi"}]


def reply(text):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr("app.llm.time.sleep", lambda s: None)


# ---- extract_json ----------------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ('{"a": 1}', {"a": 1}),
    ('  \n{"a": 1}\n ', {"a": 1}),
    ('```\n{"a": 1}\n```', {"a": 1}),
    ('```JSON\n{"a": 1}\n```', {"a": 1}),  # upper-case tag: brace fallback
    ('Here you go:\n```json\n{"a": {"b": [1, 2]}}\n```\nDone.', {"a": {"b": [1, 2]}}),
    ('{"text": "has } brace"}', {"text": "has } brace"}),
    ('{"u": "नमस्ते 👋"}', {"u": "नमस्ते 👋"}),
    ('prefix {"a": 1} suffix', {"a": 1}),
])
def test_extract_json_accepts(text, expected):
    assert extract_json(text) == expected


@pytest.mark.parametrize("text", [
    "", "   ", "no json", "[1, 2]", '"string"', "42", "null", "{", "}", "} {",
    "{not: valid}", '```json\n[1]\n```',
])
def test_extract_json_rejects(text):
    with pytest.raises(LLMFormatError):
        extract_json(text)


def test_extract_json_two_objects_is_a_format_error():
    """Two objects in one reply: the outer slice is not valid JSON, so the adapter retries."""
    with pytest.raises(LLMFormatError):
        extract_json('{"a": 1} or maybe {"b": 2}')


def test_format_error_is_an_llm_error():
    assert issubclass(LLMFormatError, LLMError)


# ---- LiteLLMAdapter -------------------------------------------------------

@pytest.mark.parametrize("content", [None, "", "   ", "\n\t"])
def test_empty_replies_are_retried_then_raise(content):
    n = {"c": 0}

    def fn(**kw):
        n["c"] += 1
        return reply(content)

    with pytest.raises(LLMError, match="empty reply"):
        LiteLLMAdapter("x/y", retries=2, completion_fn=fn).complete("s", MSG)
    assert n["c"] == 3


def test_empty_then_good_reply_recovers():
    replies = iter([reply(""), reply("ok")])
    assert LiteLLMAdapter("x/y", completion_fn=lambda **kw: next(replies)).complete("s", MSG) == "ok"


@pytest.mark.parametrize("bad", [
    SimpleNamespace(choices=[]),
    SimpleNamespace(),
    None,
])
def test_malformed_provider_responses_become_llm_error(bad):
    with pytest.raises(LLMError):
        LiteLLMAdapter("x/y", retries=1, completion_fn=lambda **kw: bad).complete("s", MSG)


def test_retries_zero_means_one_call_and_no_sleep(monkeypatch):
    slept = []
    monkeypatch.setattr("app.llm.time.sleep", slept.append)
    n = {"c": 0}

    def fn(**kw):
        n["c"] += 1
        raise TimeoutError("slow")

    with pytest.raises(LLMError, match="slow"):
        LiteLLMAdapter("x/y", retries=0, completion_fn=fn).complete("s", MSG)
    assert n["c"] == 1 and slept == []


def test_backoff_grows_between_attempts(monkeypatch):
    slept = []
    monkeypatch.setattr("app.llm.time.sleep", slept.append)

    def fn(**kw):
        raise ConnectionError("down")

    with pytest.raises(LLMError):
        LiteLLMAdapter("x/y", retries=2, completion_fn=fn).complete("s", MSG)
    assert slept == [0.6, 1.2]  # no sleep after the last attempt


def test_error_chain_keeps_the_provider_exception():
    def fn(**kw):
        raise ConnectionError("down")

    with pytest.raises(LLMError) as info:
        LiteLLMAdapter("x/y", retries=0, completion_fn=fn).complete("s", MSG)
    assert isinstance(info.value.__cause__, ConnectionError)


def test_call_passes_model_settings_and_system_first():
    seen = []

    def fn(**kw):
        seen.append(kw)
        return reply("ok")

    LiteLLMAdapter("p/m", 0.3, max_tokens=99, timeout=7, completion_fn=fn).complete("SYS", MSG)
    kw = seen[0]
    assert kw["model"] == "p/m" and kw["temperature"] == 0.3
    assert kw["max_tokens"] == 99 and kw["timeout"] == 7
    assert kw["messages"][0] == {"role": "system", "content": "SYS"} and kw["messages"][1:] == MSG


def test_blank_api_key_is_not_sent():
    seen = []

    def fn(**kw):
        seen.append(kw)
        return reply("ok")

    LiteLLMAdapter("p/m", api_key="", completion_fn=fn).complete("s", MSG)
    assert "api_key" not in seen[0]


def test_json_mode_retry_shows_the_model_its_bad_reply():
    seen = []

    def fn(**kw):
        seen.append(kw)
        return reply("not json" if len(seen) == 1 else '{"ok": 1}')

    LiteLLMAdapter("p/m", completion_fn=fn).complete("s", MSG, {"type": "object"})
    retry = seen[1]["messages"]
    assert retry[-2] == {"role": "assistant", "content": "not json"}
    assert "not valid JSON" in retry[-1]["content"]


def test_json_mode_array_reply_is_retried():
    replies = iter([reply("[1, 2]"), reply('{"ok": true}')])
    llm = LiteLLMAdapter("p/m", completion_fn=lambda **kw: next(replies))
    assert llm.complete("s", MSG, {"type": "object"}) == {"ok": True}


def test_json_mode_provider_failure_on_retry_is_llm_error():
    calls = {"n": 0}

    def fn(**kw):
        calls["n"] += 1
        if calls["n"] == 1:
            return reply("not json")
        raise ConnectionError("down")

    with pytest.raises(LLMError) as info:
        LiteLLMAdapter("p/m", retries=0, completion_fn=fn).complete("s", MSG, {"type": "object"})
    assert not isinstance(info.value, LLMFormatError)


def test_json_mode_does_not_mutate_callers_messages():
    msgs = [{"role": "user", "content": "hi"}]
    replies = iter([reply("bad"), reply("{}")])
    LiteLLMAdapter("p/m", completion_fn=lambda **kw: next(replies)).complete("s", msgs, {"type": "object"})
    assert msgs == [{"role": "user", "content": "hi"}]


def test_json_mode_puts_schema_in_system_prompt():
    seen = []

    def fn(**kw):
        seen.append(kw)
        return reply("{}")

    schema = {"type": "object", "properties": {"zzz": {"type": "string"}}}
    LiteLLMAdapter("p/m", completion_fn=fn).complete("BASE", MSG, schema)
    system = seen[0]["messages"][0]["content"]
    assert system.startswith("BASE") and json.dumps(schema) in system


# ---- FakeLLM ---------------------------------------------------------------

def test_fake_llm_exhausted_raises():
    f = FakeLLM([])
    with pytest.raises(RuntimeError, match="exhausted"):
        f.complete("s", MSG)
    assert len(f.calls) == 1


def test_fake_llm_callable_receives_arguments():
    f = FakeLLM([lambda system, messages, schema: {"sys": system, "n": len(messages), "schema": schema}])
    assert f.complete("S", MSG, {"x": 1}) == {"sys": "S", "n": 1, "schema": {"x": 1}}


def test_fake_llm_does_not_share_its_script():
    script = ["a"]
    f = FakeLLM(script)
    f.complete("s", MSG)
    assert script == ["a"]


# ---- key routing in main ---------------------------------------------------

def test_default_llms_routes_models_and_keys():
    s = Settings(_env_file=None, interviewer_model="i/m", evaluator_model="e/m", report_model="r/m",
                 interviewer_api_key="KI", evaluator_api_key="KE")
    interviewer, evaluator, reporter = default_llms(s)
    assert (interviewer.model, evaluator.model, reporter.model) == ("i/m", "e/m", "r/m")
    assert interviewer._key == {"api_key": "KI"}
    assert evaluator._key == {"api_key": "KE"}
    assert reporter._key == {"api_key": "KE"}  # the report uses the evaluator's key
    assert interviewer.temperature == s.interviewer_temperature
    assert evaluator.temperature == s.evaluator_temperature


def test_default_llms_without_keys_use_provider_env(monkeypatch):
    # importing app.main loads backend/.env into os.environ; clear the agent keys
    monkeypatch.delenv("INTERVIEWER_API_KEY", raising=False)
    monkeypatch.delenv("EVALUATOR_API_KEY", raising=False)
    interviewer, evaluator, reporter = default_llms(Settings(_env_file=None, interviewer_model="i/m"))
    assert interviewer._key == evaluator._key == reporter._key == {}


@pytest.mark.parametrize("key", [None, "", "   "])
def test_default_voice_off_without_a_key(key):
    assert default_voice(Settings(_env_file=None, deepgram_api_key=key)) is None


def test_default_voice_uses_settings():
    v = default_voice(Settings(_env_file=None, deepgram_api_key="k", deepgram_base_url="http://dg.test/",
                               tts_model="aura-x", stt_model="nova-x"))
    assert isinstance(v, DeepgramVoice)
    assert v._base == "http://dg.test" and v._tts_model == "aura-x" and v._stt_model == "nova-x"


# ---- split_for_speech ------------------------------------------------------

@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_split_empty_text_gives_no_chunks(text):
    assert split_for_speech(text) == []


def test_split_exactly_at_limit_is_one_chunk():
    assert split_for_speech("a" * 10, limit=10) == ["a" * 10]


def test_split_one_over_limit_hard_splits():
    assert split_for_speech("a" * 11, limit=10) == ["a" * 10, "a"]


def test_split_never_exceeds_limit_and_keeps_all_words():
    text = "Short one. " + "x" * 25 + ". Another short one! And a question? End."
    chunks = split_for_speech(text, limit=10)
    assert all(0 < len(c) <= 10 for c in chunks)
    assert "".join(chunks).replace(" ", "") == text.replace(" ", "")


def test_split_flushes_pending_text_before_a_long_sentence():
    chunks = split_for_speech("Hi. " + "y" * 12, limit=10)
    assert chunks[0] == "Hi." and chunks[1] == "y" * 10 and chunks[2] == "yy"


def test_split_joins_short_sentences():
    assert split_for_speech("A. B. C.", limit=100) == ["A. B. C."]


def test_split_keeps_decimals_and_abbreviations_whole():
    assert split_for_speech("It cost 3.5 dollars.", limit=100) == ["It cost 3.5 dollars."]


# ---- DeepgramVoice -----------------------------------------------------------

def stub(handler, **kw):
    return DeepgramVoice("SECRET", base_url="https://dg.test", client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


def test_speak_empty_text_raises_without_a_request():
    calls = []
    v = stub(lambda req: calls.append(req) or httpx.Response(200, content=b"x"))
    with pytest.raises(VoiceError, match="Nothing to say"):
        v.speak("   ")
    assert calls == []


def test_speak_failure_on_a_later_chunk_is_voice_error():
    n = {"c": 0}

    def handler(req):
        n["c"] += 1
        return httpx.Response(200 if n["c"] == 1 else 500, content=b"a")

    with pytest.raises(VoiceError):
        stub(handler).speak("One sentence. " + "z" * 1200)


def test_speak_transport_error_is_voice_error():
    def handler(req):
        raise httpx.ConnectError("no route")

    with pytest.raises(VoiceError):
        stub(handler).speak("Hello.")


def test_speak_mime_defaults_and_strips_parameters():
    audio, mime = stub(lambda r: httpx.Response(200, content=b"A", headers={"content-type": "audio/wav; rate=24000"})).speak("Hi.")
    assert (audio, mime) == (b"A", "audio/wav")
    _, mime = stub(lambda r: httpx.Response(200, content=b"A")).speak("Hi.")
    assert mime == "audio/mpeg"


@pytest.mark.parametrize("status", [400, 401, 403, 429, 500, 503])
def test_listen_access_http_errors_are_voice_errors(status):
    with pytest.raises(VoiceError):
        stub(lambda r: httpx.Response(status, json={"err": "x"})).listen_access()


@pytest.mark.parametrize("body", [b"not json", b"{}", b'{"token": "x"}'])
def test_listen_access_bad_bodies_are_voice_errors(body):
    with pytest.raises(VoiceError):
        stub(lambda r: httpx.Response(200, content=body)).listen_access()


def test_listen_access_missing_expiry_uses_ttl():
    access = stub(lambda r: httpx.Response(200, json={"access_token": "t"}), token_ttl_seconds=42).listen_access()
    assert access.expires_in == 42.0 and access.token == "t"


def test_listen_access_http_base_becomes_ws():
    v = DeepgramVoice("k", base_url="http://127.0.0.1:9123/",
                      client=httpx.Client(transport=httpx.MockTransport(
                          lambda r: httpx.Response(200, json={"access_token": "t"}))))
    url = v.listen_access().url
    assert url.startswith("ws://127.0.0.1:9123/v1/listen?") and "//v1" not in url


def test_listen_access_url_never_contains_the_key():
    access = stub(lambda r: httpx.Response(200, json={"access_token": "t", "expires_in": 30})).listen_access()
    assert "SECRET" not in access.url and "SECRET" != access.token


@pytest.mark.xfail(strict=True, reason="BUG: app/voice.py:92 a JSON array/string body raises TypeError, "
                                        "which listen_access does not catch, so /voice/token returns 500")
def test_listen_access_non_object_json_is_voice_error():
    with pytest.raises(VoiceError):
        stub(lambda r: httpx.Response(200, json=["t"])).listen_access()


@pytest.mark.xfail(strict=True, reason="BUG: app/voice.py:109 a non-numeric or null expires_in is parsed "
                                        "outside the try block, so it escapes as ValueError/TypeError (500)")
@pytest.mark.parametrize("expires", ["soon", None])
def test_listen_access_bad_expiry_is_voice_error(expires):
    with pytest.raises(VoiceError):
        stub(lambda r: httpx.Response(200, json={"access_token": "t", "expires_in": expires})).listen_access()


# ---- FakeVoice -------------------------------------------------------------

def test_fake_voice_counts_and_errors():
    v = FakeVoice(error=VoiceError("x"))
    with pytest.raises(VoiceError):
        v.listen_access()
    with pytest.raises(VoiceError):
        v.speak("hi")
    assert v.listen_calls == 1 and v.spoken == []
