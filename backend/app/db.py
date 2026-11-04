"""Storage seam for accounts, profiles and finished interviews.

One Protocol per collection, a MongoDB implementation (sync pymongo, called through
`asyncio.to_thread` by the routes) and an in-memory fake with the same behaviour for
tests and the stand-in server. `connect(settings)` returns `None` when MONGODB_URI is
not set: then there are no accounts and finished interviews go to JSON files.

Sign-in tokens are never stored: an auth session keeps only sha256(token).
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import secrets
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Protocol

from .config import Settings
from .security import HitStore, MemoryHitStore, MongoHitStore

SESSION_DAYS = 7  # sign in again after a week
LIVE_HOURS = 2  # a live interview is deleted this long after its last change
SUMMARY_FIELDS = ("session_id", "company", "role_title", "level", "mode", "started_at", "done")

Clock = Callable[[], datetime]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _aware(value: datetime) -> datetime:
    # pymongo returns naive UTC datetimes unless tz_aware is set.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class User:
    id: str
    email: str
    password_hash: str

    def public(self) -> dict:
        return {"id": self.id, "email": self.email}


class DuplicateEmail(Exception):
    """An account with this email already exists."""


class UserRepo(Protocol):
    def create(self, email: str, password_hash: str) -> User: ...
    def by_email(self, email: str) -> User | None: ...
    def by_id(self, user_id: str) -> User | None: ...


class AuthSessionRepo(Protocol):
    def create(self, user_id: str) -> str: ...
    def user_for(self, token: str) -> str | None: ...
    def delete(self, token: str) -> None: ...
    def delete_for_user(self, user_id: str) -> None: ...


class ProfileRepo(Protocol):
    def get(self, user_id: str) -> dict | None: ...
    def put(self, user_id: str, profile: dict) -> None: ...


class InterviewRepo(Protocol):
    def upsert(self, doc: dict) -> None: ...
    def list_for(self, user_id: str) -> list[dict]: ...
    def get_for(self, user_id: str, session_id: str) -> dict | None: ...


class LiveRepo(Protocol):
    """Interviews in progress, so any server instance can carry on the next turn.

    Each write bumps `version`; `replace` succeeds only if nobody saved in between.
    Documents expire `LIVE_HOURS` after their last write.
    """

    def create(self, doc: dict) -> None: ...
    def get(self, session_id: str) -> dict | None: ...
    def replace(self, session_id: str, doc: dict, version: int) -> bool: ...
    def set_fields(self, session_id: str, fields: dict) -> None: ...


@dataclass
class Repos:
    users: UserRepo
    auth_sessions: AuthSessionRepo
    profiles: ProfileRepo
    interviews: InterviewRepo
    hits: HitStore = dataclasses.field(default_factory=MemoryHitStore)  # rate-limit counts
    live: LiveRepo | None = None  # None: live interviews stay in this process's memory


def _without_missing_results(doc: dict) -> dict:
    """The report and path map may be written by different server instances at the same
    time; a save that has not got one yet must not erase the other's."""
    return {k: v for k, v in doc.items() if not (k in ("report", "journey") and v is None)}


def _summary(doc: dict) -> dict:
    return {k: doc.get(k) for k in SUMMARY_FIELDS}


def _newest_first(doc: dict) -> float:
    return doc.get("started_at") or 0.0


# ---- in-memory fakes ------------------------------------------------------

class MemoryUserRepo:
    def __init__(self) -> None:
        self._by_id: dict[str, User] = {}
        self._lock = threading.Lock()

    def create(self, email: str, password_hash: str) -> User:
        email = email.strip().lower()
        with self._lock:
            if any(u.email == email for u in self._by_id.values()):
                raise DuplicateEmail(email)
            user = User(id=uuid.uuid4().hex, email=email, password_hash=password_hash)
            self._by_id[user.id] = user
            return user

    def by_email(self, email: str) -> User | None:
        email = email.strip().lower()
        return next((u for u in self._by_id.values() if u.email == email), None)

    def by_id(self, user_id: str) -> User | None:
        return self._by_id.get(user_id)


