"""Edge cases for next_step(): every rule at and around its boundary."""
import pytest

from app.interview.models import Action, Evaluation, RawEvaluation
from app.interview.policy import PolicyState, is_weak, next_step

from conftest import grades

MIN = 60
TOTAL = 30 * MIN
WINDOW = 8 * MIN
WINDOW_START = TOTAL - WINDOW  # 22 minutes in


def state(**kw) -> PolicyState:
    base = dict(
        started_at=0.0, total_seconds=TOTAL, final_window_seconds=WINDOW,
        pass_threshold=3.5, max_follow_ups=2, max_derived_chain=2,
        follow_ups_used=0, derived_chain=0, final_asked=False,
    )
    base.update(kw)
    return PolicyState(**base)


def ev(value=4, **kw) -> Evaluation:
    return Evaluation.from_raw(RawEvaluation.model_validate(grades(value, **kw)))


# -- rule 1: close --------------------------------------------------------

def test_close_exactly_at_time_up_but_not_a_moment_before():
    assert next_step(state(), ev(5), TOTAL) is Action.CLOSE
    assert next_step(state(), ev(5), TOTAL - 0.001) is Action.FINAL_QUESTION


def test_started_at_offset_is_respected():
    s = state(started_at=1000.0)
    assert next_step(s, ev(5), 1000.0 + 5 * MIN) is Action.NEXT_BANK_QUESTION
    assert next_step(s, ev(5), 1000.0 + TOTAL) is Action.CLOSE


def test_candidate_asked_closes_even_with_lots_of_time_left():
    assert next_step(state(candidate_asked=True), ev(1), 1 * MIN) is Action.CLOSE


def test_time_up_beats_final_asked():
    assert next_step(state(final_asked=True), ev(5), TOTAL + 1) is Action.CLOSE


def test_clock_before_start_is_treated_as_lots_of_time():
    # A clock that went backwards must not crash or close the interview.
    assert next_step(state(started_at=100.0), ev(5), 0.0) is Action.NEXT_BANK_QUESTION


# -- rule 2: "any questions?" after the last question -------------------------

def test_final_asked_always_leads_to_candidate_questions_whatever_the_answer():
    for e in (ev(1), ev(5), ev(5, off_topic=True), ev(5, derived_question="More?"), Evaluation.fallback()):
        assert next_step(state(final_asked=True), e, 1 * MIN) is Action.CANDIDATE_QUESTIONS


def test_final_asked_beats_minimum_probe_and_follow_up_caps():
    s = state(final_asked=True, is_main=True, min_follow_ups=1, follow_ups_used=0)
    assert next_step(s, ev(1), 5 * MIN) is Action.CANDIDATE_QUESTIONS


# -- rule 3: final window --------------------------------------------------

def test_final_window_starts_exactly_at_its_edge():
    assert next_step(state(), ev(5), WINDOW_START) is Action.FINAL_QUESTION
    assert next_step(state(), ev(5), WINDOW_START - 0.001) is Action.NEXT_BANK_QUESTION


def test_final_window_beats_weak_answer_and_derived_question():
    assert next_step(state(), ev(1, off_topic=True), WINDOW_START) is Action.FINAL_QUESTION
    assert next_step(state(), ev(5, derived_question="Why?"), WINDOW_START) is Action.FINAL_QUESTION


# -- rule 4: minimum probe ---------------------------------------------------

@pytest.mark.parametrize("used,expected", [(0, Action.FOLLOW_UP), (1, Action.NEXT_BANK_QUESTION)])
def test_minimum_probe_boundary(used, expected):
    s = state(is_main=True, min_follow_ups=1, follow_ups_used=used)
    assert next_step(s, ev(5), 5 * MIN) is expected


def test_minimum_probe_applies_even_to_degraded_evaluation():
    s = state(is_main=True, min_follow_ups=1)
    assert next_step(s, Evaluation.fallback(), 5 * MIN) is Action.FOLLOW_UP


def test_minimum_probe_comes_before_a_derived_question():
    s = state(is_main=True, min_follow_ups=1)
    assert next_step(s, ev(5, derived_question="Tell me more."), 5 * MIN) is Action.FOLLOW_UP


