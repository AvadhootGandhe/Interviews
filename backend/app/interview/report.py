"""Final report: where the candidate fell short on each pillar, and what to study.

No numbers anywhere in the output. Grades stay internal; they only decide which
pillars "lacked", and the model explains those facts in plain words.
"""
from __future__ import annotations

import json
import re
from statistics import mean

from langchain_core.runnables import RunnableBranch, RunnableLambda

from ..llm import LLM, LLMFormatError, extract_json
from .models import PILLARS, EvaluatedAnswer, PillarReport, Report

SYSTEM_PROMPT = """You write the closing feedback for a LEVEL_TITLE behavioral mock interview. You speak to the
candidate as "you". Keep it minimal, specific and honest.

You get, per pillar, whether the candidate lacked it (a fact decided already: do not
change it), plus the answers they gave with qualitative levels.

Pillars: trustworthiness (genuine, first-hand, consistent), clarity (structured,
to the point), correctness (accurate), depth (reasoning, trade-offs, edge cases).

Rules:
- For a pillar with lacked=true: reason = 1-2 plain sentences, under 40 words, that
  point to a specific answer, e.g. "When explaining your caching project, you said
  'we' throughout and couldn't say which part you built."
- For a pillar with lacked=false: reason = one short sentence, under 20 words, on
  what went well.
- topics_to_improve: 3-6 behavioral skills to work on, each 2-6 words, concrete (for
  example "Quantifying the result", "Owning your part in team work", "Handling
  disagreement calmly", "Structuring stories with STAR"), ordered by how much each would
  help. Never technical topics.
- Forbidden: digits, scores, ratings, percentages, the word "overall", hire or
  no-hire verdicts, generic advice ("practice more", "be confident"), emojis,
  headings, filler.
Return ONLY JSON: {"pillars": {"trustworthiness": {"lacked": bool, "reason": str},
"clarity": {...}, "correctness": {...}, "depth": {...}}, "topics_to_improve": [str]}"""

_FORBIDDEN = re.compile(
    r"\b(overall|hire|hired|no[- ]hire|scores?|ratings?|percent|percentage)\b", re.IGNORECASE
)
_DIGIT = re.compile(r"\d")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_EXCERPT_CHARS = 350

_NOT_ENOUGH = "There weren't enough answers to judge this."
_FALLBACK_LACKED = "This area needs more work."
_FALLBACK_OK = "This held up well."


def has_violation(text: str) -> bool:
    return bool(_DIGIT.search(text) or _FORBIDDEN.search(text))


def _level(grade: int) -> str:
    return "weak" if grade <= 2 else "okay" if grade == 3 else "strong"


def pillar_facts(answers: list[EvaluatedAnswer], threshold: float) -> dict[str, bool]:
    """Which pillars lacked: mean under the threshold, or any single answer very weak."""
    valid = [a for a in answers if not a.evaluation.degraded]
    facts: dict[str, bool] = {}
    for pillar in PILLARS:
        grades = [getattr(a.evaluation, pillar) for a in valid]
        facts[pillar] = bool(grades) and (mean(grades) < threshold or min(grades) <= 2)
    return facts


def _strip_violations(text: str) -> str:
    kept = [s for s in _SENTENCE_SPLIT.split(text.strip()) if s and not has_violation(s)]
    return " ".join(kept)