class MemoryAuthSessionRepo:
    def __init__(self, now: Clock = utcnow) -> None:
        self._now = now
        self._rows: dict[str, tuple[str, datetime]] = {}  # sha256(token) -> (user_id, expires_at)

    def create(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        self._rows[token_hash(token)] = (user_id, self._now() + timedelta(days=SESSION_DAYS))
        return token

    def user_for(self, token: str) -> str | None:
        row = self._rows.get(token_hash(token))
        if row is None or row[1] <= self._now():
            return None
        return row[0]

    def delete(self, token: str) -> None:
        self._rows.pop(token_hash(token), None)

    def delete_for_user(self, user_id: str) -> None:
        for key in [k for k, (uid, _) in self._rows.items() if uid == user_id]:
            del self._rows[key]


class MemoryProfileRepo:
    def __init__(self) -> None:
        self._rows: dict[str, dict] = {}

    def get(self, user_id: str) -> dict | None:
        row = self._rows.get(user_id)
        return copy.deepcopy(row) if row is not None else None

    def put(self, user_id: str, profile: dict) -> None:
        self._rows[user_id] = copy.deepcopy(profile)


class MemoryInterviewRepo:
    def __init__(self) -> None:
        self._rows: dict[str, dict] = {}

    def upsert(self, doc: dict) -> None:
        row = self._rows.setdefault(doc["session_id"], {})
        row.update(copy.deepcopy(_without_missing_results(doc)))

    def list_for(self, user_id: str) -> list[dict]:
        mine = [d for d in self._rows.values() if d.get("user_id") == user_id]
        return [_summary(d) for d in sorted(mine, key=_newest_first, reverse=True)]

    def get_for(self, user_id: str, session_id: str) -> dict | None:
        doc = self._rows.get(session_id)
        if doc is None or doc.get("user_id") != user_id:
            return None
        return copy.deepcopy(doc)


class MemoryLiveRepo:
    """Same behaviour as MongoLiveRepo, for tests (e.g. two app instances sharing one)."""

    def __init__(self, now: Clock = utcnow) -> None:
        self._now = now
        self._rows: dict[str, dict] = {}
        self._lock = threading.Lock()

    def _expires(self) -> datetime:
        return self._now() + timedelta(hours=LIVE_HOURS)

    def create(self, doc: dict) -> None:
        with self._lock:
            self._rows[doc["session_id"]] = {**copy.deepcopy(doc), "version": 0, "expires_at": self._expires()}

    def get(self, session_id: str) -> dict | None:
        row = self._rows.get(session_id)
        if row is None or row["expires_at"] <= self._now():
            return None
        return copy.deepcopy(row)

    def replace(self, session_id: str, doc: dict, version: int) -> bool:
        with self._lock:
            row = self._rows.get(session_id)
            if row is None or row["version"] != version:
                return False
            self._rows[session_id] = {**copy.deepcopy(doc), "version": version + 1, "expires_at": self._expires()}
            return True

    def set_fields(self, session_id: str, fields: dict) -> None:
        with self._lock:
            row = self._rows.get(session_id)
            if row is not None:
                row.update(copy.deepcopy(fields))
                row["expires_at"] = self._expires()


def memory_repos(now: Clock = utcnow) -> Repos:
    return Repos(MemoryUserRepo(), MemoryAuthSessionRepo(now), MemoryProfileRepo(), MemoryInterviewRepo())


# ---- MongoDB --------------------------------------------------------------

class MongoUserRepo:
    def __init__(self, collection: Any) -> None:
        self._c = collection

    def ensure_indexes(self) -> None:
        self._c.create_index("email", unique=True)  # emails are stored lower-cased

    @staticmethod
    def _user(doc: dict | None) -> User | None:
        if doc is None:
            return None
        return User(id=str(doc["_id"]), email=doc["email"], password_hash=doc["password_hash"])

    def create(self, email: str, password_hash: str) -> User:
        from pymongo.errors import DuplicateKeyError

        email = email.strip().lower()
        user_id = uuid.uuid4().hex
        try:
            self._c.insert_one({"_id": user_id, "email": email, "password_hash": password_hash,
                                "created_at": utcnow()})
        except DuplicateKeyError:
            raise DuplicateEmail(email) from None
        return User(id=user_id, email=email, password_hash=password_hash)

    def by_email(self, email: str) -> User | None:
        return self._user(self._c.find_one({"email": email.strip().lower()}))

    def by_id(self, user_id: str) -> User | None:
        return self._user(self._c.find_one({"_id": user_id}))


class MongoAuthSessionRepo:
    def __init__(self, collection: Any, now: Clock = utcnow) -> None:
        self._c = collection
        self._now = now

    def ensure_indexes(self) -> None:
        self._c.create_index("expires_at", expireAfterSeconds=0)  # Mongo deletes expired sign-ins
        self._c.create_index("user_id")

    def create(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        self._c.insert_one({"_id": token_hash(token), "user_id": user_id,
                            "expires_at": self._now() + timedelta(days=SESSION_DAYS)})
        return token

    def user_for(self, token: str) -> str | None:
        doc = self._c.find_one({"_id": token_hash(token)})
        # The TTL sweep runs about once a minute, so check the expiry here too.
        if doc is None or _aware(doc["expires_at"]) <= self._now():
            return None
        return doc["user_id"]

    def delete(self, token: str) -> None:
        self._c.delete_one({"_id": token_hash(token)})

    def delete_for_user(self, user_id: str) -> None:
        self._c.delete_many({"user_id": user_id})


class MongoProfileRepo:
    def __init__(self, collection: Any) -> None:
        self._c = collection

    def get(self, user_id: str) -> dict | None:
        doc = self._c.find_one({"_id": user_id})
        return doc["profile"] if doc else None

    def put(self, user_id: str, profile: dict) -> None:
        self._c.replace_one({"_id": user_id}, {"_id": user_id, "profile": profile,
                                               "updated_at": utcnow()}, upsert=True)


class MongoInterviewRepo:
    def __init__(self, collection: Any) -> None:
        self._c = collection

    def ensure_indexes(self) -> None:
        self._c.create_index([("user_id", 1), ("started_at", -1)])

    def upsert(self, doc: dict) -> None:
        self._c.update_one({"_id": doc["session_id"]}, {"$set": _without_missing_results(doc)}, upsert=True)

    def list_for(self, user_id: str) -> list[dict]:
        fields = {k: 1 for k in SUMMARY_FIELDS} | {"_id": 0}
        return [_summary(d) for d in self._c.find({"user_id": user_id}, fields).sort("started_at", -1)]

    def get_for(self, user_id: str, session_id: str) -> dict | None:
        return self._c.find_one({"_id": session_id, "user_id": user_id}, {"_id": 0})


class MongoLiveRepo:
    def __init__(self, collection: Any, now: Clock = utcnow) -> None:
        self._c = collection
        self._now = now

    def ensure_indexes(self) -> None:
        self._c.create_index("expires_at", expireAfterSeconds=0)  # Mongo deletes idle interviews

    def _expires(self) -> datetime:
        return self._now() + timedelta(hours=LIVE_HOURS)

    def create(self, doc: dict) -> None:
        self._c.insert_one({**doc, "_id": doc["session_id"], "version": 0, "expires_at": self._expires()})

    def get(self, session_id: str) -> dict | None:
        doc = self._c.find_one({"_id": session_id}, {"_id": 0})
        # The TTL sweep runs about once a minute, so check the expiry here too.
        if doc is None or _aware(doc["expires_at"]) <= self._now():
            return None
        return doc

    def replace(self, session_id: str, doc: dict, version: int) -> bool:
        result = self._c.replace_one(
            {"_id": session_id, "version": version},
            {**doc, "_id": session_id, "version": version + 1, "expires_at": self._expires()},
        )
        return result.matched_count == 1

    def set_fields(self, session_id: str, fields: dict) -> None:
        self._c.update_one({"_id": session_id}, {"$set": {**fields, "expires_at": self._expires()}})


def mongo_repos(database: Any, now: Clock = utcnow) -> Repos:
    """Repos over a pymongo (or mongomock) database, with indexes created."""
    users = MongoUserRepo(database["users"])
    auth_sessions = MongoAuthSessionRepo(database["auth_sessions"], now)
    interviews = MongoInterviewRepo(database["interviews"])
    hits = MongoHitStore(database["rate_limits"])
    live = MongoLiveRepo(database["live_interviews"], now)
    for repo in (users, auth_sessions, interviews, hits, live):
        repo.ensure_indexes()
    return Repos(users, auth_sessions, MongoProfileRepo(database["profiles"]), interviews, hits, live)


def connect(settings: Settings) -> Repos | None:
    """MongoDB repos, or None when MONGODB_URI is not set (no accounts, JSON files)."""
    if not settings.mongodb_uri:
        return None
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError

    uri = settings.mongodb_uri
    options: dict[str, Any] = {
        "serverSelectionTimeoutMS": 5000,  # Atlas can take a moment on a cold start
        "maxPoolSize": 10,  # serverless: many small instances share Atlas's connection limit
        "appname": "ai-interview",
    }
    if uri.startswith("mongodb+srv://") or "tls=true" in uri.lower() or "ssl=true" in uri.lower():
        import certifi  # a known CA bundle, so TLS to Atlas works on every OS

        options["tlsCAFile"] = certifi.where()
    client: MongoClient = MongoClient(uri, **options)
    try:
        return mongo_repos(client[settings.mongodb_db])
    except PyMongoError as exc:
        client.close()
        raise RuntimeError(
            f"Could not reach MongoDB at MONGODB_URI ({exc.__class__.__name__}). "
            "Check the URI, the database user's password and Atlas Network Access "
            "(see steps_mongo.md), or remove MONGODB_URI to run without accounts."
        ) from None
