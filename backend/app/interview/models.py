"""Shared data shapes for the interview."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

PILLARS = ("trustworthiness", "clarity", "correctness", "depth")
# When several pillars tie for lowest, blame these first.
_TIE_BREAK = ("correctness", "depth", "trustworthiness", "clarity")

Source = Literal["intro", "bank", "follow_up", "derived", "final", "own", "candidate_q"]
Conduct = Literal["ok", "off_topic", "disrespectful"]
EndReason = Literal["completed", "candidate", "conduct"]


class Action(str, Enum):
    GREETING = "GREETING"
    NEXT_BANK_QUESTION = "NEXT_BANK_QUESTION"
    FOLLOW_UP = "FOLLOW_UP"
    DERIVED_QUESTION = "DERIVED_QUESTION"
    FINAL_QUESTION = "FINAL_QUESTION"
    CANDIDATE_QUESTIONS = "CANDIDATE_QUESTIONS"  # "Do you have any questions for me?"
    CLOSE = "CLOSE"
    NO_BANK_LEFT = "NO_BANK_LEFT"
    WARNING = "WARNING"  # conduct warning; the same question is asked again
    TERMINATE = "TERMINATE"  # conduct limit reached; fixed message, no model call
    END_REQUESTED = "END_REQUESTED"  # the candidate asked to end; fixed message, no model call
    SIMPLIFY = "SIMPLIFY"  # they can't answer: one easier version of the same question
    MOVE_ON = "MOVE_ON"  # they still can't answer: kindly move to the next main question


@dataclass(frozen=True)
class Question:
    id: str
    company: str
    text: str
    topic: str
    difficulty: str  # easy | medium | hard


class RawEvaluation(BaseModel):
    """What the evaluator LLM returns (this is the schema shown to the model)."""

    trustworthiness: int = Field(ge=1, le=5)
    clarity: int = Field(ge=1, le=5)
    correctness: int = Field(ge=1, le=5)
    depth: int = Field(ge=1, le=5)
    gaps: list[str] = Field(default_factory=list)
    weakest_pillar: str = ""
    follow_up_angle: str = ""
    derived_question: str | None = None
    topic: str = "general"
    off_topic: bool = False
    # Moderation flag, not a pillar: never changes grades. Anything unclear reads as "ok".
    conduct: Conduct = "ok"
    # Flow flags, not pillars: never change grades. Unclear cases read as False.
    wants_to_end: bool = False  # clearly asks to end the interview now
    cannot_answer: bool = False  # doesn't know / never had that situation, no real attempt

    @field_validator("conduct", mode="before")
    @classmethod
    def _read_conduct(cls, v):
        key = str(v).strip().lower().replace("-", "_").replace(" ", "_") if v is not None else ""
        return key if key in ("off_topic", "disrespectful") else "ok"

    @field_validator(*PILLARS, mode="before")
    @classmethod
    def _clamp_grade(cls, v):
        try:
            n = round(float(v))
        except (TypeError, ValueError):
            raise ValueError("grade must be a number") from None
        return max(1, min(5, n))

    @field_validator("gaps", mode="after")
    @classmethod
    def _cap_gaps(cls, v: list[str]) -> list[str]:
        return [g.strip() for g in v if g and g.strip()][:3]

    @field_validator("derived_question", mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        if v is None:
            return None
        v = str(v).strip()
        return None if v.lower() in ("", "null", "none", "n/a") else v

    @model_validator(mode="after")
    def _fix_weakest(self) -> "RawEvaluation":
        grades = {p: getattr(self, p) for p in PILLARS}
        lowest = min(grades.values())
        # Trust the model's pick only if it really is a lowest pillar.
        if self.weakest_pillar not in grades or grades[self.weakest_pillar] != lowest:
            self.weakest_pillar = next(p for p in _TIE_BREAK if grades[p] == lowest)
        return self


class Evaluation(RawEvaluation):
    # True when the evaluator failed and grades are placeholders. Degraded
    # evaluations never trigger follow-ups and never count in the report.
    degraded: bool = False

    @property
    def average(self) -> float:
        return sum(getattr(self, p) for p in PILLARS) / len(PILLARS)

    @classmethod
    def fallback(cls) -> "Evaluation":
        return cls(trustworthiness=3, clarity=3, correctness=3, depth=3, degraded=True)

    @classmethod
    def from_raw(cls, raw: RawEvaluation) -> "Evaluation":
        return cls(**raw.model_dump())


class Turn(BaseModel):
    role: Literal["interviewer", "candidate"]
    content: str


@dataclass(frozen=True)
class CurrentQuestion:
    text: str  # what was actually asked last (a follow-up angle for follow-ups)
    root_text: str  # the main question this thread started from
    source: Source
    root_id: str
    topic: str
    follow_ups_used: int = 0
    parent_id: str | None = None  # the thread a derived question came out of (for the path map)
    simplified: bool = False  # an easier version was already asked after "I can't answer"


class EvaluatedAnswer(BaseModel):
    root_question: str
    asked: str
    source: Source
    topic: str
    answer: str
    evaluation: Evaluation
    root_id: str = ""  # the thread this answer belongs to (follow-ups share it)
    parent_id: str | None = None  # the thread it branched from; None means a new branch


class Reply(BaseModel):
    message: str
    done: bool
    ends_at: float
    is_final_question: bool = False
    warning: int = 0  # 1, 2, ... when this turn is a conduct warning, else 0
    end_reason: EndReason | None = None  # set once done


class PillarReport(BaseModel):
    lacked: bool
    reason: str
    judged: bool = True  # False when there were no answers to judge (e.g. ended early)


class JourneyNode(BaseModel):
    id: str
    label: str
    parent: str | None = None


class Journey(BaseModel):
    """The path the interview took: names only, in interview order. No judgement."""

    nodes: list[JourneyNode]


class Report(BaseModel):
    pillars: dict[str, PillarReport]
    topics_to_improve: list[str]
