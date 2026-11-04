"""Live interviews kept in MongoDB (app/store.py with a LiveRepo).

On Vercel each request may reach a different server instance. These tests run two app
instances over one shared (mongomock) database and alternate requests between them.
"""
import mongomock
import pytest
from fastapi.testclient import TestClient

from app.db import LIVE_HOURS, MemoryLiveRepo, mongo_repos
from app.llm import FakeLLM
from app.main import create_app
from app.resume.parse import MAX_ITEMS, Resume, from_client
from app.resume.plan import TechnicalReference
from app.store import SessionConflict, SessionStore

from conftest import grades
from pdf_util import RESUME_LINES, make_pdf

pytestmark = pytest.mark.filterwarnings("ignore:datetime.datetime.utcnow:DeprecationWarning")

MIN = 60
PASSWORD = "longenough"
START = {"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1"}
REPORT = {
    "pillars": {p: {"lacked": False, "reason": "Solid."} for p in ("trustworthiness", "clarity", "correctness", "depth")},
    "topics_to_improve": ["Hash maps"],
}
PARSED = {
    "headline": "Backend engineer",
    "skills": ["Python"],
    "items": [
        {"kind": "experience", "title": "Backend Engineer", "organization": "Acme Payments", "period": "2022 - 2024",
         "bullets": ["Built a reconciliation service"], "technologies": ["Python"]},
        {"kind": "project", "title": "B.Tech capstone: a payments ledger", "bullets": ["Double-entry ledger"]},
    ],
}
TECH = TechnicalReference({"topics": {}, "projects": []})


class Models:
    """One set of scripted models shared by both instances (real models are stateless)."""

    def __init__(self) -> None:
        self.interviewer = FakeLLM([f"Alex line {i}?" for i in range(30)])
        self.evaluator = FakeLLM([grades(5)] * 30)
        self.reporter = FakeLLM([REPORT] * 3)
        self.journey = FakeLLM([{"labels": {}}] * 3)

    def factory(self, _settings):
        return self.interviewer, self.evaluator, self.reporter


@pytest.fixture
def database():
    return mongomock.MongoClient()["ai_interview_test"]


@pytest.fixture
def twins(settings, bank, clock, database):
    """Two app instances (like two Vercel functions) over one database."""
    models = Models()

    def app():
        return create_app(settings, bank=bank, llm_factory=models.factory, clock=clock, tech=TECH,
                          repos=mongo_repos(database), journey_llm=models.journey,
                          resume_llm=FakeLLM([PARSED] * 3))
    return TestClient(app()), TestClient(app()), models


def test_an_interview_moves_between_instances(twins, clock, database):
    a, b, models = twins
    r = a.post("/api/sessions", json=START)
    assert r.status_code == 200
    sid = r.json()["session_id"]
    assert database["live_interviews"].find_one({"_id": sid})["version"] == 0

    assert b.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."}).status_code == 200
    assert a.post(f"/api/sessions/{sid}/answer", json={"text": "I led the migration."}).status_code == 200
    assert b.post(f"/api/sessions/{sid}/voice/speak", json={"text": "Alex line 0?"}).status_code in (200, 503)

    doc = database["live_interviews"].find_one({"_id": sid})
    assert doc["version"] == 2 and len(doc["answers"]) == 2
    assert [t["role"] for t in doc["transcript"]] == ["interviewer", "candidate", "interviewer", "candidate", "interviewer"]

    assert b.post(f"/api/sessions/{sid}/end").json()["done"] is True
    assert a.post(f"/api/sessions/{sid}/answer", json={"text": "late"}).status_code == 409
    report = b.get(f"/api/sessions/{sid}/report")
    journey = a.get(f"/api/sessions/{sid}/journey")
    assert report.status_code == 200 and journey.status_code == 200
    # built once: a second fetch on the other instance reuses the saved result
    assert a.get(f"/api/sessions/{sid}/report").json() == report.json()
    assert len(models.reporter.calls) == 1

    saved = database["interviews"].find_one({"_id": sid})
    assert saved["report"] is not None and saved["journey"] is not None


def test_the_time_limit_survives_a_move(twins, clock):
    a, b, _ = twins
    sid = a.post("/api/sessions", json=START).json()["session_id"]
    ends_at = b.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."}).json()["ends_at"]
    clock.advance(31 * MIN)
    r = a.post(f"/api/sessions/{sid}/answer", json={"text": "late"})
    assert r.json()["done"] is True and r.json()["ends_at"] == ends_at


def test_owner_check_works_across_instances(twins):
    a, b, _ = twins
    a.post("/api/auth/signup", json={"email": "asha@example.com", "password": PASSWORD})
    sid = a.post("/api/sessions", json=START).json()["session_id"]
    stranger = TestClient(b.app)
    assert stranger.post(f"/api/sessions/{sid}/answer", json={"text": "hi"}).status_code == 404
    # the owner's cookie works on the other instance too (sign-ins live in MongoDB)
    owner_on_b = TestClient(b.app, cookies=a.cookies)
    assert owner_on_b.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."}).status_code == 200
    history = owner_on_b.get("/api/me/interviews").json()["interviews"]
    assert history == []  # only finished interviews are listed
    owner_on_b.post(f"/api/sessions/{sid}/end")
    assert [i["session_id"] for i in a.get("/api/me/interviews").json()["interviews"]] == [sid]


