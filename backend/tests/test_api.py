import pytest
from fastapi.testclient import TestClient

from app.llm import FakeLLM, LLMError
from app.main import create_app

from conftest import grades

MIN = 60


@pytest.fixture
def made(settings, bank, clock):
    """(client, scripts): scripts hold the FakeLLMs of the most recent session."""
    scripts: dict = {}

    def factory(_settings):
        scripts["interviewer"] = FakeLLM(["Hello Asha!", "Nice. Next question?", "Thanks, goodbye."])
        scripts["evaluator"] = FakeLLM([grades(5), grades(5)])
        scripts["report"] = FakeLLM([{
            "pillars": {p: {"lacked": False, "reason": "Solid."} for p in
                        ("trustworthiness", "clarity", "correctness", "depth")},
            "topics_to_improve": ["Hash maps"],
        }])
        scripts["journey"] = FakeLLM([{"labels": {}}])
        return scripts["interviewer"], scripts["evaluator"], scripts["report"]

    app = create_app(settings, bank=bank, llm_factory=factory, clock=clock,
                     journey_llm=lambda: scripts["journey"])
    return TestClient(app), scripts


def start(client, **kw):
    body = {"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1", **kw}
    return client.post("/api/sessions", json=body)


def test_companies(made):
    client, _ = made
    body = client.get("/api/companies").json()
    assert body["voice"] is False
    assert [c["name"] for c in body["companies"]] == ["General", "Acme", "Zeta"]
    acme = body["companies"][1]
    assert acme["roles"][0] == {"name": "Backend", "title": "Backend Engineer", "levels": ["Fresher", "SDE-1", "SDE-2", "Senior"]}


def test_start_validation(made):
    client, _ = made
    assert start(client, name="   ").status_code == 422
    assert start(client, company="Nope").status_code == 422
    assert start(client, role="Frontend").status_code == 422
    assert start(client, company="Zeta", role="DevOps").status_code == 422  # role not offered there
    assert start(client, level="Staff").status_code == 422
    assert start(client, company="Zeta", level="SDE-2").status_code == 422  # level not offered there
    assert start(client, company="acme", role="backend", level="sde-2").status_code == 200  # case-insensitive
    assert start(client, company="General", role="Backend", level="Fresher").status_code == 200


def test_full_flow(made, clock):
    client, _ = made
    data = start(client).json()
    sid = data["session_id"]
    assert data["message"] == "Hello Asha!" and data["done"] is False and data["ends_at"] > 1000

    assert client.get(f"/api/sessions/{sid}/report").status_code == 409
    assert client.get(f"/api/sessions/{sid}/journey").status_code == 409

    r = client.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."})
    assert r.status_code == 200 and r.json()["done"] is False

    clock.advance(31 * MIN)
    r = client.post(f"/api/sessions/{sid}/answer", json={"text": "late"})
    assert r.json()["done"] is True

    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "again"}).status_code == 409

    rep = client.get(f"/api/sessions/{sid}/report")
    assert rep.status_code == 200
    assert rep.json()["topics_to_improve"] == ["Hash maps"]
    assert set(rep.json()["pillars"]) == {"trustworthiness", "clarity", "correctness", "depth"}

    path = client.get(f"/api/sessions/{sid}/journey")
    assert path.status_code == 200
    assert path.json()["nodes"][0] == {"id": "intro", "label": "About you", "parent": None}
    assert client.get("/api/sessions/nope/journey").status_code == 404


def test_end_early(made):
    client, _ = made
    assert client.post("/api/sessions/nope/end").status_code == 404
    sid = start(client).json()["session_id"]
    client.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."})
    r = client.post(f"/api/sessions/{sid}/end")
    assert r.status_code == 200 and r.json()["done"] is True
    assert client.post(f"/api/sessions/{sid}/end").status_code == 200  # safe to repeat
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "more"}).status_code == 409
    assert client.get(f"/api/sessions/{sid}/report").status_code == 200
    assert client.get(f"/api/sessions/{sid}/journey").json()["nodes"][0]["label"] == "About you"


def test_unknown_session_and_bad_answer(made):
    client, _ = made
    assert client.post("/api/sessions/nope/answer", json={"text": "x"}).status_code == 404
    assert client.get("/api/sessions/nope/report").status_code == 404
    sid = start(client).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "  "}).status_code == 422
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "x" * 4001}).status_code == 422


def test_llm_failure_is_503_and_retryable(made):
    client, scripts = made
    sid = start(client).json()["session_id"]
    scripts["evaluator"]._responses.insert(0, LLMError("down"))
    r = client.post(f"/api/sessions/{sid}/answer", json={"text": "hello"})
    assert r.status_code == 503
    assert "send your answer again" in r.json()["detail"]
    ok = client.post(f"/api/sessions/{sid}/answer", json={"text": "hello"})
    assert ok.status_code == 200
