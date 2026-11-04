import re

import pytest
from fastapi.testclient import TestClient

from app.llm import FakeLLM, LLMError
from app.main import create_app
from app.resume.plan import TechnicalReference

from conftest import grades
from pdf_util import RESUME_LINES, make_pdf

MIN = 60
PARSED = {
    "headline": "Backend engineer",
    "skills": ["Python", "PostgreSQL", "Kubernetes", "React"],
    "items": [
        {"kind": "experience", "title": "Backend Engineer", "organization": "Acme Payments", "period": "2022 - 2024",
         "bullets": ["Built a reconciliation service"], "technologies": ["Python", "PostgreSQL"]},
        {"kind": "project", "title": "Placement Portal", "bullets": ["Redis caching"], "technologies": ["React", "Redis"]},
        {"kind": "leadership", "title": "Coding club lead", "bullets": ["Weekly sessions"]},
    ],
}
TECH = TechnicalReference({"topics": {"PostgreSQL": {"aliases": ["postgresql"], "questions": [["PG ref?", 15]]}}, "projects": []})


@pytest.fixture
def made(settings, bank, clock):
    scripts = {}

    def factory(_settings):
        scripts["interviewer"] = FakeLLM([f"mike {i}" for i in range(12)])
        scripts["evaluator"] = FakeLLM([grades(5)] * 12)
        scripts["report"] = FakeLLM([])
        return scripts["interviewer"], scripts["evaluator"], scripts["report"]

    resume_llm = FakeLLM([PARSED] * 5)
    app = create_app(settings, bank=bank, llm_factory=factory, clock=clock, resume_llm=resume_llm, tech=TECH)
    return TestClient(app), scripts, resume_llm


def upload(client, data=None, name="cv.pdf"):
    return client.post("/api/resume", files={"file": (name, data if data is not None else make_pdf(RESUME_LINES), "application/pdf")})


def test_upload_parses_and_redacts_before_the_model(made):
    client, _, resume_llm = made
    r = upload(client)
    assert r.status_code == 200
    body = r.json()
    assert body["resume_id"] and [i["kind"] for i in body["resume"]["items"]] == ["experience", "project", "leadership"]
    sent = resume_llm.calls[0]["messages"][0]["content"]
    assert "asha.rao@example.com" not in sent and "98765" not in sent and "[email]" in sent


def test_upload_errors(made, settings, bank, clock):
    client, _, _ = made
    assert upload(client, b"plain text, not a pdf" * 30, "cv.txt").status_code == 415
    assert upload(client, make_pdf(["tiny"])).status_code == 422
    broken = create_app(settings, bank=bank, clock=clock, resume_llm=FakeLLM([LLMError("down")]), tech=TECH)
    assert upload(TestClient(broken)).status_code == 503


def test_resume_session_walks_selected_items_in_order(made):
    client, scripts, _ = made
    resume = upload(client).json()
    items = resume["resume"]["items"]
    order = [items[1]["id"], items[0]["id"]]  # project first, then the job; leadership unticked
    r = client.post("/api/sessions", json={"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1",
                                           "mode": "resume", "resume_id": resume["resume_id"],
                                           "item_ids": order, "mix": "technical"})
    assert r.status_code == 200
    sid = r.json()["session_id"]
    iv = scripts["interviewer"]
    system = iv.calls[0]["system"]
    assert "RESUME DEEP-DIVE" in system and "Built a reconciliation service" in system
    assert "Coding club lead" not in system  # unticked items are not discussed
    assert "gone through their resume" in iv.calls[0]["messages"][-1]["content"]

    def instruction():
        return iv.calls[-1]["messages"][-1]["content"]

    client.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."})          # intro -> first item
    assert 'next item on their resume: "Placement Portal"' in instruction() and "technical angle" in instruction()
    client.post(f"/api/sessions/{sid}/answer", json={"text": "It used React."})       # main -> one probe
    assert "Probe their last answer" in instruction()
    client.post(f"/api/sessions/{sid}/answer", json={"text": "I built the cache."})   # -> second item, in order
    assert re.search(r'next item on their resume: "Backend Engineer at Acme Payments \(2022 - 2024\)"', instruction())
    assert "resume deep-dive interview" in scripts["evaluator"].calls[0]["system"]


def test_resume_session_errors(made):
    client, _, _ = made
    base = {"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1", "mode": "resume"}
    assert client.post("/api/sessions", json={**base, "resume_id": "nope", "item_ids": ["x"]}).status_code == 422
    rid = upload(client).json()["resume_id"]
    assert client.post("/api/sessions", json={**base, "resume_id": rid, "item_ids": []}).status_code == 422
    assert client.post("/api/sessions", json={**base, "resume_id": rid, "item_ids": ["x"], "level": "Staff"}).status_code == 422


def test_behavioral_mode_is_the_default_and_unchanged(made):
    client, scripts, _ = made
    r = client.post("/api/sessions", json={"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1"})
    assert r.status_code == 200
    assert "BEHAVIORAL interview" in scripts["interviewer"].calls[0]["system"]
