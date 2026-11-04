"""One-time: condense the huge company/profile/level/topic JSON into a small
BEHAVIORAL reference file. This app runs behavioral interviews for tech jobs only,
so technical questions are dropped.

    .venv/bin/python scripts/build_reference.py

What it keeps:
  - only behavioral source topics (BEHAVIORAL_TOPICS),
  - only questions phrased as behavioral or situational ("Tell me about a time…"),
  - each question tagged with one behavioral competency (COMPETENCIES),
  - every real company and its roles, even with no behavioral questions: the
    built-in data/behavioral_bank.json covers those at interview time,
  - a pooled "General" entry for "no specific company".

Shape: {"companies": {company: {role: {competency: [[question, level_mask], ...]}}}}
level_mask bits: Fresher=1, SDE-1=2, SDE-2=4, Senior=8.
"""
from __future__ import annotations

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

import ijson

BACKEND = Path(__file__).resolve().parent.parent

LEVEL_SOURCES = {
    "Fresher": {"Fresher"},
    "SDE-1": {"SDE-1", "SDE-1/2"},
    "SDE-2": {"SDE-1/2", "SDE-2/3"},
    "Senior": {"SDE-2/3", "Architect/Principal"},
}
LEVEL_BIT = {"Fresher": 1, "SDE-1": 2, "SDE-2": 4, "Senior": 8}
GENERAL = "General"
GENERIC_KEY = "(no company data available in source)"  # feeds the General pool only

# Source topics that are about behaviour, with the competency used when no keyword matches.
BEHAVIORAL_TOPICS = {
    "Behavioral & Leadership Principles (STAR)": "Ownership & impact",
    "Cross-team Technical Leadership & Influence": "Leadership & influence",
    "Code Review & Mentorship": "Feedback & mentoring",
    "Stakeholder Translation & Communication": "Communication & stakeholders",
    "Team & Org Scaling": "Leadership & influence",
}

# A question must read as behavioral or situational, not as a technical prompt.
BEHAVIORAL_PHRASING = re.compile(
    r"^\s*(tell me about|describe (a|an|the|your) (time|situation|moment|occasion|experience)|"
    r"give (me )?(an|a specific|one) example|walk me through (a|the) time|share (a|an) (time|example)|"
    r"have you ever|what would you do (if|when)|what did you do when|recall a time|"
    r"how (do|would|did) you (handle|deal|approach|navigate|mentor|resolve|influence|balance|"
    r"convince|persuade|coach|earn|build trust|get buy-in|respond|manage|give|deliver|push back|"
    r"keep|align|bring|lead|support|help))",
    re.IGNORECASE,
)

# Drop questions that ask for a technical solution rather than behaviour and judgment.
# (A technical setting is fine: "you disagreed with your tech lead on an architecture decision".)
TECHNICAL_ASK = re.compile(
    r"(what pattern|which pattern|how did you diagnose|root cause|vertical|horizontal|shard|thundering|"
    r"cache|latency|throughput|kubernetes|serverless|lakehouse|terraform|schema|traces|retrieval|"
    r"index|query|queries|algorithm|data structure|complexity|scal(e|ing) (a|the|your) (system|service)|"
    r"debug|load balanc|replica|partition|consisten|race condition|memory leak|benchmark|profil|"
    r"design (a|an|the) |idempoten|webhook|dedup|future-proof)",
    re.IGNORECASE,
)

# First match wins. Labels match data/behavioral_bank.json.
COMPETENCIES: list[tuple[str, tuple[str, ...]]] = [
    ("Conflict & disagreement", ("disagree", "conflict", "push back", "pushback", "tension", "friction", "dispute", "argu")),
    ("Failure & learning", ("fail", "mistake", "went wrong", "incident", "outage", "postmortem", "post-mortem", "regret", "near-miss")),
    ("Feedback & mentoring", ("feedback", "mentor", "coach", "junior", "review")),
    ("Ambiguity & change", ("ambigu", "unclear", "uncertain", "changing", "pivot", "unknown")),
    ("Prioritization & deadlines", ("priorit", "deadline", "trade-off", "tradeoff", "scope", "competing", "time pressure")),
    ("Communication & stakeholders", ("stakeholder", "communicat", "explain", "non-technical", "executive", "leadership team")),
    ("User & customer focus", ("customer", "user", "client")),
    ("Leadership & influence", ("influence", "convince", "persuade", "lead", "adopt", "champion", "standard")),
    ("Teamwork & collaboration", ("team", "collaborat", "cross-functional", "peer", "together")),
    ("Ownership & impact", ("own", "initiative", "responsib", "drove", "improv")),
]


def is_junk(name: str) -> bool:
    return name.startswith("(") or "<<<" in name or "\n" in name or not name.strip()


