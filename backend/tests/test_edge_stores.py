"""Edge cases for the session store (app/store.py) and the resume store (app/resume/store.py)."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.llm import FakeLLM
from app.main import build_session, create_app
from app.resume.parse import Resume
from app.resume.store import TTL_SECONDS, ResumeStore
from app.store import SessionStore

from conftest import FakeClock, grades

MIN = 60


def make_session(settings, block, clock, persist=lambda s: None, report=None):
    llms = (FakeLLM(["Hello!", "Next?", "Bye."]), FakeLLM([grades(5)] * 3), FakeLLM(report or []))
    s = build_session(settings=settings, block=block, llms=llms, name="Asha", clock=clock,
                      persist=persist, journey_llm=FakeLLM([{"labels": {}}]))
    s.start()
    return s


def resume() -> Resume:
    return Resume.model_validate({"headline": "Engineer", "skills": [], "items": []})


# ---- SessionStore ---------------------------------------------------------

def test_get_unknown_returns_none(tmp_path):
    store = SessionStore(tmp_path)
    assert store.get("nope") is None and store.get("") is None


def test_add_then_get(tmp_path, settings, block, clock):
    store = SessionStore(tmp_path)
    s = make_session(settings, block, clock)
    store.add(s)
    assert store.get(s.session_id) is s


def test_lock_is_per_key_and_stable(tmp_path, settings, block, clock):
    store = SessionStore(tmp_path)
    s = make_session(settings, block, clock)
    store.add(s)
    assert store.lock(s.session_id) is store.lock(s.session_id)
    assert store.lock(f"{s.session_id}:journey") is not store.lock(s.session_id)
    assert store.lock("x") is store.lock("x")  # unknown keys get a lock on first use


def test_lock_serialises_turns(tmp_path):
    store = SessionStore(tmp_path)
    order: list[str] = []

    async def turn(name):
        async with store.lock("sid"):
            order.append(f"{name}-in")
            await asyncio.sleep(0)
            order.append(f"{name}-out")

    async def main():
        await asyncio.gather(turn("a"), turn("b"))

    asyncio.run(main())
    assert order == ["a-in", "a-out", "b-in", "b-out"]


def test_save_creates_missing_directories_and_writes_json(tmp_path, settings, block, clock):
    target = tmp_path / "deep" / "nested"
    store = SessionStore(target)
    s = make_session(settings, block, clock)
    store.save(s)
    path = target / f"{s.session_id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["session_id"] == s.session_id and data["candidate_name"] == "Asha"
    assert data["role_title"] == "Backend Engineer"
    assert not list(target.glob("*.tmp"))  # atomic write leaves no temp file


def test_save_overwrites_the_same_file(tmp_path, settings, block, clock):
    store = SessionStore(tmp_path)
    s = make_session(settings, block, clock)
    store.save(s)
    s.end()
    store.save(s)
    files = list(tmp_path.glob("*.json"))
    assert len(files) == 1 and json.loads(files[0].read_text())["done"] is True


def test_save_keeps_unicode(tmp_path, settings, block, clock):
    store = SessionStore(tmp_path)
    s = make_session(settings, block, clock)
    s.answer("नमस्ते 👋")
    store.save(s)
    data = json.loads((tmp_path / f"{s.session_id}.json").read_text(encoding="utf-8"))
    assert any("नमस्ते 👋" == t["content"] for t in data["transcript"])


def test_save_failure_never_breaks_the_interview(tmp_path, settings, block, clock):
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    store = SessionStore(blocker / "sessions")  # mkdir fails under a file
    with pytest.raises(OSError):
        store.save(make_session(settings, block, clock))
    s = make_session(settings, block, clock, persist=store.save)
    assert s.end().done is True  # the session swallows the save error


def test_finished_interview_is_saved_to_sessions_dir(settings, bank, clock):
    def factory(_s):
        return FakeLLM(["Hello!", "Bye."]), FakeLLM([grades(5)]), FakeLLM([])

    client = TestClient(create_app(settings, bank=bank, llm_factory=factory, clock=clock))
    sid = client.post("/api/sessions", json={"name": "Asha", "company": "Acme", "role": "Backend",
                                             "level": "SDE-1"}).json()["session_id"]
    assert not (settings.sessions_dir / f"{sid}.json").exists()  # nothing written mid-interview
    clock.advance(31 * MIN)
    client.post(f"/api/sessions/{sid}/answer", json={"text": "late"})
    saved = json.loads((settings.sessions_dir / f"{sid}.json").read_text())
    assert saved["done"] is True and saved["answers"]


def test_ended_session_is_saved_with_report_after_report(settings, bank, clock):
    def factory(_s):
        return FakeLLM(["Hello!"]), FakeLLM([]), FakeLLM([])

    client = TestClient(create_app(settings, bank=bank, llm_factory=factory, clock=clock))
    sid = client.post("/api/sessions", json={"name": "Asha", "company": "Acme", "role": "Backend",
                                             "level": "SDE-1"}).json()["session_id"]
    client.post(f"/api/sessions/{sid}/end")
    path = settings.sessions_dir / f"{sid}.json"
    assert json.loads(path.read_text())["report"] is None
    client.get(f"/api/sessions/{sid}/report")
    assert json.loads(path.read_text())["report"] is not None


# ---- ResumeStore ------------------------------------------------------------

def test_resume_missing_ids_return_none():
    store = ResumeStore(FakeClock())
    assert store.get("nope") is None and store.get("") is None


def test_resume_put_returns_unique_hex_ids():
    store = ResumeStore(FakeClock())
    ids = {store.put(resume()) for _ in range(50)}
    assert len(ids) == 50 and all(len(i) == 32 and int(i, 16) >= 0 for i in ids)


def test_resume_ttl_boundary_is_inclusive():
    clock = FakeClock()
    store = ResumeStore(clock)
    rid = store.put(resume())
    clock.advance(TTL_SECONDS)
    assert store.get(rid) is not None  # exactly at the TTL: still there
    clock.advance(0.001)
    assert store.get(rid) is None


def test_resume_default_ttl_is_two_hours():
    assert TTL_SECONDS == 2 * 60 * 60


def test_resume_expired_items_are_swept_on_put():
    clock = FakeClock()
    store = ResumeStore(clock, ttl=10)
    old = store.put(resume())
    clock.advance(11)
    new = store.put(resume())
    assert old not in store._items and new in store._items


def test_resume_custom_ttl_zero_keeps_only_same_instant():
    clock = FakeClock()
    store = ResumeStore(clock, ttl=0)
    rid = store.put(resume())
    assert store.get(rid) is not None
    clock.advance(0.5)
    assert store.get(rid) is None


def test_resume_get_does_not_refresh_ttl():
    clock = FakeClock()
    store = ResumeStore(clock, ttl=10)
    rid = store.put(resume())
    clock.advance(9)
    assert store.get(rid) is not None
    clock.advance(2)
    assert store.get(rid) is None


def test_expired_resume_cannot_start_a_session(settings, bank, clock, monkeypatch):
    from conftest import DATA  # noqa: F401  (bank fixture already built from it)
    from app.resume.plan import TechnicalReference

    parsed = {"headline": "Eng", "skills": ["Python"], "items": [
        {"kind": "project", "title": "Portal", "bullets": ["Built it"], "technologies": ["Python"]}]}
    from pdf_util import RESUME_LINES, make_pdf

    app = create_app(settings, bank=bank, clock=clock, llm_factory=lambda s: (
        FakeLLM(["Hi"]), FakeLLM([]), FakeLLM([])), resume_llm=FakeLLM([parsed]),
        tech=TechnicalReference({"topics": {}, "projects": []}))
    client = TestClient(app)
    up = client.post("/api/resume", files={"file": ("cv.pdf", make_pdf(RESUME_LINES), "application/pdf")}).json()
    item = up["resume"]["items"][0]["id"]
    clock.advance(TTL_SECONDS + 1)
    r = client.post("/api/sessions", json={"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1",
                                           "mode": "resume", "resume_id": up["resume_id"], "item_ids": [item]})
    assert r.status_code == 422 and "expired" in r.json()["detail"]


def test_resumes_are_never_written_to_disk(settings, bank, clock, tmp_path):
    from app.resume.plan import TechnicalReference
    from pdf_util import RESUME_LINES, make_pdf

    parsed = {"headline": "Eng", "skills": [], "items": []}
    app = create_app(settings, bank=bank, clock=clock, resume_llm=FakeLLM([parsed]),
                     tech=TechnicalReference({"topics": {}, "projects": []}))
    TestClient(app).post("/api/resume", files={"file": ("cv.pdf", make_pdf(RESUME_LINES), "application/pdf")})
    written = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert written == []
