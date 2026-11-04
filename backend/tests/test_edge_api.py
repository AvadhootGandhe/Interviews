"""Edge cases for the HTTP routes in app/main.py."""
import json

import pytest
from fastapi.testclient import TestClient

from app.llm import FakeLLM, LLMError
from app.main import create_app
from app.voice import FakeVoice, VoiceError

from conftest import grades

MIN = 60
GREETING = "Hello Asha, tell me about yourself."
REPORT = {
    "pillars": {p: {"lacked": False, "reason": "Clear story."} for p in
                ("trustworthiness", "clarity", "correctness", "depth")},
    "topics_to_improve": ["Ownership"],
}


@pytest.fixture
def made(settings, bank, clock):
    """(client, scripts) with a FakeVoice; scripts hold the latest session's fakes."""
    scripts: dict = {}

    def factory(_settings):
        scripts["interviewer"] = FakeLLM([GREETING] + [f"Question {i}?" for i in range(10)])
        scripts["evaluator"] = FakeLLM([grades(5)] * 10)
        scripts["report"] = FakeLLM([REPORT] * 3)
        return scripts["interviewer"], scripts["evaluator"], scripts["report"]

    voice = FakeVoice()
    app = create_app(settings, bank=bank, llm_factory=factory, clock=clock, voice=voice,
                     journey_llm=FakeLLM([{"labels": {}}] * 3))
    scripts["voice"] = voice
    return TestClient(app), scripts


def start(client, **kw):
    body = {"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1", **kw}
    return client.post("/api/sessions", json=body)


# ---- unknown sessions -----------------------------------------------------

@pytest.mark.parametrize("method,path,body", [
    ("post", "answer", {"text": "hi"}),
    ("post", "end", None),
    ("get", "report", None),
    ("get", "journey", None),
    ("post", "voice/token", None),
    ("post", "voice/speak", {"text": GREETING}),
])
@pytest.mark.parametrize("sid", ["nope", "0" * 32, "%20", "..%2F..%2Fetc"])
def test_every_session_route_404s_for_unknown_ids(made, method, path, body, sid):
    client, _ = made
    kw = {"json": body} if body is not None else {}
    r = getattr(client, method)(f"/api/sessions/{sid}/{path}", **kw)
    assert r.status_code == 404
    if "/" not in sid.replace("%2F", "/"):  # a slash never reaches the route: plain router 404
        assert r.json()["detail"] == "Session not found"


def test_wrong_http_method_is_405(made):
    client, _ = made
    sid = start(client).json()["session_id"]
    assert client.get(f"/api/sessions/{sid}/answer").status_code == 405
    assert client.post(f"/api/sessions/{sid}/report").status_code == 405
    assert client.delete(f"/api/sessions/{sid}/end").status_code == 405


# ---- start request validation --------------------------------------------

@pytest.mark.parametrize("override", [
    {"name": ""}, {"name": "x" * 81}, {"company": ""}, {"company": "c" * 81},
    {"role": ""}, {"role": "r" * 81}, {"level": ""}, {"level": "l" * 41},
    {"mode": "technical"}, {"mix": "random"}, {"item_ids": ["i"] * 21},
    {"name": None}, {"name": 123}, {"item_ids": "not-a-list"},
])
def test_start_rejects_bad_fields(made, override):
    client, _ = made
    assert start(client, **override).status_code == 422


@pytest.mark.parametrize("missing", ["name", "company", "role", "level"])
def test_start_rejects_missing_required_fields(made, missing):
    client, _ = made
    body = {"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1"}
    del body[missing]
    assert client.post("/api/sessions", json=body).status_code == 422


def test_start_rejects_non_json_and_empty_bodies(made):
    client, _ = made
    assert client.post("/api/sessions", content=b"not json",
                       headers={"content-type": "application/json"}).status_code == 422
    assert client.post("/api/sessions").status_code == 422
    assert client.post("/api/sessions", json=[]).status_code == 422


def test_start_ignores_extra_fields_and_trims_whitespace(made):
    client, scripts = made
    r = start(client, name="  Asha  ", company="  Acme ", role=" Backend ", level=" SDE-1 ", admin=True)
    assert r.status_code == 200
    body = r.json()
    assert body["role_title"] == "Backend Engineer" and "admin" not in body


def test_start_limits_are_inclusive(made):
    client, _ = made
    assert start(client, name="x" * 80).status_code == 200
    assert start(client, item_ids=["i"] * 20).status_code == 200  # behavioral mode ignores them


def test_start_model_failure_returns_503(settings, bank, clock):
    def factory(_s):
        return FakeLLM([LLMError("down")]), FakeLLM([]), FakeLLM([])

    client = TestClient(create_app(settings, bank=bank, llm_factory=factory, clock=clock))
    r = start(client)
    assert r.status_code == 503
    assert "send your answer again" in r.json()["detail"]


