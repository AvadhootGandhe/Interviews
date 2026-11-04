"""MongoDB repos (app/db.py) against mongomock, plus the in-memory fakes behaving the same."""
from datetime import datetime, timedelta, timezone

import mongomock
import pytest

from app.config import Settings
from app.db import (
    DuplicateEmail, MongoAuthSessionRepo, connect, memory_repos, mongo_repos, token_hash,
)


# mongomock itself calls the deprecated datetime.utcnow().
pytestmark = pytest.mark.filterwarnings("ignore:datetime.datetime.utcnow:DeprecationWarning")


class Now:
    """Starts at the real time: mongomock applies the TTL index against the real clock."""

    def __init__(self) -> None:
        self.value = datetime.now(timezone.utc).replace(microsecond=0)

    def __call__(self) -> datetime:
        return self.value


@pytest.fixture
def database():
    return mongomock.MongoClient()["ai_interview_test"]


@pytest.fixture(params=["mongo", "memory"])
def kit(request, database):
    """(repos, now) for both implementations, so they are held to the same behaviour."""
    now = Now()
    repos = mongo_repos(database, now) if request.param == "mongo" else memory_repos(now)
    return repos, now


def test_users_unique_lowercased_email(kit):
    repos, _ = kit
    user = repos.users.create(" Asha@Example.com ", "hash1")
    assert user.email == "asha@example.com" and user.id
    with pytest.raises(DuplicateEmail):
        repos.users.create("ASHA@example.com", "hash2")
    assert repos.users.by_email("asha@EXAMPLE.com") == user
    assert repos.users.by_id(user.id) == user
    assert repos.users.by_email("nobody@example.com") is None
    assert repos.users.by_id("nope") is None
    assert user.public() == {"id": user.id, "email": "asha@example.com"}


def test_auth_sessions_expire_after_7_days(kit):
    repos, now = kit
    token = repos.auth_sessions.create("u1")
    assert len(token) >= 32
    assert repos.auth_sessions.user_for(token) == "u1"
    assert repos.auth_sessions.user_for("other") is None
    now.value += timedelta(days=6, hours=23)
    assert repos.auth_sessions.user_for(token) == "u1"
    now.value += timedelta(hours=2)
    assert repos.auth_sessions.user_for(token) is None


def test_auth_session_delete(kit):
    repos, _ = kit
    token = repos.auth_sessions.create("u1")
    repos.auth_sessions.delete(token)
    assert repos.auth_sessions.user_for(token) is None
    repos.auth_sessions.delete(token)  # safe to repeat


def test_mongo_auth_sessions_store_only_the_hash(database):
    now = Now()
    repo = MongoAuthSessionRepo(database["auth_sessions"], now)
    token = repo.create("u1")
    doc = database["auth_sessions"].find_one()
    assert doc["_id"] == token_hash(token) and token not in str(doc)
    expires = doc["expires_at"].replace(tzinfo=timezone.utc)
    assert expires == now.value + timedelta(days=7)


def test_mongo_indexes(database):
    mongo_repos(database)
    users = database["users"].index_information()
    assert any(i.get("unique") and i["key"] == [("email", 1)] for i in users.values())
    sessions = database["auth_sessions"].index_information()
    assert any(i.get("expireAfterSeconds") == 0 and i["key"] == [("expires_at", 1)] for i in sessions.values())
    interviews = database["interviews"].index_information()
    assert any(i["key"] == [("user_id", 1), ("started_at", -1)] for i in interviews.values())


def test_profiles_round_trip(kit):
    repos, _ = kit
    assert repos.profiles.get("u1") is None
    repos.profiles.put("u1", {"kind": "student", "cgpa": "8.4", "cgpaScale": 10})
    assert repos.profiles.get("u1") == {"kind": "student", "cgpa": "8.4", "cgpaScale": 10}
    repos.profiles.put("u1", {"kind": "professional"})
    assert repos.profiles.get("u1") == {"kind": "professional"}
    assert repos.profiles.get("u2") is None


def interview(sid, user_id, started_at, **kw):
    return {"session_id": sid, "user_id": user_id, "company": "Acme", "role": "Backend",
            "role_title": "Backend Engineer", "level": "SDE-1", "mode": "behavioral",
            "started_at": started_at, "done": True, "candidate_name": "Asha",
            "transcript": [{"role": "interviewer", "content": "Hi"}], "answers": [],
            "report": None, "journey": None, **kw}


def test_interviews_upsert_list_and_get(kit):
    repos, _ = kit
    repos.interviews.upsert(interview("a", "u1", 100.0))
    repos.interviews.upsert(interview("b", "u1", 300.0))
    repos.interviews.upsert(interview("c", "u2", 200.0))
    repos.interviews.upsert(interview("d", None, 400.0))  # signed out
    repos.interviews.upsert(interview("a", "u1", 100.0, report={"topics_to_improve": ["x"]}))  # later save

    listed = repos.interviews.list_for("u1")
    assert [i["session_id"] for i in listed] == ["b", "a"]  # newest first, only mine
    assert set(listed[0]) == {"session_id", "company", "role_title", "level", "mode", "started_at", "done"}

    got = repos.interviews.get_for("u1", "a")
    assert got["report"] == {"topics_to_improve": ["x"]} and "_id" not in got
    assert repos.interviews.get_for("u2", "a") is None  # not the owner
    assert repos.interviews.get_for("u1", "zzz") is None


def test_connect_without_uri_is_none(tmp_path):
    assert connect(Settings(_env_file=None, mongodb_uri="  ", sessions_dir=tmp_path)) is None
    assert Settings(_env_file=None, mongodb_uri="  ").mongodb_uri is None
