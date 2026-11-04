"""The candidate's saved profile: the frontend `Profile` shape, CGPA included.

Stored per account so the profile form is filled in next time. Field names are the
frontend's camelCase and every field is optional. Limits mirror `LIMITS` in
`frontend/src/profile/profile.ts`. This model is never sent to a model: interviews get
`CandidateProfile` (profile.py), which has no CGPA and rejects one.
"""
from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
Chip = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
_NUMBER = re.compile(r"^\d+(\.\d+)?$")


class StoredProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Text | None = None
    kind: Literal["student", "professional"] | None = None
    # student
    degree: Literal["btech", "bsc", "bca", "mtech", "mca", "msc", "other"] | None = None
    degreeOther: Text | None = None
    major: Text | None = None
    year: Literal["1", "2", "3", "final", "graduated"] | None = None
    cgpa: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)] | None = None  # as typed
    cgpaScale: Literal[10, 4] | None = None
    internships: Literal["none", "one", "two_plus"] | None = None
    internshipNote: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    interests: list[Chip] | None = Field(default=None, max_length=5)
    goal: Literal["internship", "full_time", "both"] | None = None
    # professional
    currentRole: Text | None = None
    experience: Literal["lt1", "1_3", "3_5", "5_8", "8_plus"] | None = None
    company: Text | None = None
    skills: list[Chip] | None = Field(default=None, max_length=8)
    led: Literal["no", "projects", "people"] | None = None
    targetRole: Text | None = None

    @model_validator(mode="after")
    def _check_cgpa(self) -> "StoredProfile":
        if self.cgpa:
            scale = self.cgpaScale or 10
            if not _NUMBER.match(self.cgpa) or float(self.cgpa) > scale:
                raise ValueError(f"Enter a CGPA from 0 to {scale}.")
        return self

    def stored(self) -> dict:
        """The profile as saved and returned: only the fields that are set."""
        return self.model_dump(exclude_none=True)
