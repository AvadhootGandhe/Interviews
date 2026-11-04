"""Candidate profile: what the candidate told us about themselves before the interview.

Optional background for Alex and the evaluator. It is unverified, holds no grades, and is
kept only for this interview. `profile_text` turns it into a few plain lines for prompts.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
Chip = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class CandidateProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: Literal["student", "professional"]
    name: Text | None = None
    # student
    degree: Text | None = None  # display label, e.g. "B.Tech / B.E."
    major: Text | None = None
    year: Literal["1", "2", "3", "final", "graduated"] | None = None
    internships: Literal["none", "one", "two_plus"] | None = None
    internship_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    interests: list[Chip] = Field(default_factory=list, max_length=5)
    goal: Literal["internship", "full_time", "both"] | None = None
    # professional
    current_role: Text | None = None
    experience: Literal["lt1", "1_3", "3_5", "5_8", "8_plus"] | None = None
    company: Text | None = None
    skills: list[Chip] = Field(default_factory=list, max_length=8)
    led: Literal["no", "projects", "people"] | None = None
    target_role: Text | None = None


_YEAR = {"1": "First-year", "2": "Second-year", "3": "Third-year", "final": "Final-year"}
_INTERNSHIPS = {"none": "No internships yet", "one": "One internship", "two_plus": "Two or more internships"}
_GOAL = {"internship": "an internship", "full_time": "a first full-time job", "both": "an internship or a first full-time job"}
_EXPERIENCE = {"lt1": "under 1 year", "1_3": "1-3 years", "3_5": "3-5 years", "5_8": "5-8 years", "8_plus": "8+ years"}
_LED = {"no": "Has not led people or projects yet", "projects": "Has led projects", "people": "Has managed people"}


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def profile_text(p: CandidateProfile | None) -> str:
    """1-4 plain lines describing the candidate, or "" when there is nothing useful."""
    if p is None:
        return ""
    lines: list[str] = []
    if p.kind == "student":
        study = p.degree or ""
        if p.major:
            study = f"{study} ({p.major})" if study else p.major
        if p.year == "graduated":
            head = f"Recent {study} graduate" if study else "Recent graduate"
        else:
            who = f"{study} student" if study else "student"
            head = f"{_YEAR[p.year]} {who}" if p.year else who
        lines.append(head[0].upper() + head[1:] + ".")
        if p.internships:
            line = _INTERNSHIPS[p.internships]
            if p.internships != "none" and p.internship_note:
                line += f" ({p.internship_note})"
            lines.append(line + ".")
        extra = []
        if p.interests:
            extra.append(f"Interested in {_join(p.interests)}")
        if p.goal:
            extra.append(f"preparing for {_GOAL[p.goal]}")
        if extra:
            line = ", ".join(extra)
            lines.append(line[0].upper() + line[1:] + ".")
    else:
        head = f"Working professional, currently {p.current_role}" if p.current_role else "Working professional"
        if p.company:
            head += f" at {p.company}"
        if p.experience:
            head += f", {_EXPERIENCE[p.experience]} of experience"
        lines.append(head + ".")
        if p.skills:
            lines.append(f"Main skills: {_join(p.skills)}.")
        tail = []
        if p.led:
            tail.append(_LED[p.led])
        if p.target_role:
            tail.append(f"aiming for {p.target_role}" if tail else f"Aiming for {p.target_role}")
        if tail:
            lines.append(", ".join(tail) + ".")
    return "\n".join(lines[:4])
