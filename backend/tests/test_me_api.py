"""Accounts API: sign-up, sign-in, saved profile and past interviews (in-memory repos).

Also checks that without MongoDB the account routes say so and interviews still go to
JSON files, exactly as before accounts existed.
"""
import json

import pytest
from fastapi.testclient import TestClient

from app.auth import COOKIE_NAME, LoginLimiter
from app.db import memory_repos
from app.llm import FakeLLM
from app.main import create_app

from conftest import FakeClock, grades

MIN = 60
PASSWORD = "longenough"
REPORT = {
    "pillars": {p: {"lacked": False, "reason": "Solid."} for p in ("trustworthiness", "clarity", "correctness", "depth")},
    "topics_to_improve": ["Hash maps"],
}


def factory(_settings):
    return (FakeLLM(["Hello Asha!", "Next question?", "Thanks, goodbye."]),
            FakeLLM([grades(5)] * 3), FakeLLM([REPORT]))


@pytest.fixture
def app_kit(settings, bank, clock):
    """(app, repos, limiter clock)."""
    repos = memory_repos()
    limiter_clock = FakeClock()
    app = create_app(settings, bank=bank, llm_factory=factory, clock=clock, repos=repos,
                     journey_llm=FakeLLM([{"labels": {}}] * 10), login_limiter=LoginLimiter(limiter_clock))
    return app, repos, limiter_clock


@pytest.fixture
def client(app_kit):
    return TestClient(app_kit[0])


def signup(client, email="asha@example.com", password=PASSWORD):
    return client.post("/api/auth/signup", json={"email": email, "password": password})


def login(client, email="asha@example.com", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def start(client, **kw):
    body = {"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1", **kw}
    return client.post("/api/sessions", json=body)


def finish(client, clock, **kw) -> str:
    sid = start(client, **kw).json()["session_id"]
    client.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha."})
    clock.advance(31 * MIN)
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "late"}).json()["done"] is True
    return sid


# ---- sign-up, sign-in, sign-out ----------------------------------------------

def test_companies_says_accounts_are_on(client):
    assert client.get("/api/companies").json()["accounts"] is True


def test_signup_sets_an_httponly_cookie_and_signs_in(client):
    r = signup(client, email="  Asha@Example.COM ")
    assert r.status_code == 201
    user = r.json()["user"]
    assert user["email"] == "asha@example.com" and set(user) == {"id", "email"}
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie
    assert "Max-Age=604800" in cookie and "Secure" not in cookie
    assert client.get("/api/auth/me").json() == {"user": user}


def test_secure_cookie_setting(settings, bank, clock):
    settings.cookie_secure = True
    app = create_app(settings, bank=bank, llm_factory=factory, clock=clock, repos=memory_repos())
    r = signup(TestClient(app, base_url="https://testserver"))
    assert "Secure" in r.headers["set-cookie"]


def test_signup_errors(client):
    assert signup(client, email="not-an-email").json() == {"detail": "Please enter a valid email."}
    assert signup(client, email="not-an-email").status_code == 400
    r = signup(client, password="short")
    assert r.status_code == 400 and r.json()["detail"] == "Use at least 8 characters for your password."
    assert signup(client).status_code == 201
    r = signup(TestClient(client.app), email="ASHA@example.com")
    assert r.status_code == 409 and r.json()["detail"] == "An account with this email already exists."


def test_login_and_logout(client):
    signup(client)
    other = TestClient(client.app)
    assert other.get("/api/auth/me").json() == {"user": None}
    r = login(other, email="ASHA@example.com ")
    assert r.status_code == 200 and r.json()["user"]["email"] == "asha@example.com"
    assert "HttpOnly" in r.headers["set-cookie"]
    assert other.get("/api/auth/me").json()["user"]["email"] == "asha@example.com"

    token = other.cookies[COOKIE_NAME]
    r = other.post("/api/auth/logout")
    assert r.status_code == 204 and COOKIE_NAME in r.headers["set-cookie"]
    assert other.get("/api/auth/me").json() == {"user": None}
    # The old token no longer works, even if a client kept it.
    stale = TestClient(client.app, cookies={COOKIE_NAME: token})
    assert stale.get("/api/auth/me").json() == {"user": None}
    assert stale.get("/api/me/profile").status_code == 401
    # The first client's own sign-in is untouched.
    assert client.get("/api/auth/me").json()["user"] is not None