class Reporter:
    def __init__(self, llm: LLM, pass_threshold: float = 3.5, level_title: str = "SDE-1", mode: str = "behavioral") -> None:
        self._llm = llm
        self._system = SYSTEM_PROMPT.replace("LEVEL_TITLE", level_title)
        if mode == "resume":
            self._system = self._system.replace("behavioral mock interview", "resume deep-dive mock interview").replace(
                "behavioral skills to work on", "skills to work on, technical or behavioral and tied to their resume items,"
            ).replace("Never technical topics.", "Technical items must be about understanding their own work, not trivia.")
        self._threshold = pass_threshold

    def build(self, answers: list[EvaluatedAnswer]) -> Report:
        valid = [a for a in answers if not a.evaluation.degraded]
        if not valid:
            return Report(
                pillars={p: PillarReport(lacked=False, reason=_NOT_ENOUGH, judged=False) for p in PILLARS},
                topics_to_improve=[],
            )

        facts = pillar_facts(valid, self._threshold)
        prompt = self._build_prompt(valid, facts)
        messages = [{"role": "user", "content": prompt}]

        # Draft once; if a field breaks the no-numbers rule, ask for one rewrite.
        draft = RunnableLambda(lambda m: {"messages": m, "draft": self._ask(m)})
        rewrite = RunnableLambda(lambda s: self._ask([*s["messages"], *self._rewrite_turns(s["draft"])]))
        keep = RunnableLambda(lambda s: s["draft"])
        chain = draft | RunnableBranch((lambda s: bool(self._violations(s["draft"])), rewrite), keep)
        return self._finalize(chain.invoke(messages), facts)

    # -- internals -------------------------------------------------------

    def _ask(self, messages: list[dict]) -> dict:
        schema = {
            "type": "object",
            "properties": {"pillars": {"type": "object"}, "topics_to_improve": {"type": "array"}},
            "required": ["pillars", "topics_to_improve"],
        }
        raw = self._llm.complete(self._system, messages, schema)
        try:
            return raw if isinstance(raw, dict) else extract_json(raw)
        except LLMFormatError:
            return {}

    @classmethod
    def _rewrite_turns(cls, draft: dict) -> list[dict]:
        """The draft as the model's turn, then the request to rewrite the fields that broke the rules."""
        problems = cls._violations(draft)
        return [
            {"role": "assistant", "content": json.dumps(draft)},
            {
                "role": "user",
                "content": (
                    "Rewrite it. These fields broke the rules (digits, scores, ratings, "
                    f"percentages or the word 'overall'): {', '.join(problems)}. Return the "
                    "full JSON again with none of that."
                ),
            },
        ]

    @staticmethod
    def _violations(draft: dict) -> list[str]:
        bad: list[str] = []
        pillars = draft.get("pillars") if isinstance(draft.get("pillars"), dict) else {}
        for name, item in pillars.items():
            reason = item.get("reason", "") if isinstance(item, dict) else ""
            if isinstance(reason, str) and has_violation(reason):
                bad.append(f"pillars.{name}.reason")
        for i, topic in enumerate(draft.get("topics_to_improve") or []):
            if isinstance(topic, str) and has_violation(topic):
                bad.append(f"topics_to_improve[{i}]")
        return bad

    @staticmethod
    def _finalize(draft: dict, facts: dict[str, bool]) -> Report:
        pillars_in = draft.get("pillars") if isinstance(draft.get("pillars"), dict) else {}
        pillars: dict[str, PillarReport] = {}
        for pillar in PILLARS:
            item = pillars_in.get(pillar)
            reason = item.get("reason", "") if isinstance(item, dict) else ""
            reason = _strip_violations(reason) if isinstance(reason, str) else ""
            if not reason:
                reason = _FALLBACK_LACKED if facts[pillar] else _FALLBACK_OK
            pillars[pillar] = PillarReport(lacked=facts[pillar], reason=reason)  # facts win

        topics: list[str] = []
        for topic in draft.get("topics_to_improve") or []:
            if isinstance(topic, str) and topic.strip() and not has_violation(topic):
                topics.append(topic.strip())
        return Report(pillars=pillars, topics_to_improve=topics[:6])

    @staticmethod
    def _build_prompt(answers: list[EvaluatedAnswer], facts: dict[str, bool]) -> str:
        data = {
            "pillars": {p: {"lacked": facts[p]} for p in PILLARS},
            "answers": [
                {
                    "question_asked": a.asked,
                    "topic": a.topic,
                    "answer_excerpt": a.answer[:_EXCERPT_CHARS],
                    "levels": {p: _level(getattr(a.evaluation, p)) for p in PILLARS},
                    "gaps": a.evaluation.gaps,
                }
                for a in answers
            ],
        }
        note = "Only a few answers were given, so say where evidence is thin.\n\n" if len(answers) < 3 else ""
        return f"{note}{json.dumps(data, indent=2)}"