def test_resume_mode_without_resume_id_says_it_expired(made):
    client, _ = made
    r = start(client, mode="resume")
    assert r.status_code == 422 and "expired" in r.json()["detail"]
    r = start(client, mode="resume", resume_id="", item_ids=["x"])
    assert r.status_code == 422 and "expired" in r.json()["detail"]


def test_bad_company_wins_over_missing_resume(made):
    client, _ = made
    r = start(client, mode="resume", company="Nope")
    assert r.status_code == 422 and r.json()["detail"] == "Unknown company, role or level"


# ---- answers ----------------------------------------------------------------

@pytest.mark.parametrize("body", [{}, {"text": ""}, {"text": "\n\t "}, {"text": None},
                                  {"text": 5}, {"answer": "hi"}])
def test_answer_rejects_bad_bodies(made, body):
    client, scripts = made
    sid = start(client).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/answer", json=body).status_code == 422
    assert scripts["evaluator"].calls == []  # nothing graded


def test_answer_length_boundary(made):
    client, _ = made
    sid = start(client).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "x" * 4000}).status_code == 200
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "x" * 4001}).status_code == 422


def test_answer_after_end_is_409(made):
    client, scripts = made
    sid = start(client).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/end").status_code == 200
    r = client.post(f"/api/sessions/{sid}/answer", json={"text": "one more thing"})
    assert r.status_code == 409 and "finished" in r.json()["detail"]
    assert scripts["evaluator"].calls == []


def test_unicode_answer_is_accepted(made):
    client, scripts = made
    sid = start(client).json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/answer", json={"text": "मैं आशा हूँ 👋 — naïve café"})
    assert r.status_code == 200
    assert "मैं आशा हूँ" in json.dumps(scripts["evaluator"].calls[0], ensure_ascii=False)


# ---- end ------------------------------------------------------------------

def test_end_is_idempotent_and_makes_no_model_calls(made):
    client, scripts = made
    sid = start(client).json()["session_id"]
    calls_before = len(scripts["interviewer"].calls)
    replies = [client.post(f"/api/sessions/{sid}/end").json() for _ in range(3)]
    assert all(r["done"] is True for r in replies)
    assert replies[0] == replies[1] == replies[2]
    assert len(scripts["interviewer"].calls) == calls_before
    assert scripts["evaluator"].calls == []


def test_end_after_natural_finish_is_still_200(made, clock):
    client, _ = made
    sid = start(client).json()["session_id"]
    clock.advance(31 * MIN)
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "late"}).json()["done"] is True
    assert client.post(f"/api/sessions/{sid}/end").status_code == 200


def test_voice_token_after_end_is_409(made):
    client, scripts = made
    sid = start(client).json()["session_id"]
    client.post(f"/api/sessions/{sid}/end")
    assert client.post(f"/api/sessions/{sid}/voice/token").status_code == 409
    assert scripts["voice"].listen_calls == 0


# ---- report / journey -----------------------------------------------------

def test_report_with_no_answers_needs_no_model(made):
    client, scripts = made
    sid = start(client).json()["session_id"]
    client.post(f"/api/sessions/{sid}/end")
    r = client.get(f"/api/sessions/{sid}/report")
    assert r.status_code == 200
    body = r.json()
    assert body["topics_to_improve"] == []
    assert all(p["judged"] is False and p["lacked"] is False for p in body["pillars"].values())
    assert scripts["report"].calls == []


def test_journey_with_no_answers_has_only_the_root(made):
    client, _ = made
    sid = start(client).json()["session_id"]
    client.post(f"/api/sessions/{sid}/end")
    r = client.get(f"/api/sessions/{sid}/journey")
    assert r.status_code == 200
    labels = [n["label"] for n in r.json()["nodes"]]
    assert "About you" not in labels[1:]  # no duplicate intro


def test_report_is_cached_after_first_build(made):
    client, scripts = made
    sid = start(client).json()["session_id"]
    client.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."})
    client.post(f"/api/sessions/{sid}/end")
    first = client.get(f"/api/sessions/{sid}/report").json()
    second = client.get(f"/api/sessions/{sid}/report").json()
    assert first == second
    assert len(scripts["report"].calls) == 1


def test_report_model_failure_is_503_then_retry_works(made):
    client, scripts = made
    sid = start(client).json()["session_id"]
    client.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."})
    client.post(f"/api/sessions/{sid}/end")
    scripts["report"]._responses.insert(0, LLMError("down"))
    r = client.get(f"/api/sessions/{sid}/report")
    assert r.status_code == 503 and "try again" in r.json()["detail"]
    assert client.get(f"/api/sessions/{sid}/report").status_code == 200