def test_zero_minimum_means_no_forced_probe():
    s = state(is_main=True, min_follow_ups=0)
    assert next_step(s, ev(5), 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_minimum_equal_to_maximum():
    s = state(is_main=True, min_follow_ups=2, max_follow_ups=2)
    assert next_step(s, ev(5), 5 * MIN) is Action.FOLLOW_UP
    assert next_step(state(is_main=True, min_follow_ups=2, max_follow_ups=2, follow_ups_used=1), ev(5), 5 * MIN) is Action.FOLLOW_UP
    assert next_step(state(is_main=True, min_follow_ups=2, max_follow_ups=2, follow_ups_used=2), ev(1), 5 * MIN) is Action.NEXT_BANK_QUESTION


# -- rule 5: weak answers ----------------------------------------------------

def test_average_exactly_at_threshold_is_not_weak():
    exact = ev(4, trustworthiness=3, clarity=3)  # (3+3+4+4)/4 = 3.5
    assert exact.average == 3.5
    assert not is_weak(exact, 3.5)
    assert next_step(state(), exact, 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_average_just_under_threshold_is_weak():
    under = ev(4, trustworthiness=3, clarity=3, depth=3)  # 3.25
    assert is_weak(under, 3.5)
    assert next_step(state(), under, 5 * MIN) is Action.FOLLOW_UP


def test_off_topic_with_perfect_grades_is_still_weak_until_the_cap():
    e = ev(5, off_topic=True)
    assert next_step(state(follow_ups_used=1), e, 5 * MIN) is Action.FOLLOW_UP
    assert next_step(state(follow_ups_used=2), e, 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_degraded_off_topic_is_never_weak():
    e = Evaluation(trustworthiness=1, clarity=1, correctness=1, depth=1, off_topic=True, degraded=True)
    assert not is_weak(e, 3.5)
    assert next_step(state(), e, 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_zero_max_follow_ups_means_weak_answers_move_on():
    assert next_step(state(max_follow_ups=0), ev(1), 5 * MIN) is Action.NEXT_BANK_QUESTION


def test_weak_answer_with_derived_question_prefers_follow_up():
    assert next_step(state(), ev(1, derived_question="Tell me more."), 5 * MIN) is Action.FOLLOW_UP


def test_weak_answer_past_cap_can_still_take_a_derived_question():
    s = state(follow_ups_used=2)
    assert next_step(s, ev(1, derived_question="Tell me more."), 5 * MIN) is Action.DERIVED_QUESTION


# -- rule 6: derived chain ---------------------------------------------------

@pytest.mark.parametrize("chain,expected", [
    (0, Action.DERIVED_QUESTION), (1, Action.DERIVED_QUESTION), (2, Action.NEXT_BANK_QUESTION), (5, Action.NEXT_BANK_QUESTION),
])
def test_derived_chain_boundary(chain, expected):
    assert next_step(state(derived_chain=chain), ev(5, derived_question="Why?"), 5 * MIN) is expected


def test_zero_max_derived_chain_never_derives():
    assert next_step(state(max_derived_chain=0), ev(5, derived_question="Why?"), 5 * MIN) is Action.NEXT_BANK_QUESTION


@pytest.mark.parametrize("blank", ["", "  ", "null", "None", "N/A"])
def test_blank_derived_question_is_ignored(blank):
    e = ev(5, derived_question=blank)
    assert e.derived_question is None
    assert next_step(state(), e, 5 * MIN) is Action.NEXT_BANK_QUESTION


# -- evaluation model edges --------------------------------------------------

def test_grades_as_strings_and_floats_are_rounded_and_clamped():
    e = ev(4, clarity="2.6", depth=4.4, correctness=-3, trustworthiness="99")
    assert (e.clarity, e.depth, e.correctness, e.trustworthiness) == (3, 4, 1, 5)


@pytest.mark.parametrize("bad", ["high", None, [], {}])
def test_non_numeric_grade_is_rejected(bad):
    with pytest.raises(ValueError):
        RawEvaluation.model_validate(grades(4, depth=bad))


def test_missing_pillar_is_rejected():
    data = grades(4)
    del data["depth"]
    with pytest.raises(ValueError):
        RawEvaluation.model_validate(data)


def test_gaps_are_trimmed_blank_dropped_and_capped_at_three():
    e = ev(4, gaps=["  a ", "", "   ", "b", "c", "d"])
    assert e.gaps == ["a", "b", "c"]


def test_unknown_weakest_pillar_is_repaired_with_tie_break():
    assert ev(3, weakest_pillar="vibes").weakest_pillar == "correctness"  # all tied
    assert ev(4, depth=2, clarity=2, weakest_pillar="").weakest_pillar == "depth"
    assert ev(4, trustworthiness=2, clarity=2).weakest_pillar == "trustworthiness"
    assert ev(4, clarity=1, weakest_pillar="clarity").weakest_pillar == "clarity"  # model was right


def test_fallback_is_degraded_and_neutral():
    f = Evaluation.fallback()
    assert f.degraded and f.average == 3 and f.derived_question is None and not f.off_topic
