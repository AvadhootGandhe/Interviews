"""Edge cases for InterviewSession: lifecycle errors, atomicity, timing and mode differences."""
import pytest

from app.interview.models import EvaluatedAnswer
from app.interview.session import (
    INTRO_TEXT,
    InterviewSession,
    SessionClosed,
    SessionNotDone,
    SessionNotStarted,
)
from app.llm import FakeLLM, LLMError
from app.question_bank import ReferenceBlock

from conftest import grades
from test_session import last_instruction, make

MIN = 60
PILLARS = ("trustworthiness", "clarity", "correctness", "depth")


def resume_block(items=("Backend Engineer at Acme (2022 - 2024)", "Leadership: robotics club lead")):
    return ReferenceBlock(
        "General", "Backend", "SDE-1", {i: ["Q?"] for i in items},
        mode="resume", ordered=True, context="Backend Engineer at Acme. Robotics club lead.",
        angles={items[0]: "technical", items[-1]: "behavioral"},
    )


# -- lifecycle -------------------------------------------------------------

def test_answer_end_report_and_journey_before_start(settings, block, clock):
    s = make(settings, block, clock, FakeLLM([]), FakeLLM([]))
    with pytest.raises(SessionNotStarted):
        s.answer("hi")
    with pytest.raises(SessionNotStarted):
        s.end()
    with pytest.raises(SessionNotDone):
        s.report()
    with pytest.raises(SessionNotDone):
        s.journey()


def test_start_twice_is_refused_and_does_not_call_the_model_again(settings, block, clock):
    interviewer = FakeLLM(["hello"])
    s = make(settings, block, clock, interviewer, FakeLLM([]))
    s.start()
    with pytest.raises(RuntimeError):
        s.start()
    assert len(interviewer.calls) == 1


def test_start_failure_leaves_session_unstarted_and_retryable(settings, block, clock):
    interviewer = FakeLLM([LLMError("down"), "hello"])
    s = make(settings, block, clock, interviewer, FakeLLM([]))
    with pytest.raises(LLMError):
        s.start()
    with pytest.raises(SessionNotStarted):
        s.answer("hi")
    assert s.start().message == "hello"


def test_blank_answer_after_done_is_still_closed(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]))
    s.start()
    s.end()
    with pytest.raises(SessionClosed):
        s.answer("   ")


@pytest.mark.parametrize("blank", ["", " ", "\n\t  \n"])
def test_whitespace_answers_never_reach_the_evaluator(settings, block, clock, blank):
    evaluator = FakeLLM([])
    s = make(settings, block, clock, FakeLLM(["hi"]), evaluator)
    s.start()
    r = s.answer(blank)
    assert "Take your time" in r.message and not r.done
    assert evaluator.calls == [] and s.export()["answers"] == []


def test_answer_is_stored_trimmed(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi", "next"]), FakeLLM([grades(5)]))
    s.start()
    s.answer("   I am Asha.  \n")
    assert s.export()["answers"][0]["answer"] == "I am Asha."
    assert s.export()["transcript"][1]["content"] == "I am Asha."


def test_end_is_idempotent_and_saves_once(settings, block, clock):
    saved = []
    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]), persist=lambda x: saved.append(x.done))
    s.start()
    first, second, third = s.end(), s.end(), s.end()
    assert first.done and second.done and third.done
    assert saved == [True]


def test_end_after_natural_close_is_harmless(settings, block, clock):
    saved = []
    s = make(settings, block, clock, FakeLLM(["hi", "bye"]), FakeLLM([grades(5)]), persist=lambda x: saved.append(1))
    s.start()
    clock.advance(30 * MIN)
    assert s.answer("late").done
    assert s.end().done and saved == [1]


def test_persist_failure_never_breaks_the_interview(settings, block, clock):
    def boom(_):
        raise OSError("disk full")

    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]), reporter=FakeLLM([]), persist=boom)
    s.start()
    assert s.end().done
    assert s.report().pillars  # no answers: no model call, still a report


def test_ends_at_is_start_plus_total_and_never_moves(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi", "q"]), FakeLLM([grades(5)]))
    start = clock.now
    assert s.start().ends_at == start + settings.total_seconds
    clock.advance(5 * MIN)
    assert s.answer("intro").ends_at == start + settings.total_seconds


def test_interviewer_said_matches_exact_text_only(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["Hello Asha."]), FakeLLM([]))
    s.start()
    assert s.interviewer_said("Hello Asha.")
    assert not s.interviewer_said("Hello Asha")
    assert not s.interviewer_said("")