def is_behavioral(question: str) -> bool:
    return bool(BEHAVIORAL_PHRASING.match(question)) and not TECHNICAL_ASK.search(question)


def competency_for(question: str, source_topic: str) -> str:
    q = question.lower()
    for label, words in COMPETENCIES:
        if any(w in q for w in words):
            return label
    return BEHAVIORAL_TOPICS.get(source_topic, "Ownership & impact")


def condense(topics: dict[str, list[str]], per_topic: int, per_block: int, rng: random.Random):
    """Round-robin across competencies so no single one dominates."""
    pools = {}
    for topic, qs in topics.items():
        items = sorted(set(qs))
        rng.shuffle(items)
        pools[topic] = items[:per_topic]
    out: dict[str, list[str]] = defaultdict(list)
    total = 0
    while total < per_block and any(pools.values()):
        for topic in sorted(pools):
            if pools[topic] and total < per_block:
                out[topic].append(pools[topic].pop())
                total += 1
    return dict(out)


def merge_levels(per_level: dict[str, dict[str, list[str]]]) -> dict[str, list[list]]:
    """{level: {competency: [q]}} -> {competency: [[q, mask]]}, one entry per question."""
    masks: dict[str, dict[str, int]] = defaultdict(dict)
    for level, topics in per_level.items():
        for topic, qs in topics.items():
            for q in qs:
                masks[topic][q] = masks[topic].get(q, 0) | LEVEL_BIT[level]
    return {topic: [[q, m] for q, m in qs.items()] for topic, qs in masks.items()}


def behavioral_by_level(levels: dict) -> dict[str, dict[str, set[str]]]:
    """For one company role: {interview level: {competency: {questions}}}, behavioral only."""
    out: dict[str, dict[str, set[str]]] = {}
    for ui_level, sources in LEVEL_SOURCES.items():
        comps: dict[str, set[str]] = defaultdict(set)
        for source in sources:
            for topic, body in levels.get(source, {}).items():
                if topic.strip() not in BEHAVIORAL_TOPICS:
                    continue
                for q in body.get("questions", []):
                    text = (q.get("question") or "").strip()
                    if 12 <= len(text) <= 400 and is_behavioral(text):
                        comps[competency_for(text, topic.strip())].add(text)
        if comps:
            out[ui_level] = comps
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(BACKEND.parent / "by_company_profile_level_topic.json"))
    ap.add_argument("--out", default=str(BACKEND / "data" / "reference.json"))
    ap.add_argument("--min-company-questions", type=int, default=20, help="skip names with fewer source questions (junk filter)")
    ap.add_argument("--per-topic", type=int, default=4)
    ap.add_argument("--per-block", type=int, default=30)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    companies: dict[str, dict] = {}
    general: dict[tuple[str, str, str], set[str]] = defaultdict(set)  # (role, level, competency)

    with open(args.src, "rb") as fh:
        for name, tree in ijson.kvitems(fh, ""):
            junk = is_junk(name)
            if junk and name != GENERIC_KEY:
                continue
            size = sum(len(b.get("questions", [])) for lv in tree.values() for t in lv.values() for b in t.values())
            roles_out: dict[str, dict] = {}
            for role, levels in tree.items():
                role = role.strip()
                found = behavioral_by_level(levels)
                for level, comps in found.items():
                    for comp, qs in comps.items():
                        g = general[(role, level, comp)]
                        if len(g) < 40:
                            g.update(list(qs)[: 40 - len(g)])
                per_level = {
                    level: condense({c: list(q) for c, q in comps.items()}, args.per_topic, args.per_block, rng)
                    for level, comps in found.items()
                }
                roles_out[role] = merge_levels(per_level)  # may be empty: the bank fills it
            if not junk and size >= args.min_company_questions and name.strip().lower() != GENERAL.lower():
                companies[name.strip()] = roles_out

    pooled: dict[str, dict[str, dict[str, list[str]]]] = defaultdict(lambda: defaultdict(dict))
    for (role, level, comp), qs in general.items():
        pooled[role][level][comp] = sorted(qs)
    companies[GENERAL] = {
        role: merge_levels({lv: condense(c, args.per_topic, args.per_block, rng) for lv, c in levels.items()})
        for role, levels in pooled.items()
    }
    for role in {r for roles in companies.values() for r in roles}:
        companies[GENERAL].setdefault(role, {})

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"companies": companies}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    n_q = sum(len(q) for r in companies.values() for t in r.values() for q in t.values())
    with_q = sum(1 for r in companies.values() if any(t for t in r.values()))
    print(f"{len(companies)} companies ({with_q} with their own behavioral questions), "
          f"{n_q} behavioral questions -> {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
