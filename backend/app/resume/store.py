"""Parsed resumes, held in memory only for a short time and never written to disk."""
from __future__ import annotations

import time
import uuid
from typing import Callable

from .parse import Resume

TTL_SECONDS = 2 * 60 * 60


class ResumeStore:
    def __init__(self, clock: Callable[[], float] = time.time, ttl: float = TTL_SECONDS) -> None:
        self._clock, self._ttl = clock, ttl
        self._items: dict[str, tuple[float, Resume]] = {}

    def put(self, resume: Resume) -> str:
        self._sweep()
        rid = uuid.uuid4().hex
        self._items[rid] = (self._clock(), resume)
        return rid

    def get(self, rid: str) -> Resume | None:
        self._sweep()
        hit = self._items.get(rid)
        return hit[1] if hit else None

    def _sweep(self) -> None:
        now = self._clock()
        for rid in [r for r, (t, _) in self._items.items() if now - t > self._ttl]:
            del self._items[rid]