def test_candidate_text_is_not_counted_as_interviewer_text(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi", "next"]), FakeLLM([grades(5)]))
    s.start()
    s.answer("I am Asha.")
    assert not s.interviewer_said("I am Asha.")


# -- atomicity ---------------------------------------------------------------

def test_empty_interviewer_reply_is_an_error_and_changes_nothing(settings, block, clock):
    interviewer = FakeLLM(["hi", "   ", "real question"])
    s = make(settings, block, clock, interviewer, FakeLLM([grades(5), grades(5)]))
    s.start()
    with pytest.raises(LLMError):
        s.answer("intro")
    assert s.export()["answers"] == [] and len(s.export()["transcript"]) == 1
    assert s.answer("intro").message == "real question"


def test_failed_turn_inside_the_final_window_can_be_retried(settings, block, clock):
    interviewer = FakeLLM(["hi", "q1", LLMError("down"), "last q"])
    s = make(settings.model_copy(update={"min_follow_ups": 0}), block, clock, interviewer,
             FakeLLM([grades(5), grades(5), grades(5)]))
    s.start()
    s.answer("intro")
    clock.advance(23 * MIN)
    with pytest.raises(LLMError):
        s.answer("answer")
    assert len(s.export()["answers"]) == 1  # the failed answer was not recorded
    r = s.answer("answer")
    assert r.is_final_question and r.message == "last q"


# -- flow details ------------------------------------------------------------

def test_follow_up_without_angle_uses_default_for_weakest_pillar(settings, block, clock):
    interviewer = FakeLLM(["hi", "probe"])
    s = make(settings, block, clock, interviewer, FakeLLM([grades(4, depth=1, follow_up_angle="   ")]))
    s.start()
    s.answer("intro")
    assert "trade-offs or edge cases" in last_instruction(interviewer)


def test_gaps_are_joined_for_the_interviewer(settings, block, clock):
    interviewer = FakeLLM(["hi", "probe"])
    s = make(settings, block, clock, interviewer, FakeLLM([grades(2, gaps=["no result", "used we"])]))
    s.start()
    s.answer("intro")
    assert "no result; used we" in last_instruction(interviewer)


def test_derived_chain_is_capped_then_returns_to_main_questions(settings, block, clock):
    no_probe = settings.model_copy(update={"min_follow_ups": 0})
    evaluator = FakeLLM([grades(5, derived_question=f"Deeper {i}?") for i in range(4)])
    interviewer = FakeLLM(["hi"] + [f"m{i}" for i in range(4)])
    s = make(no_probe, block, clock, interviewer, evaluator)
    s.start()
    for _ in range(3):
        s.answer("a strong answer")
    sources = [a["source"] for a in s.export()["answers"]]
    assert sources == ["intro", "derived", "derived"]
    assert "reference questions" in last_instruction(interviewer)  # 3rd derived refused


def test_deep_derived_chain_records_each_parent(settings, block, clock):
    no_probe = settings.model_copy(update={"min_follow_ups": 0})
    evaluator = FakeLLM([grades(5, derived_question="Deeper A?"), grades(5, derived_question="Deeper B?"), grades(5)])
    s = make(no_probe, block, clock, FakeLLM(["hi", "a", "b", "c"]), evaluator)
    s.start()
    for _ in range(3):
        s.answer("answer")
    answers = s.export()["answers"]
    assert answers[0]["root_id"] == "intro"
    assert answers[1]["parent_id"] == "intro"
    assert answers[2]["parent_id"] == answers[1]["root_id"] != answers[2]["root_id"]


def test_follow_ups_share_the_root_of_their_thread(settings, block, clock):
    weak = grades(2, follow_up_angle="your part?")
    s = make(settings, block, clock, FakeLLM(["hi", "p1", "p2", "next"]), FakeLLM([weak, weak, weak]))
    s.start()
    for _ in range(3):
        s.answer("vague")
    answers = s.export()["answers"]
    assert [a["source"] for a in answers] == ["intro", "follow_up", "follow_up"]
    assert {a["root_id"] for a in answers} == {"intro"}
    assert all(a["root_question"] == INTRO_TEXT for a in answers)


def test_strong_final_window_answer_with_derived_question_makes_it_the_last_question(settings, block, clock):
    interviewer = FakeLLM(["hi", "last"])
    s = make(settings, block, clock, interviewer, FakeLLM([grades(5, derived_question="What did the client say?")]))
    s.start()
    clock.advance(22 * MIN)
    r = s.answer("intro with a client story")
    assert r.is_final_question
    assert "What did the client say?" in last_instruction(interviewer)


def test_weak_final_window_answer_ignores_derived_question(settings, block, clock):
    interviewer = FakeLLM(["hi", "last"])
    s = make(settings, block, clock, interviewer, FakeLLM([grades(1, derived_question="What did the client say?")]))
    s.start()
    clock.advance(22 * MIN)
    assert s.answer("vague").is_final_question
    assert "What did the client say?" not in last_instruction(interviewer)
    assert "last question" in last_instruction(interviewer)


def test_reply_to_any_questions_closes_even_if_time_remains(settings, block, clock):
    interviewer = FakeLLM(["hi", "last", "any q?", "bye"])
    evaluator = FakeLLM([grades(5), grades(5)])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    clock.advance(22 * MIN)
    s.answer("intro")
    s.answer("last answer")
    r = s.answer("No questions, thanks.")
    assert r.done and len(evaluator.calls) == 2
    assert [a["source"] for a in s.export()["answers"]] == ["intro", "final"]


def test_time_up_on_final_answer_closes_without_asking_for_questions(settings, block, clock):
    interviewer = FakeLLM(["hi", "last", "bye"])
    s = make(settings, block, clock, interviewer, FakeLLM([grades(5), grades(5)]))
    s.start()
    clock.advance(22 * MIN)
    s.answer("intro")
    clock.advance(10 * MIN)
    assert s.answer("long last answer").done
    assert "Do not ask any question" in last_instruction(interviewer)


def test_derived_answer_topic_comes_from_evaluator_bank_topic_from_block(settings, block, clock):
    no_probe = settings.model_copy(update={"min_follow_ups": 0})
    evaluator = FakeLLM([grades(5, topic="ownership"), grades(5, topic="ignored")])
    s = make(no_probe, block, clock, FakeLLM(["hi", "q", "q2"]), evaluator)
    s.start()
    s.answer("intro")
    s.answer("bank answer")
    answers = s.export()["answers"]
    assert answers[0]["topic"] == "ownership"  # intro: evaluator's label
    assert answers[1]["topic"] in block.topic_names  # bank: the block's competency


def test_degraded_evaluation_is_recorded_and_excluded_from_report(settings, block, clock):
    reporter = FakeLLM([])
    s = make(settings, block, clock, FakeLLM(["hi", "q"]), FakeLLM(["junk", "junk"]), reporter=reporter)
    s.start()
    s.answer("intro")
    s.end()
    assert s.export()["answers"][0]["evaluation"]["degraded"]
    rep = s.report()
    assert reporter.calls == [] and all(not p.judged for p in rep.pillars.values())


def test_export_holds_role_title_and_mode_not_just_the_key(settings, clock):
    from app.question_bank import QuestionBank
    from conftest import DATA

    block = QuestionBank({**DATA, "Amazon": {"AIOps": {"teamwork": [["Q?", 15]]}}}).block("Amazon", "AIOps", "SDE-1")
    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]))
    s.start()
    out = s.export()
    assert out["role"] == "AIOps" and out["role_title"] != "AIOps" and out["mode"] == "behavioral"


