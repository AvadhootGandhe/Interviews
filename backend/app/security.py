"""Request safety: rate limits, the client's IP, the Origin check, security headers and an audit log.

Rate limits count hits in a `HitStore`. With MongoDB the counts live in the database, so every
server instance (e.g. each Vercel function) shares them; without it they live in memory.
"""
from __future__ import annotations

import hashlib
import logging
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Protocol
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# Requests per client IP: (most hits, window in seconds). One interview needs about 25 answers,
# one voice token and one or two speech clips per turn.
LIMITS: dict[str, tuple[int, float]] = {
    "signup": (5, 60 * 60),
    "login": (30, 15 * 60),          # attempts per IP; failed logins are also counted per email
    "start": (12, 60 * 60),          # each start calls the interviewer model
    "answer": (60, 10 * 60),
    "resume": (10, 60 * 60),         # each upload calls the resume model
    "voice_token": (60, 10 * 60),
    "voice_speak": (90, 10 * 60),
    "report": (40, 10 * 60),
}
TOO_MANY = "Too many requests. Please wait a few minutes and try again."

# Headers on every API response: no sniffing, no framing, no caching of personal data.
API_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}


def short_hash(value: str) -> str:
    """A stable, non-reversible tag for logs and storage keys (emails, IPs)."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]


# ---- audit log ---------------------------------------------------------------

audit_log = logging.getLogger("app.audit")


def setup_audit_log() -> None:
    """Send audit events to stderr (Vercel keeps function logs) without touching other loggers."""
    if not audit_log.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(asctime)s audit %(message)s"))
        audit_log.addHandler(handler)
        audit_log.setLevel(logging.INFO)
        audit_log.propagate = False


def audit(event: str, **fields: Any) -> None:
    detail = " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)
    audit_log.info("%s %s", event, detail)


# ---- client IP -----------------------------------------------------------------

def client_ip(request: Request, trust_proxy: bool) -> str:
    """The caller's IP. Proxy headers are read only when the proxy is trusted (e.g. Vercel,
    which overwrites them), otherwise anyone could fake them to dodge the limits."""
    if trust_proxy:
        for name in ("x-real-ip", "x-vercel-forwarded-for", "x-forwarded-for"):
            value = request.headers.get(name, "").split(",")[0].strip()
            if value:
                return value
    return request.client.host if request.client else "unknown"


def is_local(request: Request) -> bool:
    return (request.url.hostname or "") in LOCAL_HOSTS


# ---- Origin check (CSRF defence in depth; the cookie is also SameSite=Lax) -------

def origin_allowed(method: str, origin: str | None, fetch_site: str | None, host: str | None,
                   allowed: list[str]) -> bool:
    """May a request that changes state go ahead? Safe methods always may.

    Browsers send Origin on every POST/PUT; a request without one is not from a browser
    form on another site. A browser request must come from this site or a listed origin.
    """
    if method.upper() in SAFE_METHODS:
        return True
    if fetch_site == "same-origin":
        # Set by the browser itself and impossible for a page to fake. It stays right behind
        # proxies and rewrites (Vite's dev proxy, Vercel), which change the Host header.
        return True
    if origin is None:
        return fetch_site in (None, "same-origin", "none")
    if origin in allowed:
        return True
    parts = urlsplit(origin)
    return bool(host) and origin != "null" and parts.netloc.lower() == (host or "").lower()


# ---- hit counting --------------------------------------------------------------

class HitStore(Protocol):
    def add(self, key: str, now: float, window: float, keep: int) -> int:
        """Record a hit; return the hits inside the window, this one included."""
        ...

    def count(self, key: str, now: float, window: float) -> int: ...
    def clear(self, key: str) -> None: ...


class MemoryHitStore:
    """Per-process counts. Fine for one server and tests; on serverless each instance has its own."""

    SWEEP_EVERY = 1000

    def __init__(self) -> None:
        self._hits: dict[str, tuple[deque[float], float]] = {}
        self._lock = threading.Lock()
        self._adds = 0

    def add(self, key: str, now: float, window: float, keep: int) -> int:
        with self._lock:
            times, _ = self._hits.get(key, (deque(maxlen=max(keep, 1)), window))
            times.append(now)
            self._hits[key] = (times, window)
            self._adds += 1
            if self._adds % self.SWEEP_EVERY == 0:
                self._sweep(now)
            return sum(1 for t in times if t > now - window)

    def count(self, key: str, now: float, window: float) -> int:
        with self._lock:
            hit = self._hits.get(key)  # reading never creates an entry
            return sum(1 for t in hit[0] if t > now - window) if hit else 0

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def _sweep(self, now: float) -> None:
        for key in [k for k, (times, window) in self._hits.items() if not times or times[-1] <= now - window]:
            del self._hits[key]

    def __len__(self) -> int:
        return len(self._hits)


class MongoHitStore:
    """Counts shared by every server instance. Mongo deletes idle keys via a TTL index."""

    def __init__(self, collection: Any) -> None:
        self._c = collection

    def ensure_indexes(self) -> None:
        self._c.create_index("expires_at", expireAfterSeconds=0)

    def add(self, key: str, now: float, window: float, keep: int) -> int:
        self._c.update_one(
            {"_id": key},
            {"$push": {"t": {"$each": [now], "$slice": -max(keep, 1)}},
             "$set": {"expires_at": datetime.fromtimestamp(now + window, timezone.utc)}},
            upsert=True,
        )
        return self.count(key, now, window)

    def count(self, key: str, now: float, window: float) -> int:
        doc = self._c.find_one({"_id": key})
        return sum(1 for t in doc["t"] if t > now - window) if doc else 0

    def clear(self, key: str) -> None:
        self._c.delete_one({"_id": key})


@dataclass
class RateLimiter:
    """Per-IP request limits from `LIMITS`."""

    store: HitStore
    clock: Callable[[], float] = time.time
    limits: dict[str, tuple[int, float]] | None = None

    def allow(self, bucket: str, ident: str) -> bool:
        limit, window = (self.limits or LIMITS)[bucket]
        hits = self.store.add(f"rl:{bucket}:{short_hash(ident)}", self.clock(), window, limit + 1)
        return hits <= limit

    def check(self, bucket: str, request: Request, trust_proxy: bool) -> None:
        ip = client_ip(request, trust_proxy)
        if not self.allow(bucket, ip):
            audit("rate_limited", bucket=bucket, ip=ip)
            raise HTTPException(429, TOO_MANY)
