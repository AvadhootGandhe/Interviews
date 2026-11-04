"""Where interviews live: in progress, and once finished.

In progress:
- with a `LiveRepo` (MongoDB), each request loads the interview from the database and saves
  it back, so any server instance (e.g. any Vercel function) can carry on the next turn;
- without one, interview objects stay in this process's memory.

Finished: with an `InterviewRepo` (MongoDB), `save` upserts the interview with its owner's
user id; without one it writes `<session_id>.json` to the sessions directory.
"""
from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .db import InterviewRepo, LiveRepo
from .interview.session import InterviewSession


class SessionConflict(Exception):
    """Another request saved this interview first (e.g. a double-sent answer)."""


@dataclass
class Loaded:
    """An interview loaded for one request, with what is needed to save it back."""

    session: InterviewSession
    owner_id: str | None
    version: int = 0


Rebuild = Callable[[dict], InterviewSession]  # snapshot -> session with fresh collaborators


class SessionStore:
    def __init__(self, directory: Path, interviews: InterviewRepo | None = None,
                 live: LiveRepo | None = None, rebuild: Rebuild | None = None) -> None:
        if live is not None and rebuild is None:
            raise ValueError("A live repo needs a rebuild function")
        self._dir = Path(directory)
        self._interviews = interviews
        self._live = live
        self._rebuild = rebuild
        self._sessions: dict[str, InterviewSession] = {}
        self._owners: dict[str, str | None] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    def add(self, session: InterviewSession, owner_id: str | None = None) -> None:
        """Register a started interview; `owner_id` is the signed-in user's id, if any."""
        if self._live is not None:
            self._live.create({**session.snapshot(), "owner_id": owner_id})
            return
        self._sessions[session.session_id] = session
        self._owners[session.session_id] = owner_id

    def load(self, session_id: str) -> Loaded | None:
        if self._live is None:
            session = self._sessions.get(session_id)
            return Loaded(session, self._owners.get(session_id)) if session else None
        doc = self._live.get(session_id)
        if doc is None:
            return None
        assert self._rebuild is not None
        return Loaded(self._rebuild(doc), doc.get("owner_id"), doc.get("version", 0))

    def get(self, session_id: str) -> InterviewSession | None:
        loaded = self.load(session_id)
        return loaded.session if loaded else None

    def commit(self, loaded: Loaded) -> None:
        """Save a turn's changes. Raises SessionConflict if another request saved first."""
        if self._live is None:
            return  # the object in memory is already up to date
        doc = {**loaded.session.snapshot(), "owner_id": loaded.owner_id}
        if not self._live.replace(loaded.session.session_id, doc, loaded.version):
            raise SessionConflict(loaded.session.session_id)
        loaded.version += 1

    def commit_result(self, loaded: Loaded, field: str) -> None:
        """Save only the report or the path map. They are built side by side, so neither
        may overwrite the other's document."""
        if self._live is None:
            return
        self._live.set_fields(loaded.session.session_id, {field: loaded.session.snapshot()[field]})

    def lock(self, key: str) -> asyncio.Lock:
        """Per-interview lock in this process, so a double-click cannot run two turns at once.
        Across instances, `commit`'s version check does the same job."""
        return self._locks.setdefault(key, asyncio.Lock())

    def save(self, session: InterviewSession, owner_id: str | None = None) -> None:
        """Keep a finished interview (Past interviews, or a JSON file)."""
        if self._interviews is not None:
            owner = owner_id if owner_id is not None else self._owners.get(session.session_id)
            self._interviews.upsert({**session.export(), "user_id": owner})
            return
        self._dir.mkdir(parents=True, exist_ok=True)
        target = self._dir / f"{session.session_id}.json"
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(session.export(), indent=2), encoding="utf-8")
        os.replace(tmp, target)
