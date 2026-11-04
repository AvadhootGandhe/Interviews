"""Reference questions, grouped by company, role and level.

The data file is built once from the big company/profile/level/topic JSON (see
scripts/build_reference.py). The interview fetches the exact block for the chosen
company + role + level and gives it to the AI as context. It is reference material:
random, sometimes noisy, never asked verbatim by force.

Data shape: {company: {role: {competency: [[question, level_mask], ...]}}}
A built-in behavioral bank ({competency: [[question, level_mask]]}) tops up any block
that is thin, so every company, role and level has enough behavioral material.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .role_titles import job_title

GENERAL = "General"  # pooled across companies: "no specific company"

LEVELS = ("Fresher", "SDE-1", "SDE-2", "Senior")
LEVEL_BIT = {"Fresher": 1, "SDE-1": 2, "SDE-2": 4, "Senior": 8}
LEVEL_TITLE = {
    "Fresher": "fresher (entry-level)",
    "SDE-1": "SDE-1",
    "SDE-2": "SDE-2",
    "Senior": "senior (SDE-3 and above)",
}

Data = dict[str, dict[str, dict[str, list[list]]]]


@dataclass(frozen=True)
class ReferenceBlock:
    company: str
    role: str
    level: str
    topics: dict[str, list[str]]  # topic (competency, or resume item) -> reference questions
    mode: str = "behavioral"  # "behavioral" | "resume"
    ordered: bool = False  # resume mode: follow the topics in order instead of at random
    context: str = ""  # resume mode: the candidate's resume (contact details removed)
    angles: dict[str, str] = field(default_factory=dict)  # resume mode: opening angle per item
    profile: str = ""  # the candidate's own background (unverified, no grades), or ""

    @property
    def is_general(self) -> bool:
        return self.company == GENERAL

    @property
    def role_title(self) -> str:
        """The real job title for this role at this company. `role` is only the data key."""
        return job_title(self.company, self.role)

    @property
    def level_title(self) -> str:
        return LEVEL_TITLE.get(self.level, self.level)

    @property
    def topic_names(self) -> list[str]:
        return list(self.topics)

    def as_prompt(self) -> str:
        """The block as plain text for a prompt, grouped by topic."""
        lines: list[str] = []
        for topic, questions in self.topics.items():
            lines.append(f"## {topic}")
            lines.extend(f"- {q}" for q in questions)
        return "\n".join(lines)


THIN_TOPICS = 3  # fewer competencies than this: top up from the bank
THIN_QUESTIONS = 15


class QuestionBank:
    def __init__(self, data: Data, bank: dict[str, list[list]] | None = None) -> None:
        self._bank = {c: qs for c, qs in (bank or {}).items() if qs}
        self._data: Data = {}
        for company, roles in data.items():
            # With a bank, a role with no questions of its own still works.
            kept = {role: topics for role, topics in roles.items() if topics or self._bank}
            if kept:
                self._data[company] = kept

    @classmethod
    def from_file(cls, path: str | Path, bank_path: str | Path | None = None) -> "QuestionBank":
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(
                f"Reference questions not found: {path}. "
                "Build them with: python scripts/build_reference.py"
            )
        bank = None
        if bank_path and Path(bank_path).exists():
            bank = json.loads(Path(bank_path).read_text(encoding="utf-8"))["competencies"]
        return cls(json.loads(path.read_text(encoding="utf-8"))["companies"], bank)

    def _levels_of(self, topics: dict[str, list[list]]) -> list[str]:
        sources = [topics, self._bank]
        return [lv for lv in LEVELS if any(m & LEVEL_BIT[lv] for src in sources for qs in src.values() for _, m in qs)]

    def companies(self) -> list[dict]:
        """[{"name", "roles": [{"name", "title", "levels": [...]}]}], General first, then A-Z.

        `name` is the data key the client sends back; `title` is what the candidate sees.
        """
        out = []
        for company, roles in self._data.items():
            role_items = [
                {"name": role, "title": job_title(company, role), "levels": self._levels_of(topics)}
                for role, topics in sorted(roles.items(), key=lambda kv: job_title(company, kv[0]).lower())
            ]
            role_items = [r for r in role_items if r["levels"]]
            if role_items:
                out.append({"name": company, "roles": role_items})
        out.sort(key=lambda c: (c["name"] != GENERAL, c["name"].lower()))
        return out

    def resolve(self, company: str, role: str, level: str) -> tuple[str, str, str] | None:
        """Canonical (company, role, level) for a case-insensitive match, else None."""
        for name, roles in self._data.items():
            if name.lower() != company.strip().lower():
                continue
            for r, topics in roles.items():
                if r.lower() != role.strip().lower():
                    continue
                for lv in self._levels_of(topics):
                    if lv.lower() == level.strip().lower():
                        return name, r, lv
        return None

    def bank_questions(self, competency: str, level: str) -> list[str]:
        """Built-in behavioral questions for one competency at this level."""
        bit = LEVEL_BIT.get(level, 0)
        return [q for q, m in self._bank.get(competency, []) if m & bit]

    def block(self, company: str, role: str, level: str) -> ReferenceBlock | None:
        """The exact block for this company, role and level."""
        found = self.resolve(company, role, level)
        if found is None:
            return None
        name, r, lv = found
        bit = LEVEL_BIT[lv]
        topics = {topic: [q for q, m in qs if m & bit] for topic, qs in self._data[name][r].items()}
        topics = {t: qs for t, qs in topics.items() if qs}
        if self._bank and (len(topics) < THIN_TOPICS or sum(map(len, topics.values())) < THIN_QUESTIONS):
            for comp, qs in self._bank.items():
                extra = [q for q, m in qs if m & bit and q not in topics.get(comp, [])]
                if extra:
                    topics[comp] = topics.get(comp, []) + extra
        return ReferenceBlock(name, r, lv, topics)
