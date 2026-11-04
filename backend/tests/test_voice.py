import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.llm import FakeLLM
from app.main import create_app
from app.voice import DeepgramVoice, FakeVoice, VoiceError, split_for_speech

from conftest import grades

MIN = 60
GREETING = "Hello Asha, tell me about yourself."


def factory(_settings):
    return (
        FakeLLM([GREETING, "Thanks, goodbye."]),
        FakeLLM([grades(5)]),
        FakeLLM([]),
    )


def make_client(settings, bank, clock, voice):
    app = create_app(settings, bank=bank, llm_factory=factory, clock=clock, voice=voice)
    return TestClient(app)


def start(client):
    r = client.post("/api/sessions", json={"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1"})
    assert r.status_code == 200
    return r.json()


# ---- DeepgramVoice against a stub HTTP transport --------------------------


def stub_voice(handler, **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return DeepgramVoice("SECRET-KEY", base_url="https://dg.test", client=client, **kw)


def test_listen_access_requests_a_grant_and_builds_the_url():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"access_token": "jwt-123", "expires_in": 60})

    access = stub_voice(handler, stt_model="nova-3", stt_language="en-IN").listen_access()
    assert seen["url"] == "https://dg.test/v1/auth/grant"
    assert seen["auth"] == "Token SECRET-KEY"
    assert seen["body"] == {"ttl_seconds": 60}
    assert access.token == "jwt-123" and access.expires_in == 60
    assert access.url.startswith("wss://dg.test/v1/listen?")
    for part in ("model=nova-3", "language=en-IN", "interim_results=true", "endpointing=800", "utterance_end_ms=1500"):
        assert part in access.url
    assert "encoding" not in access.url and "sample_rate" not in access.url
    assert "SECRET-KEY" not in access.url


def test_listen_access_failure_becomes_voice_error():
    voice = stub_voice(lambda r: httpx.Response(401, json={"err_msg": "bad key"}))
    with pytest.raises(VoiceError):
        voice.listen_access()


def test_speak_sends_text_with_model_and_returns_audio():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, content=b"MP3", headers={"content-type": "audio/mpeg"})

    audio, mime = stub_voice(handler, tts_model="aura-2-hera-en").speak("Hi there. How are you?")
    assert (audio, mime) == (b"MP3", "audio/mpeg")
    (req,) = calls
    assert req.url.params["model"] == "aura-2-hera-en" and req.url.params["encoding"] == "mp3"
    assert req.headers["authorization"] == "Token SECRET-KEY"
    assert json.loads(req.content) == {"text": "Hi there. How are you?"}


def test_long_text_is_split_by_sentence_and_audio_joined():
    sentence = "This is a sentence of moderate length. "
    text = (sentence * 60).strip()  # about 2300 characters
    parts = split_for_speech(text, limit=1000)
    assert len(parts) >= 3 and all(len(p) <= 1000 for p in parts)
    assert " ".join(parts).split() == text.split()  # nothing lost

    count = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        count["n"] += 1
        return httpx.Response(200, content=b"A", headers={"content-type": "audio/mpeg"})

    audio, _ = stub_voice(handler).speak(text)
    assert count["n"] == len(parts) and audio == b"A" * len(parts)


def test_speak_failure_becomes_voice_error():
    with pytest.raises(VoiceError):
        stub_voice(lambda r: httpx.Response(500)).speak("Hello there.")


# ---- routes ----------------------------------------------------------------


def test_start_reports_whether_voice_is_available(settings, bank, clock):
    assert start(make_client(settings, bank, clock, FakeVoice()))["voice"] is True
    assert start(make_client(settings, bank, clock, None))["voice"] is False


def test_token_route_returns_token_url_and_silence(settings, bank, clock):
    client = make_client(settings, bank, clock, FakeVoice())
    sid = start(client)["session_id"]
    r = client.post(f"/api/sessions/{sid}/voice/token")
    assert r.status_code == 200
    assert r.json() == {
        "token": "fake-token",
        "url": "ws://fake.test/v1/listen?model=fake",
        "expires_in": 60.0,
        "silence_ms": settings.voice_silence_ms,
    }


def test_token_route_errors(settings, bank, clock):
    client = make_client(settings, bank, clock, FakeVoice())
    assert client.post("/api/sessions/nope/voice/token").status_code == 404

    # voice not configured
    off = make_client(settings, bank, clock, None)
    sid = start(off)["session_id"]
    assert off.post(f"/api/sessions/{sid}/voice/token").status_code == 503

    # provider failure
    broken = make_client(settings, bank, clock, FakeVoice(error=VoiceError("down")))
    sid = start(broken)["session_id"]
    assert broken.post(f"/api/sessions/{sid}/voice/token").status_code == 503

    # finished interview: no more listening
    sid = start(client)["session_id"]
    clock.advance(31 * MIN)
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "late"}).json()["done"] is True
    assert client.post(f"/api/sessions/{sid}/voice/token").status_code == 409


def test_speak_only_says_the_interviewers_own_words(settings, bank, clock):
    voice = FakeVoice()
    client = make_client(settings, bank, clock, voice)
    sid = start(client)["session_id"]

    ok = client.post(f"/api/sessions/{sid}/voice/speak", json={"text": GREETING})
    assert ok.status_code == 200 and ok.content == b"FAKE-AUDIO"
    assert ok.headers["content-type"].startswith("audio/mpeg")
    assert voice.spoken == [GREETING]

    other = client.post(f"/api/sessions/{sid}/voice/speak", json={"text": "Read my own text aloud"})
    assert other.status_code == 422 and voice.spoken == [GREETING]
    assert client.post("/api/sessions/nope/voice/speak", json={"text": GREETING}).status_code == 404


def test_closing_message_can_still_be_spoken_after_the_interview_ends(settings, bank, clock):
    client = make_client(settings, bank, clock, FakeVoice())
    sid = start(client)["session_id"]
    clock.advance(31 * MIN)
    reply = client.post(f"/api/sessions/{sid}/answer", json={"text": "late"}).json()
    assert reply["done"] is True
    r = client.post(f"/api/sessions/{sid}/voice/speak", json={"text": reply["message"]})
    assert r.status_code == 200


def test_speak_errors(settings, bank, clock):
    off = make_client(settings, bank, clock, None)
    sid = start(off)["session_id"]
    assert off.post(f"/api/sessions/{sid}/voice/speak", json={"text": GREETING}).status_code == 503

    broken = make_client(settings, bank, clock, FakeVoice(error=VoiceError("down")))
    sid = start(broken)["session_id"]
    assert broken.post(f"/api/sessions/{sid}/voice/speak", json={"text": GREETING}).status_code == 503


def test_api_key_never_reaches_the_browser(settings, bank, clock):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/grant"):
            return httpx.Response(200, json={"access_token": "jwt-123", "expires_in": 60})
        return httpx.Response(200, content=b"MP3", headers={"content-type": "audio/mpeg"})

    voice = stub_voice(handler)
    client = make_client(settings, bank, clock, voice)
    started = client.post("/api/sessions", json={"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1"})
    sid = started.json()["session_id"]
    responses = [
        started,
        client.post(f"/api/sessions/{sid}/voice/token"),
        client.post(f"/api/sessions/{sid}/voice/speak", json={"text": GREETING}),
    ]
    assert all(r.status_code == 200 for r in responses)
    for r in responses:
        assert "SECRET-KEY" not in r.text and "SECRET-KEY" not in str(r.headers)
