"""Turn resume text into structured items.

Python first splits the text into sections, entries and skills (`sections.structure`);
then one model call (through the LLM seam) fills in the item fields from that outline."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from ..chains import retrying
from ..llm import LLM, LLMFormatError, extract_json
from .sections import structure

Kind = Literal["experience", "project", "leadership", "education", "achievement"]
MAX_ITEMS = 20
MAX_BULLETS = 8


class RawItem(BaseModel):
    kind: Kind
    title: str
    organization: str = ""
    period: str = ""
    summary: str = ""
    bullets: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)

    @field_validator("bullets", "technologies", mode="after")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        return [s.strip() for s in v if s and s.strip()]


class RawResume(BaseModel):
    """What the model returns (the schema shown to it)."""

    headline: str = ""
    skills: list[str] = Field(default_factory=list)
    items: list[RawItem] = Field(default_factory=list)


class ResumeItem(RawItem):
    id: str


class Resume(BaseModel):
    headline: str
    skills: list[str]
    items: list[ResumeItem]

    def item(self, item_id: str) -> ResumeItem | None:
        return next((i for i in self.items if i.id == item_id), None)


SYSTEM_PROMPT = """You read a candidate's resume and return its content as JSON. Use only what is
written; never invent details. Contact details were already removed.

A parser has already split the resume into blocks headed [SECTION: name | kind hint: kind],
with entries separated by blank lines and bullets starting with "- ". Use the kind hint for
the entries in that section unless an entry clearly is something else. Summary, skills and
header sections are not items; take the headline from them and the skills from the skills
sections. If an entry was split or merged wrongly, fix it.

- headline: one short line, e.g. "Backend engineer, 3 years, payments".
- skills: the skills, languages, frameworks and tools listed.
- items: every entry, in the order it appears, each with:
  kind: experience (jobs, internships), project (personal, academic, open source),
        leadership (leading teams, clubs, events, mentoring), education, or achievement
        (awards, competitions, publications, certifications);
  title (role, project name or degree), organization, period (as written),
  summary (one sentence), bullets (the key points, as written, at most 8),
  technologies (tools, languages and frameworks named in that entry).
Return ONLY JSON matching the schema."""


class ResumeParseError(Exception):
    """The model's output could not be turned into a resume."""


class ResumeParser:
    def __init__(self, llm: LLM) -> None:
        self._llm = llm
        self._schema = RawResume.model_json_schema()

    def parse(self, text: str) -> Resume:
        """Provider failures raise LLMError; unusable output raises ResumeParseError."""
        outline = structure(text)
        body = outline.to_prompt() or text
        messages = [{"role": "user", "content": f"RESUME (sectioned by a parser)\n\n{body[:20000]}"}]

        def read(msgs: list[dict]) -> Resume:
            raw = self._llm.complete(SYSTEM_PROMPT, msgs, self._schema)
            data = raw if isinstance(raw, dict) else extract_json(raw)
            return self._finish(RawResume.model_validate(data), outline.skills)

        # Two tries on bad output. ResumeParseError ("No experience...") is not retried.
        bad_output = (LLMFormatError, ValidationError, ValueError)
        try:
            return retrying(read, attempts=2, on=bad_output).invoke(messages)
        except bad_output:
            raise ResumeParseError("The resume's structure could not be read.") from None

    @staticmethod
    def _finish(raw: RawResume, found_skills: list[str]) -> Resume:
        items = []
        for it in raw.items:
            if not it.title.strip():
                continue
            items.append(
                ResumeItem(
                    **{**it.model_dump(), "bullets": it.bullets[:MAX_BULLETS]},
                    id=uuid.uuid4().hex[:10],
                )
            )
            if len(items) == MAX_ITEMS:
                break
        if not items:
            raise ResumeParseError("No experience, projects or other entries were found.")
        # Skills read by Python are always kept; the model's extra ones are added after.
        skills: list[str] = []
        for skill in [*found_skills, *raw.skills]:
            skill = skill.strip()
            if skill and skill.lower() not in {k.lower() for k in skills}:
                skills.append(skill)
        return Resume(headline=raw.headline.strip(), skills=skills[:40], items=items)


# ---- a resume sent back by the browser ------------------------------------------

MAX_TEXT = 1500  # characters in any one field
MAX_LIST = 60  # skills or technologies
MAX_CLIENT_JSON = 64_000  # characters for the whole resume


def from_client(resume: Resume) -> Resume:
    """Check a parsed resume the browser sends with Start (Resume mode).

    The server keeps no copy of an upload, so the browser hands the parsed resume back.
    It is the candidate's own data, but it is checked like any input: size limits, and
    contact details are removed again so no model ever sees them. Raises ValueError.
    """
    from .extract import redact

    if len(resume.model_dump_json()) > MAX_CLIENT_JSON:
        raise ValueError("This resume is too long. Please upload it again.")
    if len(resume.items) > MAX_ITEMS or len(resume.skills) > MAX_LIST:
        raise ValueError("This resume has too many items. Please upload it again.")

    def clean(text: str) -> str:
        return redact(text)[:MAX_TEXT]

    items = []
    for item in resume.items:
        if len(item.bullets) > MAX_BULLETS or len(item.technologies) > MAX_LIST:
            raise ValueError("This resume has too many items. Please upload it again.")
        items.append(item.model_copy(update={
            "title": clean(item.title), "organization": clean(item.organization),
            "period": clean(item.period), "summary": clean(item.summary),
            "bullets": [clean(b) for b in item.bullets],
            "technologies": [clean(t) for t in item.technologies],
            "id": item.id[:64],
        }))
    return Resume(headline=clean(resume.headline), skills=[clean(s) for s in resume.skills], items=items)
