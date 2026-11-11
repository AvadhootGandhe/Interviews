"""InterviewSession: the deep module behind the whole interview.

Interface: start(), answer(text), report(). Everything else (timer, follow-up
counting, question picking, grading, phrasing) is hidden here. Collaborators are
passed in, and the clock is injected so tests can move time without sleeping.

answer() is atomic: if any model call fails, no state changes and the same
answer can be sent again.

Conduct: an answer the evaluator flags as disrespectful or deliberately off topic is
not graded. Alex warns and asks the same question again; the offence that reaches
MAX_CONDUCT_STRIKES ends the interview with a fixed message (no model call).
"""
from __future__ import annotations

import hashlib
import logging
import random
import time
import uuid
from dataclasses import asdict, dataclass, replace
from typing import Callable

from ..config import Settings
from ..question_bank import ReferenceBlock
from .evaluator import Evaluator
from .interviewer import (
    END_REQUESTED_MESSAGE,
    RESUME_FINAL_FALLBACK,
    WARNING_EARLY,
    WARNING_FINAL,
    WARNING_REASONS,
    Interviewer,
    terminate_message,
)
from .models import (
    Action,
    CurrentQuestion,
    EndReason,
    EvaluatedAnswer,
    Evaluation,
    Journey,
    Reply,
    Report,
    Turn,
)
from .journey import JourneyBuilder
from .policy import PolicyState, is_weak, next_step
from .report import Reporter

log = logging.getLogger(__name__)

INTRO_TEXT = "Tell me about yourself."
_ORDINALS = ("first", "second", "third", "fourth", "fifth")
_NUDGE = "Take your time, whenever you're ready."

_DEFAULT_ANGLE = {
    "trustworthiness": "Ask for a specific example of something they personally did, and what exactly their own part was.",
    "clarity": "Ask them to restate their answer more simply and directly.",
    "correctness": "Ask them to walk through the part of their answer that seems off, step by step.",
    "depth": "Ask why they chose that approach and what trade-offs or edge cases they considered.",
}


class SessionClosed(Exception):
    """The interview is already finished."""


class SessionNotStarted(Exception):
    """start() has not been called yet."""


class SessionNotDone(Exception):
    """The report is only available once the interview has finished."""


@dataclass
class _Step:
    """The next move, fully worked out but not yet committed to the session."""

    action: Action
    payload: dict
    current: CurrentQuestion
    derived_chain: int
    used_topics: list[str]
    final_asked: bool
    candidate_asked: bool = False
    from_message: bool = False  # the question is whatever the interviewer ends up saying


def _root_id(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:12]


