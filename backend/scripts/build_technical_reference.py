"""One-time: build the TECHNICAL reference used only by Resume mode.

    .venv/bin/python scripts/build_technical_reference.py

Resume mode deep-dives into what is on a candidate's resume, including the technical
side. This file maps each technical topic in the source question file to aliases (so
resume skills like "Postgres" or "k8s" find "PostgreSQL" and "Kubernetes") and keeps a
small, level-tagged sample of questions per topic. "Projects (Resume Deep-Dive)"
questions are kept separately as style references for project deep dives.

Behavioral mode never uses this file.

Shape: {"topics": {topic: {"aliases": [..], "questions": [[q, mask]]}},
        "projects": [[q, mask]]}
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
PROJECTS_TOPIC = "Projects (Resume Deep-Dive)"
# Not technical topics to match against resume skills.
SKIP_TOPICS = {
    PROJECTS_TOPIC,
    "Behavioral & Leadership Principles (STAR)",
    "Cross-team Technical Leadership & Influence",
    "Code Review & Mentorship",
    "Stakeholder Translation & Communication",
    "Team & Org Scaling",
    "Aptitude & Logical Reasoning",
    "Machine Coding Round",
}
# Single words too generic to identify a topic on their own.
GENERIC = {
    "design", "fundamentals", "basics", "patterns", "sessions", "strategy", "architecture", "systems",
    "system", "management", "engineering", "security", "testing", "data", "api", "cloud", "views",
    "triggers", "cursors", "operations", "governance", "platform", "pipelines", "models", "model",
    "evaluation", "monitoring", "optimization", "automation", "integration", "processing", "analysis",
}


def aliases_for(topic: str) -> list[str]:
    """'Vector Databases (Pinecone/pgvector)' -> ['vector databases (pinecone/pgvector)', 'vector databases', 'pinecone', 'pgvector']."""
    name = topic.strip().lower()
    out = {name}
    main = re.sub(r"\(.*?\)", "", name).strip()
    inner = " ".join(re.findall(r"\((.*?)\)", name))
    out.add(main)
    for part in re.split(r"/|&|,|\band\b|\+", main) + re.split(r"/|&|,|\band\b|\+", inner):
        part = part.strip(" -")
        if part:
            out.add(part)
    for a in list(out):  # "machine learning fundamentals" -> "machine learning"
        trimmed = re.sub(r"\s+(fundamentals|basics)$", "", a)
        if trimmed != a:
            out.add(trimmed)
    return sorted(a for a in out if len(a) >= 2 and a not in GENERIC)


class Reservoir:
    def __init__(self, size: int, rng: random.Random) -> None:
        self.size, self.rng, self.seen, self.items = size, rng, 0, []

    def add(self, item: str) -> None:
        self.seen += 1
        if len(self.items) < self.size:
            self.items.append(item)
        else:
            j = self.rng.randrange(self.seen)
            if j < self.size:
                self.items[j] = item


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(BACKEND.parent / "by_company_profile_level_topic.json"))
    ap.add_argument("--out", default=str(BACKEND / "data" / "technical_reference.json"))
    ap.add_argument("--per-level", type=int, default=15)
    ap.add_argument("--projects-per-level", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    pools: dict[tuple[str, str], Reservoir] = {}  # (topic, level) -> sample
    seen: dict[tuple[str, str], set[str]] = defaultdict(set)
    with open(args.src, "rb") as fh:
        for _name, tree in ijson.kvitems(fh, ""):
            for _role, levels in tree.items():
                for ui_level, sources in LEVEL_SOURCES.items():
                    for source in sources:
                        for topic, body in levels.get(source, {}).items():
                            topic = topic.strip()
                            if topic in SKIP_TOPICS and topic != PROJECTS_TOPIC:
                                continue
                            key = (topic, ui_level)
                            size = args.projects_per_level if topic == PROJECTS_TOPIC else args.per_level
                            pool = pools.setdefault(key, Reservoir(size, rng))
                            for q in body.get("questions", []):
                                text = (q.get("question") or "").strip()
                                if 12 <= len(text) <= 400 and text not in seen[key]:
                                    seen[key].add(text)
                                    pool.add(text)

    def merge(levels: dict[str, list[str]]) -> list[list]:
        masks: dict[str, int] = {}
        for level, qs in levels.items():
            for q in qs:
                masks[q] = masks.get(q, 0) | LEVEL_BIT[level]
        return [[q, m] for q, m in masks.items()]

    by_topic: dict[str, dict[str, list[str]]] = defaultdict(dict)
    for (topic, level), pool in pools.items():
        by_topic[topic][level] = pool.items
    projects = merge(by_topic.pop(PROJECTS_TOPIC, {}))
    topics = {t: {"aliases": aliases_for(t), "questions": merge(lv)} for t, lv in sorted(by_topic.items())}

    out = Path(args.out)
    out.write_text(json.dumps({"topics": topics, "projects": projects}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n = sum(len(t["questions"]) for t in topics.values())
    print(f"{len(topics)} technical topics, {n} questions, {len(projects)} project deep-dive questions "
          f"-> {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
