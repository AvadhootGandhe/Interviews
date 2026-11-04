from app.interview.models import Action, Evaluation, RawEvaluation
from app.interview.policy import PolicyState, next_step

from conftest import grades

MIN = 60


def state(**kw) -> PolicyState:
    base = dict(
        started_at=0.0, total_seconds=30 * MIN, final_window_seconds=8 * MIN,
        pass_threshold=3.5, max_follow_ups=2, max_derived_chain=2,
        follow_ups_used=0, derived_chain=0, final_asked=False,
    )
    base.update(kw)
    return PolicyState(**base)


def ev(value=4, **kw) -> Evaluation:
    return Evaluation.from_raw(RawEvaluation.model_validate(grades(value, **kw)))


def test_weak_answer_gets_follow_ups_up_to_the_cap():
    weak = ev(2)
    assert next_step(state(follow_ups_used=0), weak, 5 * MIN) is Action.FOLLOW_UP
    assert next_step(state(follow_ups_used=1), weak, 5 * MIN) is Action.FOLLOW_UP
    assert next_step(state(follow_ups_used=2), weak, 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_strong_answer_moves_on():
    assert next_step(state(), ev(5), 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_derived_question_when_answer_opens_a_thread():
    strong = ev(5, derived_question="Tell me more about that cache.")
    assert next_step(state(), strong, 5 * MIN) is Action.DERIVED_QUESTION
    assert next_step(state(derived_chain=2), strong, 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_final_question_inside_final_window_even_if_answer_is_weak():
    assert next_step(state(), ev(2), 22 * MIN) is Action.FINAL_QUESTION
    assert next_step(state(), ev(5), 29 * MIN) is Action.FINAL_QUESTION


def test_just_before_the_window_is_normal_flow():
    assert next_step(state(), ev(5), 21 * MIN + 59) is Action.NEXT_BANK_QUESTION


def test_after_final_question_ask_for_their_questions_then_close():
    assert next_step(state(final_asked=True), ev(1), 25 * MIN) is Action.CANDIDATE_QUESTIONS
    assert next_step(state(final_asked=True, candidate_asked=True), ev(5), 25 * MIN) is Action.CLOSE


def test_main_question_always_gets_one_probe_then_existing_rules():
    strong = ev(5)
    assert next_step(state(is_main=True, min_follow_ups=1), strong, 5 * MIN) is Action.FOLLOW_UP
    assert next_step(state(is_main=True, min_follow_ups=1, follow_ups_used=1), strong, 5 * MIN) is Action.NEXT_BANK_QUESTION
    # still weak after the probe: the existing rule gives a second one, never a third
    assert next_step(state(is_main=True, min_follow_ups=1, follow_ups_used=1), ev(2), 5 * MIN) is Action.FOLLOW_UP
    assert next_step(state(is_main=True, min_follow_ups=1, follow_ups_used=2), ev(2), 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_intro_and_probes_are_not_forced_to_follow_up():
    assert next_step(state(is_main=False, min_follow_ups=1), ev(5), 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_final_window_beats_the_minimum_probe():
    assert next_step(state(is_main=True, min_follow_ups=1), ev(5), 23 * MIN) is Action.FINAL_QUESTION


def test_time_up_closes():
    assert next_step(state(), ev(5), 30 * MIN) is Action.CLOSE
    assert next_step(state(), ev(5), 45 * MIN) is Action.CLOSE


def test_off_topic_counts_as_weak():
    assert next_step(state(), ev(5, off_topic=True), 5 * MIN) is Action.FOLLOW_UP


def test_degraded_evaluation_never_triggers_follow_up():
    assert next_step(state(), Evaluation.fallback(), 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_weakest_pillar_is_repaired_when_model_is_wrong():
    e = ev(4, correctness=2, weakest_pillar="clarity")
    assert e.weakest_pillar == "correctness"


def test_grades_are_clamped():
    e = ev(4, depth=9, clarity=0)
    assert e.depth == 5 and e.clarity == 1