class InterviewSession:
    def __init__(
        self,
        *,
        candidate_name: str,
        company: str,
        role: str,
        level: str,
        interviewer: Interviewer,
        evaluator: Evaluator,
        reporter: Reporter,
        block: ReferenceBlock,
        settings: Settings,
        clock: Callable[[], float] = time.time,
        rng: random.Random | None = None,
        persist: Callable[["InterviewSession"], None] | None = None,
        session_id: str | None = None,
        journey_builder: JourneyBuilder | None = None,
    ) -> None:
        self.session_id = session_id or uuid.uuid4().hex
        self.candidate_name = candidate_name
        self.company = company
        self.role = role
        self.level = level
        self._interviewer = interviewer
        self._evaluator = evaluator
        self._reporter = reporter
        self._journey_builder = journey_builder or JourneyBuilder(None)
        self._block = block
        self._rng = rng or random.Random()
        self._settings = settings
        self._clock = clock
        self._persist = persist

        self._started_at: float | None = None
        self._transcript: list[Turn] = []
        self._answers: list[EvaluatedAnswer] = []
        self._current: CurrentQuestion | None = None
        self._used_topics: list[str] = []
        self._derived_chain = 0
        self._final_asked = False
        self._candidate_asked = False
        self._done = False
        self._warnings = 0  # conduct warnings given so far
        self._end_reason: EndReason | None = None
        self._report: Report | None = None
        self._journey: Journey | None = None

    # -- interface -------------------------------------------------------

    @property
    def done(self) -> bool:
        return self._done

    def start(self) -> Reply:
        if self._started_at is not None:
            raise RuntimeError("Interview already started")
        started_at = self._clock()
        message = self._interviewer.speak(
            Action.GREETING, {"minutes": f"{self._settings.interview_minutes:g}"}, []
        )
        self._started_at = started_at
        self._transcript.append(Turn(role="interviewer", content=message))
        self._current = CurrentQuestion(
            text=INTRO_TEXT, root_text=INTRO_TEXT, source="intro",
            root_id="intro", topic="introduction",
        )
        return self._reply(message)

    def answer(self, text: str) -> Reply:
        if self._started_at is None or self._current is None:
            raise SessionNotStarted()
        if self._done:
            raise SessionClosed()
        text = text.strip()
        if not text:
            return self._reply(_NUDGE)  # nothing to grade; no state change

        # The reply to "any questions for me?" is not an answer to grade: Alex answers and
        # closes. It is never checked for conduct either, so it can't earn a strike.
        graded = self._current.source != "candidate_q"
        evaluation = (
            self._evaluator.evaluate(question=self._current, answer=text, transcript=self._transcript)
            if graded
            else Evaluation.fallback()
        )
        now = self._clock()
        action = next_step(self._policy_state(), evaluation, now) if graded else Action.CLOSE
        if action is Action.END_REQUESTED:
            return self._end_requested(text)
        if action is Action.TERMINATE:
            return self._terminate(text)
        if action is Action.WARNING:
            return self._warn(text, evaluation)
        step = self._plan(action, evaluation)

        turns = [*self._transcript, Turn(role="candidate", content=text)]
        message = self._interviewer.speak(step.action, step.payload, turns)
        if step.from_message:  # the AI wrote this question, so record what it really asked
            step.current = replace(step.current, text=message, root_text=message)
        elif step.action is Action.SIMPLIFY:  # same thread, now holding the easier wording
            step.current = replace(step.current, text=message)

        # Commit only after every model call succeeded.
        known = self._current.source in ("bank", "final") and self._current.topic != "general"
        topic = self._current.topic if known else evaluation.topic
        if graded:
            self._answers.append(
                EvaluatedAnswer(
                    root_question=self._current.root_text, asked=self._current.text,
                    source=self._current.source, topic=topic, answer=text, evaluation=evaluation,
                    root_id=self._current.root_id, parent_id=self._current.parent_id,
                )
            )
        self._transcript += [Turn(role="candidate", content=text), Turn(role="interviewer", content=message)]
        self._current = step.current
        self._derived_chain = step.derived_chain
        self._used_topics = step.used_topics
        self._final_asked = step.final_asked
        self._candidate_asked = step.candidate_asked
        self._done = step.action is Action.CLOSE
        if self._done:
            self._end_reason = "completed"

        reply = self._reply(message, is_final=step.action is Action.FINAL_QUESTION)
        if self._done:
            self._save()
        return reply

    def end(self) -> Reply:
        """End the interview now, at the candidate's request. No model call; safe to repeat.

        Feedback and the path map then cover only the answers given so far.
        """
        if self._started_at is None:
            raise SessionNotStarted()
        if not self._done:
            self._done = True
            self._end_reason = "candidate"
            self._save()
        return self._reply("")

    def report(self) -> Report:
        if not self._done:
            raise SessionNotDone()
        if self._report is None:
            self._report = self._reporter.build(self._answers)
            self._save()
        return self._report

    def journey(self) -> Journey:
        """The path map of the interview. Never fails: falls back to plain topic names."""
        if not self._done:
            raise SessionNotDone()
        if self._journey is None:
            self._journey = self._journey_builder.build(self._answers)
            self._save()
        return self._journey

    def interviewer_said(self, text: str) -> bool:
        """True if `text` is exactly one of this session's interviewer messages."""
        return any(t.role == "interviewer" and t.content == text for t in self._transcript)

    def export(self) -> dict:
        return {
            "session_id": self.session_id,
            "candidate_name": self.candidate_name,
            "company": self.company,
            "role": self.role,
            "role_title": self._block.role_title,
            "level": self.level,
            "mode": self._block.mode,
            "started_at": self._started_at,
            "done": self._done,
            "warnings": self._warnings,
            "end_reason": self._end_reason,
            "transcript": [t.model_dump() for t in self._transcript],
            "answers": [a.model_dump() for a in self._answers],
            "report": self._report.model_dump() if self._report else None,
            "journey": self._journey.model_dump() if self._journey else None,
        }

    def snapshot(self) -> dict:
        """Everything needed to carry on this interview in another process (see `restore`).

        Topic names can contain dots (e.g. "B.Tech project"), so the block's dicts are
        stored as [name, value] pairs, which every database accepts.
        """
        block = asdict(self._block)
        block["topics"] = [[k, v] for k, v in self._block.topics.items()]
        block["angles"] = [[k, v] for k, v in self._block.angles.items()]
        return {
            "session_id": self.session_id,
            "candidate_name": self.candidate_name,
            "company": self.company,
            "role": self.role,
            "level": self.level,
            "block": block,
            "started_at": self._started_at,
            "transcript": [t.model_dump() for t in self._transcript],
            "answers": [a.model_dump() for a in self._answers],
            "current": asdict(self._current) if self._current else None,
            "used_topics": list(self._used_topics),
            "derived_chain": self._derived_chain,
            "final_asked": self._final_asked,
            "candidate_asked": self._candidate_asked,
            "done": self._done,
            "warnings": self._warnings,
            "end_reason": self._end_reason,
            "report": self._report.model_dump() if self._report else None,
            "journey": self._journey.model_dump() if self._journey else None,
        }

    @staticmethod
    def block_from_snapshot(state: dict) -> ReferenceBlock:
        data = dict(state["block"])
        data["topics"] = {k: list(v) for k, v in data.get("topics", [])}
        data["angles"] = {k: v for k, v in data.get("angles", [])}
        return ReferenceBlock(**data)

    def restore(self, state: dict) -> None:
        """Load the progress saved by `snapshot` into a freshly built session."""
        self._started_at = state["started_at"]
        self._transcript = [Turn(**t) for t in state["transcript"]]
        self._answers = [EvaluatedAnswer(**a) for a in state["answers"]]
        self._current = CurrentQuestion(**state["current"]) if state["current"] else None
        self._used_topics = list(state["used_topics"])
        self._derived_chain = state["derived_chain"]
        self._final_asked = state["final_asked"]
        self._candidate_asked = state["candidate_asked"]
        self._done = state["done"]
        self._warnings = state.get("warnings", 0)  # older live interviews have neither key
        self._end_reason = state.get("end_reason")
        self._report = Report(**state["report"]) if state.get("report") else None
        self._journey = Journey(**state["journey"]) if state.get("journey") else None

    # -- internals -------------------------------------------------------

    def _reply(self, message: str, *, is_final: bool = False, warning: int = 0) -> Reply:
        ends_at = (self._started_at or self._clock()) + self._settings.total_seconds
        return Reply(
            message=message, done=self._done, ends_at=ends_at, is_final_question=is_final,
            warning=warning, end_reason=self._end_reason if self._done else None,
        )

    def _warn(self, text: str, ev: Evaluation) -> Reply:
        """Warn and ask the same question again. The answer is kept in the transcript but
        never graded; the current question and its follow-up count stay as they are."""
        cur = self._current
        assert cur is not None
        n = self._warnings + 1
        final = n == self._settings.max_conduct_strikes - 1
        ordinal = _ORDINALS[n - 1] if n <= len(_ORDINALS) else "next"
        payload = {
            "warning_label": "final warning" if final else f"{ordinal} warning",
            "reason": WARNING_REASONS[ev.conduct],
            "consequence": WARNING_FINAL if final else WARNING_EARLY,
            "question": self._question_to_repeat(),
        }
        turns = [*self._transcript, Turn(role="candidate", content=text)]
        message = self._interviewer.speak(Action.WARNING, payload, turns)
        # Commit only after the model call succeeded.
        self._transcript += [Turn(role="candidate", content=text), Turn(role="interviewer", content=message)]
        self._warnings = n
        return self._reply(message, is_final=cur.source == "final", warning=n)  # same question

    def _question_to_repeat(self) -> str:
        cur = self._current
        assert cur is not None
        if cur.source == "intro" and not cur.simplified:
            return INTRO_TEXT
        # Bank and own questions hold Alex's actual message; a follow-up holds its probing angle.
        return cur.text or cur.root_text

    def _end_requested(self, text: str) -> Reply:
        """The candidate asked to end: close kindly, like the End button. Fixed message, no
        model call; the request itself is not graded."""
        self._transcript += [
            Turn(role="candidate", content=text), Turn(role="interviewer", content=END_REQUESTED_MESSAGE),
        ]
        self._done = True
        self._end_reason = "candidate"
        self._save()
        return self._reply(END_REQUESTED_MESSAGE)

    def _terminate(self, text: str) -> Reply:
        """The conduct limit is reached: a fixed message, no model call."""
        message = terminate_message(self._settings.max_conduct_strikes)
        self._transcript += [Turn(role="candidate", content=text), Turn(role="interviewer", content=message)]
        self._done = True
        self._end_reason = "conduct"
        self._save()
        return self._reply(message)

    def _policy_state(self) -> PolicyState:
        s = self._settings
        assert self._started_at is not None and self._current is not None
        return PolicyState(
            started_at=self._started_at,
            total_seconds=s.total_seconds,
            final_window_seconds=s.final_window_seconds,
            pass_threshold=s.pass_threshold,
            max_follow_ups=s.max_follow_ups,
            max_derived_chain=s.max_derived_chain,
            follow_ups_used=self._current.follow_ups_used,
            derived_chain=self._derived_chain,
            final_asked=self._final_asked,
            min_follow_ups=s.min_follow_ups,
            is_main=self._current.source in ("bank", "own"),
            candidate_asked=self._candidate_asked,
            strikes=self._warnings,
            max_strikes=s.max_conduct_strikes,
            source=self._current.source,
            simplified=self._current.simplified,
        )

    def _plan(self, action: Action, ev: Evaluation) -> _Step:
        cur = self._current
        assert cur is not None
        step = _Step(
            action=action, payload={}, current=cur, derived_chain=self._derived_chain,
            used_topics=list(self._used_topics), final_asked=self._final_asked,
            candidate_asked=self._candidate_asked,
        )

        if action is Action.CLOSE:
            return step

        if action is Action.CANDIDATE_QUESTIONS:
            step.candidate_asked = True
            step.current = CurrentQuestion(
                text="Do you have any questions for me?", root_text="Do you have any questions for me?",
                source="candidate_q", root_id="candidate_q", topic="general",
            )
            return step

        if action is Action.SIMPLIFY:
            # One easier version of the same question: same thread, follow-up count unchanged.
            step.payload = {"question": self._question_to_repeat()}
            step.current = replace(cur, simplified=True)
            return step

        if action is Action.MOVE_ON:
            # They couldn't answer even the easier version (or a probe): next main question,
            # never a derived thread out of an answer they couldn't give.
            self._start_bank(step, final=False, fallback_derived=None)
            step.payload = {**step.payload, "moving_on": True}
            return step

        if action is Action.FOLLOW_UP:
            angle = ev.follow_up_angle.strip() or _DEFAULT_ANGLE[ev.weakest_pillar]
            step.payload = {
                "weakest_pillar": ev.weakest_pillar, "gaps": ev.gaps, "follow_up_angle": angle,
            }
            step.current = replace(
                cur, text=angle, source="follow_up", follow_ups_used=cur.follow_ups_used + 1
            )
            return step

        if action is Action.DERIVED_QUESTION:
            assert ev.derived_question
            return self._start_derived(step, ev.derived_question)

        if action is Action.FINAL_QUESTION:
            step.final_asked = True
            if ev.derived_question and not is_weak(ev, self._settings.pass_threshold):
                self._start_derived(step, ev.derived_question)
                step.action = Action.FINAL_QUESTION
                step.payload = {"question": ev.derived_question}
                step.current = replace(step.current, source="final")
                return step
            return self._start_bank(step, final=True, fallback_derived=ev.derived_question)

        return self._start_bank(step, final=False, fallback_derived=None)  # NEXT_BANK_QUESTION

    def _start_derived(self, step: _Step, question: str) -> _Step:
        step.action = Action.DERIVED_QUESTION
        step.payload = {"derived_question": question}
        step.derived_chain = self._derived_chain + 1
        step.current = CurrentQuestion(
            text=question, root_text=question, source="derived",
            root_id=_root_id(question), topic="general", parent_id=self._current.root_id if self._current else None,
        )
        return step

    def _next_topic(self, used: list[str]) -> str | None:
        """A topic from the block that has not come up yet (cycles when all were used)."""
        names = self._block.topic_names
        if not names:
            return None
        if self._block.ordered:  # resume mode: the candidate's items, in their order
            return next((t for t in names if t not in used), None)
        fresh = [t for t in names if t not in used]
        if not fresh:
            fresh = [t for t in names if t != used[-1]] or names
        return self._rng.choice(fresh)

    def _start_bank(self, step: _Step, *, final: bool, fallback_derived: str | None) -> _Step:
        step.derived_chain = 0
        topic = self._next_topic(step.used_topics)
        if topic is not None:
            step.used_topics.append(topic)
            step.action = Action.FINAL_QUESTION if final else Action.NEXT_BANK_QUESTION
            step.payload = {"topic": topic}
            step.current = CurrentQuestion(
                text="", root_text="", source="final" if final else "bank",
                root_id=_root_id(f"{topic}|{len(self._answers)}"), topic=topic,
            )
            step.from_message = True
        elif fallback_derived:
            self._start_derived(step, fallback_derived)
            step.derived_chain = 0
            step.action = Action.FINAL_QUESTION
            step.payload = {"question": fallback_derived}
            step.current = replace(step.current, source="final")
        else:
            covered = sorted({a.topic for a in self._answers if a.topic != "introduction"})
            step.action = Action.FINAL_QUESTION if final else Action.NO_BANK_LEFT
            if not final:
                step.payload = {"covered_topics": covered}
            elif self._block.mode == "resume":
                step.payload = {"question": RESUME_FINAL_FALLBACK}
            else:
                step.payload = {"question": "Choose one behavioral question yourself, at the right level, on a competency not covered yet"}
            step.current = CurrentQuestion(
                text="", root_text="", source="final" if final else "own",
                root_id=_root_id(str(len(self._answers))), topic="general",
            )
            step.from_message = True
        return step

    def _save(self) -> None:
        if self._persist is None:
            return
        try:
            self._persist(self)
        except Exception:  # saving must never break the interview
            log.exception("Could not save session %s", self.session_id)
