"""Edge cases for ending on request and moving on after "I don't know"."""
import pytest

from app.interview.evaluator import SYSTEM_PROMPT
from app.interview.models import Action, RawEvaluation
from app.interview.policy import next_step
from app.llm import FakeLLM, LLMError

from conftest import grades
from test_conduct import ev, state
from test_session import make


def test_prompt_defines_both_flags_with_their_exceptions():
    for text in ("wants_to_end", "cannot_answer", "ended the project", "I'm not sure, but"):
        assert text in SYSTEM_PROMPT, text


@pytest.mark.parametrize("value", [None, "yes", 1, "true"])
def test_flags_parse_loosely(value):
    raw = RawEvaluation.model_validate(grades(4, wants_to_end=value or False, cannot_answer=bool(value)))
    assert isinstance(raw.wants_to_end, bool)


def test_both_flags_end_request_wins():
    assert next_step(state(source="bank"), ev(2, wants_to_end=True, cannot_answer=True), 60) is Action.END_REQUESTED


def test_cannot_answer_on_candidate_questions_reply_is_never_graded(settings, block, clock):
    """The reply to "any questions?" isn't evaluated, so nothing here can simplify or end it."""
    s = make(settings, block, clock, FakeLLM(["hi", "bye"]), FakeLLM([]))
    s.start()
    s._candidate_asked = True
    s._current = s._current.__class__(text="q?", root_text="q?", source="candidate_q", root_id="candidate_q", topic="general")
    reply = s.answer("I don't know, let's end.")
    assert reply.done and reply.end_reason == "completed"


def test_model_error_on_simplify_changes_nothing(settings, block, clock):
    class Boom(FakeLLM):
        def complete(self, *a, **k):
            if len(self.calls) >= 2:
                raise LLMError("down")
            return super().complete(*a, **k)

    s = make(settings, block, clock, Boom(["hi", "q1"]), FakeLLM([grades(4), grades(1, cannot_answer=True)]))
    s.start()
    s.answer("intro")
    before = (s._current, len(s._answers), len(s._transcript))
    with pytest.raises(LLMError):
        s.answer("no idea")
    assert (s._current, len(s._answers), len(s._transcript)) == before


def test_simplified_intro_repeats_the_easier_wording_on_a_warning(settings, block, clock):
    evaluator = FakeLLM([grades(1, cannot_answer=True), grades(3, conduct="off_topic")])
    interviewer = FakeLLM(["hi", "Just tell me what you enjoy working on.", "warned"])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    s.answer("I don't know what to say.")
    s.answer("what's the cricket score")
    assert "Just tell me what you enjoy working on." in interviewer.calls[-1]["messages"][-1]["content"]