def test_logout_when_signed_out(client):
    assert client.post("/api/auth/logout").status_code == 204


def test_wrong_password_and_unknown_email(client):
    signup(client)
    fresh = TestClient(client.app)
    for r in (login(fresh, password="wrong-password"), login(fresh, email="nobody@example.com")):
        assert r.status_code == 401 and r.json() == {"detail": "Email or password is wrong."}
    assert fresh.get("/api/auth/me").json() == {"user": None}


def test_limiter_429_after_five_failures(client, app_kit):
    limiter_clock = app_kit[2]
    signup(client)
    fresh = TestClient(client.app)
    for _ in range(5):
        assert login(fresh, password="wrong-password").status_code == 401
    r = login(fresh)  # even the right password waits
    assert r.status_code == 429
    assert r.json()["detail"] == "Too many tries. Please wait 15 minutes and try again."
    assert login(fresh, email="other@example.com").status_code == 401  # per email
    limiter_clock.advance(15 * MIN)
    assert login(fresh).status_code == 200


def test_success_resets_the_limiter(client):
    signup(client)
    fresh = TestClient(client.app)
    for _ in range(4):
        login(fresh, password="wrong-password")
    assert login(fresh).status_code == 200
    for _ in range(4):
        assert login(fresh, password="wrong-password").status_code == 401


def test_bad_bodies_are_422(client):
    assert client.post("/api/auth/signup", json={"email": "a@b.co"}).status_code == 422
    assert client.post("/api/auth/login", json={"email": "a@b.co", "password": "x" * 2000}).status_code == 422


# ---- profile ---------------------------------------------------------------

STUDENT = {
    "name": "Asha", "kind": "student", "degree": "btech", "major": "Computer Science", "year": "final",
    "cgpa": "8.4", "cgpaScale": 10, "internships": "one", "internshipNote": "Infosys, 2 months",
    "interests": ["Backend", "Data"], "goal": "both",
}


def test_profile_needs_sign_in(client):
    assert client.get("/api/me/profile").status_code == 401
    assert client.get("/api/me/profile").json() == {"detail": "Please sign in."}
    assert client.put("/api/me/profile", json={"profile": STUDENT}).status_code == 401


def test_profile_round_trip_with_cgpa(client):
    signup(client)
    assert client.get("/api/me/profile").json() == {"profile": None}
    r = client.put("/api/me/profile", json={"profile": {**STUDENT, "major": "  Computer Science "}})
    assert r.status_code == 200 and r.json() == {"profile": STUDENT}
    assert client.get("/api/me/profile").json() == {"profile": STUDENT}

    pro = {"kind": "professional", "currentRole": "SDE", "experience": "1_3", "company": "Acme",
           "skills": ["Go"], "led": "projects", "targetRole": "Senior SDE"}
    assert client.put("/api/me/profile", json={"profile": pro}).json() == {"profile": pro}
    assert client.get("/api/me/profile").json() == {"profile": pro}


def test_profile_is_per_user(client):
    signup(client)
    client.put("/api/me/profile", json={"profile": STUDENT})
    other = TestClient(client.app)
    signup(other, email="ravi@example.com")
    assert other.get("/api/me/profile").json() == {"profile": None}


@pytest.mark.parametrize("bad", [
    {"cgpa": "11", "cgpaScale": 10},
    {"cgpa": "4.5", "cgpaScale": 4},
    {"cgpa": "eight"},
    {"cgpaScale": 5},
    {"kind": "teacher"},
    {"degree": "phd"},
    {"name": "x" * 81},
    {"internshipNote": "x" * 201},
    {"interests": ["a"] * 6},
    {"skills": ["a"] * 9},
    {"snake_case": "no"},
])
def test_profile_validation(client, bad):
    signup(client)
    assert client.put("/api/me/profile", json={"profile": bad}).status_code == 422


