"""Resume mode: turn the selected resume items into the interview's question block.

Each selected item becomes one main question (in the candidate's order). Its reference
questions come from technical topics matched to the item's technologies, from project
deep-dive examples, and from the behavioral bank for leadership items. The mix decides
the opening angle of each item.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from ..question_bank import LEVEL_BIT, QuestionBank, ReferenceBlock
from .parse import Resume, ResumeItem

Mix = Literal["technical", "balanced", "behavioral"]
Angle = Literal["technical", "behavioral"]

# Common spellings on resumes -> how topics are named.
SYNONYMS = {
    "postgres": "postgresql", "k8s": "kubernetes", "js": "javascript", "ts": "typescript",
    "nodejs": "node.js", "node": "node.js", "reactjs": "react", "react.js": "react",
    "vuejs": "vue.js", "vue": "vue.js", "nextjs": "next.js", "golang": "go", "mongo": "mongodb",
    "sklearn": "scikit-learn", "mssql": "sql server", "springboot": "spring boot", "spring": "spring boot",
    "c#": ".net", "dotnet": ".net", "elastic": "elasticsearch", "tailwind": "tailwind css",
    "amazon web services": "aws", "google cloud": "gcp", "gh actions": "github actions",
}
REFS_PER_ITEM = 6


def _tokens(text: str) -> list[str]:
    text = text.lower()
    for phrase, canon in SYNONYMS.items():
        if " " in phrase:
            text = text.replace(phrase, canon)
    toks = re.findall(r"[a-z0-9+#.]+(?:-[a-z0-9]+)*", text)
    out: list[str] = []
    for t in toks:
        t = t.strip(".")
        out.extend(SYNONYMS.get(t, t).split())
    return out


def _contains(seq: list[str], sub: list[str]) -> bool:
    n = len(sub)
    return n > 0 and any(seq[i : i + n] == sub for i in range(len(seq) - n + 1))


class TechnicalReference:
    """Technical topics with aliases, for matching resume skills (built by build_technical_reference.py)."""

    def __init__(self, data: dict | None = None) -> None:
        data = data or {"topics": {}, "projects": []}
        self._topics = {
            t: ([_tokens(a) for a in v["aliases"]], v["questions"]) for t, v in data.get("topics", {}).items()
        }
        self._projects = data.get("projects", [])

    @classmethod
    def from_file(cls, path: str | Path) -> "TechnicalReference":
        p = Path(path)
        return cls(json.loads(p.read_text(encoding="utf-8")) if p.exists() else None)

    def match(self, terms: list[str]) -> list[str]:
        """Topics whose alias appears in any of the terms, in first-seen order."""
        found: list[str] = []
        for term in terms:
            toks = _tokens(term)
            for topic, (aliases, _) in self._topics.items():
                if topic not in found and any(_contains(toks, a) for a in aliases):
                    found.append(topic)
        return found

    def questions(self, topics: list[str], level: str, limit: int) -> list[str]:
        """Round-robin across the matched topics, only questions for this level."""
        bit = LEVEL_BIT[level]
        pools = [[q for q, m in self._topics[t][1] if m & bit] for t in topics if t in self._topics]
        out: list[str] = []
        while len(out) < limit and any(pools):
            for pool in pools:
                if pool and len(out) < limit:
                    out.append(pool.pop(0))
        return out

    def project_examples(self, level: str, limit: int) -> list[str]:
        bit = LEVEL_BIT[level]
        return [q for q, m in self._projects if m & bit][:limit]


def opening_angle(item: ResumeItem, index: int, mix: Mix) -> Angle:
    if item.kind == "leadership" or mix == "behavioral":
        return "behavioral"
    if mix == "technical":
        return "technical"
    return "technical" if index % 2 == 0 else "behavioral"  # balanced: alternate item by item


def item_label(item: ResumeItem) -> str:
    where = f" at {item.organization}" if item.organization else ""
    when = f" ({item.period})" if item.period else ""
    return f"{item.title}{where}{when}"


def item_terms(resume: Resume, item: ResumeItem) -> list[str]:
    text = " ".join([item.title, item.summary, *item.bullets]).lower()
    mentioned = [s for s in resume.skills if s.lower() in text]
    return [*item.technologies, *mentioned]


def resume_context(resume: Resume, items: list[ResumeItem]) -> str:
    lines = [f"Headline: {resume.headline}" if resume.headline else "", f"Skills: {', '.join(resume.skills)}" if resume.skills else ""]
    for it in items:
        lines.append(f"\n[{it.kind}] {item_label(it)}")
        if it.summary:
            lines.append(it.summary)
        lines.extend(f"- {b}" for b in it.bullets)
        if it.technologies:
            lines.append(f"Technologies: {', '.join(it.technologies)}")
    return "\n".join(line for line in lines if line).strip()


def build_resume_block(
    resume: Resume,
    item_ids: list[str],
    *,
    company: str,
    role: str,
    level: str,
    mix: Mix,
    tech: TechnicalReference,
    bank: QuestionBank,
) -> ReferenceBlock | None:
    items = [it for it in (resume.item(i) for i in item_ids) if it is not None]
    if not items:
        return None
    topics: dict[str, list[str]] = {}
    angles: dict[str, str] = {}
    for index, it in enumerate(items):
        label = item_label(it)
        while label in topics:  # keep labels unique
            label += " "
        angle = opening_angle(it, index, mix)
        refs = tech.questions(tech.match(item_terms(resume, it)), level, REFS_PER_ITEM)
        if it.kind == "project":
            refs += tech.project_examples(level, 2)
        if angle == "behavioral":
            competency = "Leadership & influence" if it.kind == "leadership" else "Ownership & impact"
            refs += bank.bank_questions(competency, level)[:2]
        topics[label] = refs
        angles[label] = angle
    return ReferenceBlock(
        company, role, level, topics,
        mode="resume", ordered=True, context=resume_context(resume, items), angles=angles,
    )
