"""The interview path map: which threads the conversation went through, and how they connect.

The shape comes from the interview itself, with no model involved:
- follow-ups stay in their thread, so they merge into one node;
- a derived question is a child of the thread it came out of;
- every main question (and the intro) starts a new branch off the candidate.

One model call after the interview names each node in a few words ("Internship at
Infosys"). If that call fails, nodes keep plain topic names. The map never judges.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Callable

from ..llm import LLM, extract_json
from .models import EvaluatedAnswer, Journey, JourneyNode

log = logging.getLogger(__name__)

INTRO_LABEL = "About you"
MAX_LABEL_CHARS = 32
_EXCERPT_CHARS = 280

SYSTEM_PROMPT = """You name the steps of a finished mock interview for a small path map shown to
the candidate. Each step is one thread of conversation: the question asked and what the
candidate said.

For every step, write a label of 2-4 words naming WHAT was talked about, taken from the
candidate's own answer: the place, project, situation or person. Examples: "Internship at
Infosys", "Payments service rewrite", "Disagreement with PM", "College robotics club".

Rules:
- A short noun phrase: not a sentence, no punctuation at the end.
- Never judge: no words like good, weak, strong, great, poor, lacked, improve.
- Never invent details the candidate did not mention. If the answer is vague, name the
  topic of the question instead ("Handling a deadline").
- Keep names and company names exactly as the candidate said them.
Return ONLY JSON: {"labels": {"<step id>": "<label>"}} with every step id."""

_JUDGEMENT = re.compile(r"\b(good|great|weak|strong|poor|bad|lacked|lacking|improve|excellent)\b", re.IGNORECASE)


@dataclass
class Thread:
    id: str
    parent: str | None
    topic: str
    question: str
    answers: list[str] = field(default_factory=list)

    @property
    def is_intro(self) -> bool:
        return self.topic == "introduction" or self.id == "intro"


def threads(answers: list[EvaluatedAnswer]) -> list[Thread]:
    """Group graded answers into threads, in the order they started."""
    out: dict[str, Thread] = {}
    for i, a in enumerate(answers):
        key = a.root_id or f"answer-{i}"  # answers saved before threads were tracked
        thread = out.get(key)
        if thread is None:
            parent = a.parent_id if a.parent_id in out else None
            thread = out[key] = Thread(key, parent, a.topic, a.root_question or a.asked)
        thread.answers.append(a.answer)
    return list(out.values())


def fallback_label(thread: Thread) -> str:
    if thread.is_intro:
        return INTRO_LABEL
    topic = thread.topic.strip()
    if topic and topic.lower() not in ("general", "introduction"):
        return clean_label(topic.replace("-", " ").replace("_", " ")) or "Conversation"
    return clean_label(thread.question) or "Conversation"


def clean_label(text: str) -> str:
    """One short line: first letter upper case, no trailing punctuation, clipped on a word."""
    text = " ".join(str(text).split()).strip(" .,:;!?\"'")
    if not text:
        return ""
    if len(text) > MAX_LABEL_CHARS:
        cut = text[:MAX_LABEL_CHARS].rsplit(" ", 1)[0]
        text = cut.rstrip(" ,;:-&") or text[:MAX_LABEL_CHARS]
    return text[0].upper() + text[1:]


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _EXCERPT_CHARS else text[:_EXCERPT_CHARS].rsplit(" ", 1)[0] + "…"


class JourneyBuilder:
    """`llm` may be a model or a function that makes one, so no provider loads until needed."""

    def __init__(self, llm: LLM | Callable[[], LLM] | None) -> None:
        self._llm = llm

    def _model(self) -> LLM | None:
        if self._llm is not None and not hasattr(self._llm, "complete"):
            self._llm = self._llm()  # type: ignore[operator]
        return self._llm  # type: ignore[return-value]

    def build(self, answers: list[EvaluatedAnswer]) -> Journey:
        steps = threads(answers)
        labels = self._ask(steps) if self._llm is not None and steps else {}
        nodes = []
        for t in steps:
            label = INTRO_LABEL if t.is_intro else clean_label(labels.get(t.id, ""))
            if not label or _JUDGEMENT.search(label):
                label = fallback_label(t)
            nodes.append(JourneyNode(id=t.id, label=label, parent=t.parent))
        return Journey(nodes=nodes)

    def _ask(self, steps: list[Thread]) -> dict[str, str]:
        named = [t for t in steps if not t.is_intro]
        if not named:
            return {}
        lines = []
        for t in named:
            lines.append(f"## Step {t.id}\nQuestion: {_excerpt(t.question)}")
            lines.extend(f"Candidate: {_excerpt(a)}" for a in t.answers[:3])
        schema = {
            "type": "object",
            "properties": {"labels": {"type": "object", "additionalProperties": {"type": "string"}}},
            "required": ["labels"],
        }
        try:
            model = self._model()
            if model is None:
                return {}
            raw = model.complete(SYSTEM_PROMPT, [{"role": "user", "content": "\n\n".join(lines)}], schema)  # type: ignore[union-attr]
            data = raw if isinstance(raw, dict) else extract_json(raw)
            labels = data.get("labels") if isinstance(data, dict) else None
            return {str(k): str(v) for k, v in labels.items()} if isinstance(labels, dict) else {}
        except Exception as exc:  # the map is optional: any failure means plain topic names
            log.warning("Path map labels failed: %s", exc)
            return {}