# -- resume mode -------------------------------------------------------------

def test_resume_items_are_asked_in_order_with_their_angles(settings, clock):
    block = resume_block()
    no_probe = settings.model_copy(update={"min_follow_ups": 0})
    interviewer = FakeLLM(["hi", "item1", "item2", "own"])
    s = make(no_probe, block, clock, interviewer, FakeLLM([grades(5)] * 3))
    s.start()
    s.answer("intro")
    first = last_instruction(interviewer)
    assert "Backend Engineer at Acme (2022 - 2024)" in first and "technical angle" in first
    s.answer("answer")
    second = last_instruction(interviewer)
    assert "robotics club lead" in second and "behavioral angle" in second
    s.answer("answer")  # every item used -> a resume question of Alex's own choosing
    own = last_instruction(interviewer)
    assert "part of their resume not covered yet" in own
    assert "behavioral question about a real past situation" not in own


def test_resume_own_question_still_gets_the_minimum_probe(settings, clock):
    block = resume_block(items=("Only item",))
    interviewer = FakeLLM(["hi", "item", "probe", "own", "probe2"])
    s = make(settings, block, clock, interviewer, FakeLLM([grades(5)] * 4))
    s.start()
    s.answer("intro")
    s.answer("item answer")
    s.answer("probe answer")
    s.answer("own answer")
    assert [a["source"] for a in s.export()["answers"]] == ["intro", "bank", "follow_up", "own"]
    assert "Probe their last answer" in last_instruction(interviewer)


def test_resume_final_window_uses_next_unused_item(settings, clock):
    block = resume_block()
    interviewer = FakeLLM(["hi", "last"])
    s = make(settings, block, clock, interviewer, FakeLLM([grades(5)]))
    s.start()
    clock.advance(23 * MIN)
    assert s.answer("intro").is_final_question
    final = last_instruction(interviewer)
    assert "last question" in final and "Backend Engineer at Acme" in final and "from their resume" in final


def test_behavioral_final_fallback_when_block_empty(settings, clock):
    empty = ReferenceBlock("Acme", "Backend", "SDE-1", {})
    interviewer = FakeLLM(["hi", "last"])
    s = make(settings, empty, clock, interviewer, FakeLLM([grades(5)]))
    s.start()
    clock.advance(23 * MIN)
    assert s.answer("intro").is_final_question
    assert "behavioral question yourself" in last_instruction(interviewer)


def test_single_topic_block_repeats_rather_than_crashing(settings, clock):
    one = ReferenceBlock("Acme", "Backend", "SDE-1", {"teamwork": ["Q?"]})
    no_probe = settings.model_copy(update={"min_follow_ups": 0})
    interviewer = FakeLLM(["hi", "q1", "q2"])
    s = make(no_probe, one, clock, interviewer, FakeLLM([grades(5), grades(5)]))
    s.start()
    s.answer("intro")
    s.answer("teamwork answer")
    assert '"teamwork"' in last_instruction(interviewer)