def test_unknown_or_expired_interviews_are_404(twins, database):
    a, b, _ = twins
    assert a.post("/api/sessions/nope/answer", json={"text": "hi"}).status_code == 404
    sid = a.post("/api/sessions", json=START).json()["session_id"]
    database["live_interviews"].delete_one({"_id": sid})  # what the TTL index does after 2 hours
    assert b.post(f"/api/sessions/{sid}/answer", json={"text": "hi"}).status_code == 404


def test_resume_mode_starts_on_another_instance(twins, database):
    """The upload went to one instance; Start goes to another with the parsed resume."""
    a, b, models = twins
    up = a.post("/api/resume", files={"file": ("cv.pdf", make_pdf(RESUME_LINES), "application/pdf")}).json()
    items = up["resume"]["items"]
    body = {**START, "mode": "resume", "resume": up["resume"], "item_ids": [items[1]["id"], items[0]["id"]]}
    r = b.post("/api/sessions", json=body)
    assert r.status_code == 200
    sid = r.json()["session_id"]
    assert "B.Tech capstone" in models.interviewer.calls[-1]["system"]
    assert a.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."}).status_code == 200

    doc = database["live_interviews"].find_one({"_id": sid})
    names = [name for name, _ in doc["block"]["topics"]]
    assert names[0].startswith("B.Tech capstone")  # a dotted name, stored as a pair
    assert "asha.rao@example.com" not in str(doc)  # contact details never stored
    # the upload itself is not kept in the database
    assert not any("resume" in name for name in database.list_collection_names())


def test_resume_from_the_browser_is_checked(twins):
    a, _, _ = twins
    resume = {"headline": "Me", "skills": [], "items": [
        {"id": "x", "kind": "project", "title": "Mail me at asha@example.com", "bullets": []}]}
    body = {**START, "mode": "resume", "resume": resume, "item_ids": ["x"]}
    assert a.post("/api/sessions", json=body).status_code == 200
    big = {**resume, "items": [{**resume["items"][0], "id": str(i)} for i in range(MAX_ITEMS + 1)]}
    r = a.post("/api/sessions", json={**body, "resume": big})
    assert r.status_code == 422 and "too many" in r.json()["detail"]


def test_from_client_redacts_contact_details():
    resume = Resume(headline="Call +91 98765 43210", skills=["see https://me.dev"], items=[
        {"id": "x", "kind": "project", "title": "t", "summary": "asha@example.com", "bullets": ["b"]}])
    clean = from_client(resume)
    text = clean.model_dump_json()
    assert "98765" not in text and "me.dev" not in text and "asha@example.com" not in text


# ---- the store itself ---------------------------------------------------------

def test_a_second_save_of_the_same_turn_is_refused(settings, bank, clock, database):
    """Two instances load the same turn; only the first save wins (a double-sent answer)."""
    from app.interview.session import InterviewSession
    from app.main import build_session

    app = create_app(settings, bank=bank, llm_factory=Models().factory, clock=clock, repos=mongo_repos(database))
    sid = TestClient(app).post("/api/sessions", json=START).json()["session_id"]

    def rebuild(doc):
        session = build_session(settings=settings, block=InterviewSession.block_from_snapshot(doc),
                                llms=Models().factory(settings), name=doc["candidate_name"], clock=clock,
                                persist=lambda s: None, session_id=doc["session_id"])
        session.restore(doc)
        return session

    store = SessionStore(settings.sessions_dir, live=mongo_repos(database).live, rebuild=rebuild)
    first, second = store.load(sid), store.load(sid)
    assert first.session.snapshot() == second.session.snapshot()
    first.session.answer("I am Asha.")
    store.commit(first)
    second.session.answer("I am Asha, again.")
    with pytest.raises(SessionConflict):
        store.commit(second)
    assert store.load(sid).session.snapshot()["answers"][0]["answer"] == "I am Asha."


def test_snapshot_round_trip(settings, bank, clock):
    from app.interview.session import InterviewSession
    from app.main import build_session

    block = bank.block("Acme", "Backend", "SDE-1")
    m = Models()
    s1 = build_session(settings=settings, block=block, llms=m.factory(settings), name="Asha", clock=clock,
                       persist=lambda s: None)
    s1.start()
    s1.answer("I am Asha.")
    snap = s1.snapshot()
    s2 = build_session(settings=settings, block=InterviewSession.block_from_snapshot(snap), llms=m.factory(settings),
                       name="Asha", clock=clock, persist=lambda s: None, session_id=snap["session_id"])
    s2.restore(snap)
    assert s2.snapshot() == snap and s2.export() == s1.export()


@pytest.mark.parametrize("kind", ["mongo", "memory"])
def test_live_repos_expire_and_version(kind, database):
    from datetime import datetime, timedelta, timezone

    class Now:
        value = datetime.now(timezone.utc).replace(microsecond=0)

        def __call__(self):
            return self.value

    now = Now()
    repo = mongo_repos(database, now).live if kind == "mongo" else MemoryLiveRepo(now)
    repo.create({"session_id": "s1", "done": False})
    assert repo.get("s1")["version"] == 0
    assert repo.replace("s1", {"session_id": "s1", "done": True}, 0) is True
    assert repo.replace("s1", {"session_id": "s1", "done": False}, 0) is False  # stale version
    assert repo.get("s1")["done"] is True and repo.get("s1")["version"] == 1
    repo.set_fields("s1", {"report": {"x": 1}})
    assert repo.get("s1")["report"] == {"x": 1} and repo.get("s1")["version"] == 1
    now.value += timedelta(hours=LIVE_HOURS, seconds=1)
    assert repo.get("s1") is None
