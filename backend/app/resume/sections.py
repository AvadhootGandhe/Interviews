"""Structure resume text with plain Python before any model sees it.

Finds the usual sections (Experience, Projects, Education, Skills, ...), tidies bullets,
rejoins wrapped lines, splits sections into entries and reads the skills list. The model
then gets a labelled outline instead of one long block of text. Nothing here calls a model.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Normalised heading -> what the entries under it usually are.
_HEADINGS: dict[str, str] = {}
for _kind, _names in {
    "experience": [
        "experience", "work experience", "professional experience", "relevant experience",
        "employment", "employment history", "work history", "career history",
        "internships", "internship", "internship experience", "industry experience",
    ],
    "project": [
        "projects", "project", "personal projects", "academic projects", "key projects",
        "side projects", "selected projects", "technical projects", "open source",
        "open source contributions", "project experience",
    ],
    "leadership": [
        "leadership", "leadership experience", "positions of responsibility", "position of responsibility",
        "extracurricular activities", "extra curricular activities", "extracurriculars",
        "volunteering", "volunteer experience", "activities", "leadership and activities",
    ],
    "education": ["education", "academics", "academic background", "qualifications", "academic qualifications"],
    "achievement": [
        "achievements", "awards", "honors", "honours", "awards and achievements",
        "honors and awards", "certifications", "certificates", "publications",
        "accomplishments", "awards and honors", "competitions",
    ],
    "skills": [
        "skills", "technical skills", "core skills", "key skills", "technologies",
        "tech stack", "tools", "skills and tools", "technical proficiency", "core competencies",
    ],
    "summary": [
        "summary", "profile", "objective", "about", "about me", "professional summary",
        "career objective", "profile summary",
    ],
}.items():
    for _name in _names:
        _HEADINGS[_name] = _kind

_BULLET = re.compile(r"^\s*(?:[•▪●◦‣·∙■□➢➤►▶✓✔\-*–—]|||o(?=\s))\s*")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE_RANGE = re.compile(
    rf"(?:{_MONTH}\s*)?(?:19|20)\d{{2}}\s*(?:-|–|—|to)\s*(?:(?:{_MONTH}\s*)?(?:19|20)\d{{2}}|present|current|now|ongoing|till date)",
    re.IGNORECASE,
)
_SKILL_LABEL = re.compile(r"^[A-Za-z][A-Za-z &/+-]{1,30}:\s*")


@dataclass
class Section:
    heading: str  # as written, "" for the text before the first heading
    kind: str  # experience | project | leadership | education | achievement | skills | summary | header
    entries: list[list[str]] = field(default_factory=list)  # each entry: a first line, then "- bullet" lines


@dataclass
class Outline:
    sections: list[Section]
    skills: list[str]

    def to_prompt(self) -> str:
        """The outline as text for the model, one labelled block per section."""
        blocks = []
        for s in self.sections:
            label = s.heading or "TOP OF RESUME"
            body = "\n\n".join("\n".join(e) for e in s.entries if e)
            if body:
                blocks.append(f"[SECTION: {label} | kind hint: {s.kind}]\n{body}")
        return "\n\n".join(blocks)


def _norm(line: str) -> str:
    s = line.strip().rstrip(":").replace("&", " and ").lower()
    s = re.sub(r"[^a-z ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _heading(line: str) -> tuple[str, str, str] | None:
    """(heading, kind, rest of the line) when the line starts a section."""
    stripped = line.strip()
    if not stripped or _BULLET.match(stripped):
        return None
    kind = _HEADINGS.get(_norm(stripped)) if len(stripped) <= 60 else None
    if kind:
        return stripped.rstrip(":").strip(), kind, ""
    # "SKILLS: Python, Go" - a heading and its content on one line.
    head, sep, rest = stripped.partition(":")
    if sep and (kind := _HEADINGS.get(_norm(head))):
        return head.strip(), kind, rest.strip()
    return None  # unknown headings stay as text; the model still sees them


_JOINERS = {"and", "with", "of", "the", "for", "to", "in", "using", "&", "a", "an"}


def _continues(line: str) -> bool:
    """The line was cut mid-sentence ("... built with")."""
    return line.endswith((",", "-", "–", "/")) or line.split()[-1].lower() in _JOINERS


def _skills(lines: list[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for line in lines:
        line = _SKILL_LABEL.sub("", _BULLET.sub("", line))  # "Languages: Python, Go" -> "Python, Go"
        for part in re.split(r"[,|•;·]|\s{2,}", line):
            skill = part.strip(" .-\t")
            if 1 <= len(skill) <= 40 and skill.lower() not in seen:
                seen.add(skill.lower())
                found.append(skill)
    return found


# "Technologies / Tools Used : Python" - many templates end each entry with this line.
_TECH_LINE = re.compile(r"^(?:technologies|tech stack|tools|skills)\b[\w /&]*:", re.IGNORECASE)


def _entries(lines: list[str]) -> list[list[str]]:
    """Group a section's lines into entries: a heading line and its bullets."""
    entries: list[list[str]] = []
    current: list[str] = []
    closed = False  # the last line ended an entry (a technologies line)
    for raw in lines:
        line = raw.strip()
        if not any(c.isalnum() for c in line):  # empty, or icon leftovers like "|" or "-"
            continue
        # Icons before a title often extract as "|": a new entry starts there.
        if line.startswith("|"):
            line = line.lstrip("| ").strip()
            closed = closed or bool(current)
        if closed:
            entries.append(current)
            current, closed = [], False
        if _TECH_LINE.match(line):
            current.append(line)
            closed = True
            continue
        bullet = _BULLET.match(line)
        if bullet:
            current.append("- " + line[bullet.end():].strip())
            continue
        prev = current[-1] if current else ""
        # A wrapped line: it continues the previous one.
        if prev and (line[:1].islower() or _continues(prev)):
            current[-1] = f"{prev} {line}"
            continue
        # A plain line after bullets, or one with a date range, starts a new entry.
        if current and (prev.startswith("- ") or _DATE_RANGE.search(line) and any(_DATE_RANGE.search(c) for c in current)):
            entries.append(current)
            current = []
        current.append(line)
    if current:
        entries.append(current)
    return entries


def structure(text: str) -> Outline:
    sections: list[tuple[str, str, list[str]]] = [("", "header", [])]
    for line in text.splitlines():
        found = _heading(line)
        if found and found[1] == "skills" == sections[-1][1]:  # "Tools: ..." inside the skills list
            sections[-1][2].append(line)
        elif found:
            heading, kind, rest = found
            sections.append((heading, kind, [rest] if rest else []))
        else:
            sections[-1][2].append(line)

    skills: list[str] = []
    out: list[Section] = []
    for heading, kind, lines in sections:
        if kind == "skills":
            for s in _skills(lines):
                if s.lower() not in {k.lower() for k in skills}:
                    skills.append(s)
            out.append(Section(heading, kind, [[", ".join(_skills(lines))]] if lines else []))
            continue
        entries = _entries(lines)
        if entries:
            out.append(Section(heading, kind, entries))
    return Outline(sections=out, skills=skills)