def test_journey_model_failure_still_returns_200(settings, bank, clock):
    def factory(_s):
        return FakeLLM([GREETING, "Next?"]), FakeLLM([grades(5)]), FakeLLM([])

    client = TestClient(create_app(settings, bank=bank, llm_factory=factory, clock=clock,
                                   journey_llm=FakeLLM([LLMError("down")])))
    sid = start(client).json()["session_id"]
    client.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."})
    client.post(f"/api/sessions/{sid}/end")
    r = client.get(f"/api/sessions/{sid}/journey")
    assert r.status_code == 200 and r.json()["nodes"]


# ---- voice ---------------------------------------------------------------

@pytest.mark.parametrize("body", [{}, {"text": ""}, {"text": "x" * 4001}, {"text": None}])
def test_speak_rejects_bad_bodies(made, body):
    client, scripts = made
    sid = start(client).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/voice/speak", json=body).status_code == 422
    assert scripts["voice"].spoken == []


@pytest.mark.parametrize("text", [" ", GREETING + " ", GREETING.upper(), GREETING[:-1], "Question 0?"])
def test_speak_only_exact_interviewer_lines(made, text):
    client, scripts = made
    sid = start(client).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/voice/speak", json={"text": text}).status_code == 422
    assert scripts["voice"].spoken == []


def test_speak_rejects_the_candidates_own_answer(made):
    client, scripts = made
    sid = start(client).json()["session_id"]
    client.post(f"/api/sessions/{sid}/answer", json={"text": "Please read this out"})
    r = client.post(f"/api/sessions/{sid}/voice/speak", json={"text": "Please read this out"})
    assert r.status_code == 422


def test_speak_rejects_lines_from_another_session(made):
    client, _ = made
    a = start(client).json()["session_id"]
    b = start(client).json()["session_id"]
    client.post(f"/api/sessions/{a}/answer", json={"text": "I am Asha."})  # a now said "Question 0?"
    r = client.post(f"/api/sessions/{b}/voice/speak", json={"text": "Question 0?"})
    assert r.status_code == 422


@pytest.mark.parametrize("error", [VoiceError("down")])
def test_voice_provider_errors_are_503_with_human_text(settings, bank, clock, error):
    def factory(_s):
        return FakeLLM([GREETING]), FakeLLM([]), FakeLLM([])

    client = TestClient(create_app(settings, bank=bank, llm_factory=factory, clock=clock,
                                   voice=FakeVoice(error=error)))
    sid = start(client).json()["session_id"]
    t = client.post(f"/api/sessions/{sid}/voice/token")
    s = client.post(f"/api/sessions/{sid}/voice/speak", json={"text": GREETING})
    assert t.status_code == s.status_code == 503
    assert "unavailable" in t.json()["detail"] and "unavailable" in s.json()["detail"]


def test_voice_unknown_text_is_checked_before_voice_is_off(settings, bank, clock):
    """Order of checks: a text Alex never said is 422 even with voice off."""
    def factory(_s):
        return FakeLLM([GREETING]), FakeLLM([]), FakeLLM([])

    client = TestClient(create_app(settings, bank=bank, llm_factory=factory, clock=clock, voice=None))
    sid = start(client).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/voice/speak", json={"text": "nope"}).status_code == 422
    assert client.post(f"/api/sessions/{sid}/voice/speak", json={"text": GREETING}).status_code == 503


def test_voice_token_returns_configured_silence(made, settings):
    client, _ = made
    sid = start(client).json()["session_id"]
    body = client.post(f"/api/sessions/{sid}/voice/token").json()
    assert body["silence_ms"] == settings.voice_silence_ms
    assert set(body) == {"token", "url", "expires_in", "silence_ms"}


# ---- uploads & misc -------------------------------------------------------

def test_upload_without_a_file_is_422(made):
    client, _ = made
    assert client.post("/api/resume").status_code == 422
    assert client.post("/api/resume", data={"file": "text"}).status_code == 422


def test_upload_empty_file_is_415(made):
    client, _ = made
    r = client.post("/api/resume", files={"file": ("cv.pdf", b"", "application/pdf")})
    assert r.status_code == 415


def test_upload_oversized_file_is_413(made):
    from app.resume.extract import MAX_BYTES
    client, _ = made
    big = b"%PDF-1.4\n" + b"0" * MAX_BYTES
    r = client.post("/api/resume", files={"file": ("cv.pdf", big, "application/pdf")})
    assert r.status_code == 413


def test_cors_allows_the_dev_origin_only(made):
    client, _ = made
    pre = {"access-control-request-method": "POST"}
    ok = client.options("/api/sessions", headers={"origin": "http://localhost:5173", **pre})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options("/api/sessions", headers={"origin": "https://evil.test", **pre})
    assert bad.headers.get("access-control-allow-origin") is None


def test_sessions_are_independent(made):
    client, _ = made
    a = start(client).json()["session_id"]
    b = start(client).json()["session_id"]
    assert a != b
    client.post(f"/api/sessions/{a}/end")
    assert client.post(f"/api/sessions/{b}/answer", json={"text": "I am Asha."}).status_code == 200
