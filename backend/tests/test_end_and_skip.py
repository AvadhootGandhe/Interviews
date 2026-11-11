"""Ending on request, and moving on after "I don't know" (one easier version, then move on)."""
from app.interview.interviewer import END_REQUESTED_MESSAGE, MOVE_ON_LEAD, render_instruction
from app.interview.models import Action, CurrentQuestion, Evaluation, RawEvaluation
from app.interview.policy import next_step
from app.llm import FakeLLM

from conftest import grades
from test_conduct import MIN, ev, state
from test_session import last_instruction, make, topics_asked

IDK = dict(cannot_answer=True)


# -- models ------------------------------------------------------------------

def test_flags_default_false_and_fallback_never_sets_them():
    e = Evaluation.from_raw(RawEvaluation.model_validate(grades(4)))
    assert (e.wants_to_end, e.cannot_answer) == (False, False)
    f = Evaluation.fallback()
    assert (f.wants_to_end, f.cannot_answer) == (False, False)


# -- policy ------------------------------------------------------------------

def test_end_request_beats_conduct_but_not_close():
    assert next_step(state(), ev(wants_to_end=True, conduct="disrespectful"), 60) is Action.END_REQUESTED
    assert next_step(state(), ev(wants_to_end=True), 31 * MIN) is Action.CLOSE
    assert next_step(state(candidate_asked=True), ev(wants_to_end=True), 60) is Action.CLOSE


def test_conduct_beats_cannot_answer():
    assert next_step(state(source="bank"), ev(conduct="off_topic", **IDK), 60) is Action.WARNING


def test_cannot_answer_simplifies_main_like_questions_once():
    for source in ("intro", "bank", "own", "derived"):
        assert next_step(state(source=source), ev(2, **IDK), 60) is Action.SIMPLIFY, source
        assert next_step(state(source=source, simplified=True), ev(2, **IDK), 60) is Action.MOVE_ON


def test_cannot_answer_on_a_probe_moves_on_at_once():
    s = state(source="follow_up", follow_ups_used=1, is_main=False)
    assert next_step(s, ev(2, **IDK), 60) is Action.MOVE_ON


def test_cannot_answer_beats_min_and_weak_follow_ups():
    s = state(source="bank", is_main=True, min_follow_ups=1)
    assert next_step(s, ev(1, **IDK), 60) is Action.SIMPLIFY


def test_final_window_and_final_question_still_win():
    assert next_step(state(source="bank"), ev(2, **IDK), 23 * MIN) is Action.FINAL_QUESTION
    assert next_step(state(source="final", final_asked=True), ev(2, **IDK), 60) is Action.CANDIDATE_QUESTIONS


def test_degraded_evaluation_never_ends_or_skips():
    deg = Evaluation.fallback().model_copy(update={"wants_to_end": True, "cannot_answer": True})
    assert next_step(state(source="bank", is_main=True, min_follow_ups=1), deg, 60) is Action.FOLLOW_UP


# -- prompts -----------------------------------------------------------------

def test_move_on_lead_goes_in_front_of_the_next_question_only_when_asked():
    plain = render_instruction(Action.NEXT_BANK_QUESTION, {"topic": "teamwork"})
    lead = render_instruction(Action.NEXT_BANK_QUESTION, {"topic": "teamwork", "moving_on": True})
    assert MOVE_ON_LEAD not in plain and lead.startswith(MOVE_ON_LEAD)


def test_simplify_differs_by_mode_and_names_the_question():
    b = render_instruction(Action.SIMPLIFY, {"question": "Tell me about a conflict."}, "behavioral")
    r = render_instruction(Action.SIMPLIFY, {"question": "Tell me about a conflict."}, "resume")
    assert "Tell me about a conflict." in b and "college" in b
    assert b != r and "resume item" in r


# -- session -----------------------------------------------------------------

def test_two_i_dont_knows_mean_two_asks_then_the_next_main_question(settings, block, clock):
    evaluator = FakeLLM([grades(4), grades(1, **IDK), grades(1, **IDK)])
    interviewer = FakeLLM(["hi", "Tell me about a conflict.", "Any similar moment?", "Next one."])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    s.answer("I'm a backend engineer.")  # intro -> first main question
    first_topic = topics_asked(interviewer)[-1]
    root = s._current.root_id

    s.answer("I don't know, that never happened to me.")
    assert "simpler, easier version" in last_instruction(interviewer)
    assert s._current.simplified and s._current.root_id == root
    assert s._current.text == "Any similar moment?"
    assert s._current.follow_ups_used == 0

    s.answer("Still nothing, sorry.")
    assert last_instruction(interviewer).count(MOVE_ON_LEAD) == 1
    assert s._current.root_id != root and not s._current.simplified
    assert topics_asked(interviewer)[-1] != first_topic
    # Both "I don't know" answers are still graded (honest admissions are evidence).
    assert len(s._answers) == 3


def test_move_on_ignores_the_derived_question(settings, block, clock):
    idk = grades(1, derived_question="Tell me more about that.", **IDK)
    evaluator = FakeLLM([grades(4), idk, idk])
    interviewer = FakeLLM(["hi", "q1", "easier", "q2"])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    s.answer("intro")
    s.answer("no idea")
    s.answer("no idea")
    assert s._current.source == "bank" and s._derived_chain == 0


def test_end_request_closes_with_a_fixed_line_and_no_model_call(settings, block, clock):
    saved = []
    evaluator = FakeLLM([grades(4), grades(3, wants_to_end=True)])
    interviewer = FakeLLM(["hi", "q1"])
    s = make(settings, block, clock, interviewer, evaluator, persist=lambda sess: saved.append(sess.done))
    s.start()
    s.answer("intro")
    calls = len(interviewer.calls)
    reply = s.answer("I want to end the interview now.")
    assert len(interviewer.calls) == calls
    assert reply.message == END_REQUESTED_MESSAGE
    assert reply.done and reply.end_reason == "candidate"
    assert len(s._answers) == 1  # the request itself is not graded
    assert saved and saved[-1] is True
    assert s.export()["transcript"][-1]["content"] == END_REQUESTED_MESSAGE


def test_old_snapshot_without_simplified_still_loads(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]))
    s.start()
    snap = s.snapshot()
    snap["current"].pop("simplified")
    fresh = make(settings, block, clock, FakeLLM([]), FakeLLM([]))
    fresh.restore(snap)
    assert fresh._current == CurrentQuestion(**{**snap["current"], "simplified": False})