def test_cgpa_is_still_rejected_when_starting_an_interview(client):
    signup(client)
    r = start(client, profile={"kind": "student", "cgpa": "8.4"})
    assert r.status_code == 422
    assert start(client, profile={"kind": "student", "degree": "B.Tech / B.E."}).status_code == 200


# ---- past interviews ---------------------------------------------------------

def test_history_is_scoped_to_the_owner(client, app_kit, clock):
    _, repos, _ = app_kit
    signup(client)
    first = finish(client, clock)
    clock.advance(MIN)
    second = finish(client, clock, mode="behavioral")
    assert client.get(f"/api/sessions/{second}/report").status_code == 200
    assert client.get(f"/api/sessions/{second}/journey").status_code == 200

    listed = client.get("/api/me/interviews").json()["interviews"]
    assert [i["session_id"] for i in listed] == [second, first]  # newest first
    assert listed[0] == {"session_id": second, "company": "Acme", "role_title": "Backend Engineer",
                         "level": "SDE-1", "mode": "behavioral", "started_at": listed[0]["started_at"],
                         "done": True}

    got = client.get(f"/api/me/interviews/{second}").json()
    assert set(got) == {"session_id", "company", "role_title", "level", "mode", "started_at", "done",
                        "candidate_name", "transcript", "report", "journey", "warnings", "end_reason"}
    assert got["warnings"] == 0 and got["end_reason"] in ("completed", "candidate")
    assert got["candidate_name"] == "Asha" and got["transcript"][0]["content"] == "Hello Asha!"
    assert got["report"]["topics_to_improve"] == ["Hash maps"]  # saved once it was written
    assert got["journey"]["nodes"][0]["label"] == "About you"
    assert client.get(f"/api/me/interviews/{first}").json()["report"] is None  # never opened

    other = TestClient(client.app)
    signup(other, email="ravi@example.com")
    assert other.get("/api/me/interviews").json() == {"interviews": []}
    r = other.get(f"/api/me/interviews/{second}")
    assert r.status_code == 404 and r.json() == {"detail": "We couldn't find that interview."}
    assert client.get("/api/me/interviews/nope").status_code == 404


def test_signed_out_interviews_have_no_owner(client, app_kit, clock):
    _, repos, _ = app_kit
    sid = finish(TestClient(client.app), clock)
    assert repos.interviews.get_for(None, sid)["done"] is True  # saved to the database, owner None
    signup(client)
    assert client.get("/api/me/interviews").json() == {"interviews": []}


def test_history_needs_sign_in(client):
    assert client.get("/api/me/interviews").status_code == 401
    assert client.get("/api/me/interviews/x").status_code == 401


def test_ended_early_interview_is_saved(client, clock):
    signup(client)
    sid = start(client).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/end").json()["done"] is True
    assert [i["session_id"] for i in client.get("/api/me/interviews").json()["interviews"]] == [sid]


# ---- without MongoDB ---------------------------------------------------------

@pytest.fixture
def plain(settings, bank, clock):
    app = create_app(settings, bank=bank, llm_factory=factory, clock=clock,
                     journey_llm=FakeLLM([{"labels": {}}] * 10))
    return TestClient(app)


def test_accounts_off(plain):
    off = {"detail": "Accounts are not set up on this server."}
    assert plain.get("/api/companies").json()["accounts"] is False
    for r in (signup(plain), login(plain), plain.get("/api/me/profile"),
              plain.put("/api/me/profile", json={"profile": STUDENT}),
              plain.get("/api/me/interviews"), plain.get("/api/me/interviews/x")):
        assert r.status_code == 404 and r.json() == off
    assert plain.get("/api/auth/me").json() == {"user": None}
    assert plain.post("/api/auth/logout").status_code == 204
    # A leftover cookie is ignored.
    plain.cookies.set(COOKIE_NAME, "whatever")
    assert plain.get("/api/auth/me").json() == {"user": None}


def test_accounts_off_still_writes_json_files(plain, settings, clock):
    sid = finish(plain, clock)
    plain.get(f"/api/sessions/{sid}/report")
    saved = json.loads((settings.sessions_dir / f"{sid}.json").read_text())
    assert saved["done"] is True and saved["report"]["topics_to_improve"] == ["Hash maps"]
    assert "user_id" not in saved
