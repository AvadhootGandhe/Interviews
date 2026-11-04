"""Email and password accounts: hashing, a login limiter and the signed-in user.

Passwords are hashed with argon2. The sign-in cookie holds a random token; the server
keeps only its sha256 (see `db.AuthSessionRepo`). Accounts exist only when MongoDB is
set up (`app.state.repos` is not None).
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Callable

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request

from .db import SESSION_DAYS, Repos, User
from .security import HitStore, MemoryHitStore, short_hash

COOKIE_NAME = "ai_interview_session"
COOKIE_MAX_AGE = SESSION_DAYS * 24 * 60 * 60
MIN_PASSWORD = 8
MAX_PASSWORD = 1024  # hashing has a cost; refuse absurd inputs

ACCOUNTS_OFF = "Accounts are not set up on this server."
SIGN_IN_FIRST = "Please sign in."

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_hasher = PasswordHasher()
# Verified when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def normalise_email(email: str) -> str:
    return email.strip().lower()


def valid_email(email: str) -> bool:
    return len(email) <= 254 and bool(_EMAIL.match(email))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


class LoginLimiter:
    """At most `max_failures` failed logins per email, and `max_ip_failures` per IP (many
    emails tried from one place), within `window` seconds (a sliding window).

    Counts live in a `HitStore`: MongoDB when configured, so all server instances share them.
    """

    def __init__(self, clock: Callable[[], float] = time.time, max_failures: int = 5,
                 window: float = 15 * 60, store: HitStore | None = None,
                 max_ip_failures: int = 20) -> None:
        self._clock = clock
        self._max = max_failures
        self._max_ip = max_ip_failures
        self._window = window
        self.store: HitStore = store or MemoryHitStore()

    @staticmethod
    def _email_key(email: str) -> str:
        return f"login:email:{short_hash(email)}"

    @staticmethod
    def _ip_key(ip: str) -> str:
        return f"login:ip:{short_hash(ip)}"

    def blocked(self, email: str, ip: str | None = None) -> bool:
        now = self._clock()
        if self.store.count(self._email_key(email), now, self._window) >= self._max:
            return True
        return ip is not None and self.store.count(self._ip_key(ip), now, self._window) >= self._max_ip

    def fail(self, email: str, ip: str | None = None) -> None:
        now = self._clock()
        self.store.add(self._email_key(email), now, self._window, self._max)
        if ip is not None:
            self.store.add(self._ip_key(ip), now, self._window, self._max_ip)

    def reset(self, email: str) -> None:
        self.store.clear(self._email_key(email))


def repos_of(request: Request) -> Repos | None:
    return request.app.state.repos


async def current_user(request: Request) -> User | None:
    """FastAPI dependency: the signed-in user, or None (also when accounts are off)."""
    repos = repos_of(request)
    token = request.cookies.get(COOKIE_NAME)
    if repos is None or not token:
        return None
    user_id = await asyncio.to_thread(repos.auth_sessions.user_for, token)
    if user_id is None:
        return None
    return await asyncio.to_thread(repos.users.by_id, user_id)


def require_repos(request: Request) -> Repos:
    repos = repos_of(request)
    if repos is None:
        raise HTTPException(404, ACCOUNTS_OFF)
    return repos


async def require_user(request: Request) -> User:
    """FastAPI dependency: the signed-in user; 404 without accounts, 401 when signed out."""
    require_repos(request)
    user = await current_user(request)
    if user is None:
        raise HTTPException(401, SIGN_IN_FIRST)
    return user
