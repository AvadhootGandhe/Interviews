import json
import random
import re

import pytest

from app.interview.evaluator import Evaluator
from app.interview.interviewer import Interviewer
from app.interview.report import Reporter
from app.interview.session import InterviewSession, SessionClosed, SessionNotDone
from app.llm import FakeLLM, LLMError
from app.store import SessionStore

from conftest import grades

MIN = 60


def make(settings, block, clock, interviewer, evaluator, reporter=None, persist=None, rng=None):
    return InterviewSession(
        candidate_name="Asha Rao", company=block.company, role=block.role, level=block.level,
        interviewer=Interviewer(interviewer, "Asha Rao", block),
        evaluator=Evaluator(evaluator, block),
        reporter=Reporter(reporter or FakeLLM([])),
        block=block, settings=settings, clock=clock, persist=persist,
        rng=rng or random.Random(1),
    )


def topics_asked(llm: FakeLLM) -> list[str]:
    """Topics the session told the interviewer to draw from, in order."""
    found = []
    for call in llm.calls:
        m = re.search(r'shows (?:the competency )?"([^"]+)"', call["messages"][-1]["content"])
        if m:
            found.append(m.group(1))
    return found


def last_instruction(llm: FakeLLM) -> str:
    return llm.calls[-1]["messages"][-1]["content"]


def test_full_scripted_interview(settings, block, clock):
    """intro -> (derived + follow-ups) -> question -> follow-up -> question -> last question
    -> "any questions for me?" -> close, with the existing 4-pillar follow-up logic."""
    weak = grades(2, gaps=["no detail"], follow_up_angle="what was your part?")
    evaluator = FakeLLM([
        grades(5, derived_question="Tell me more about that team project."),  # intro -> derived
        weak,                    # derived answer -> follow-up 1
        weak,                    # follow-up 1 answer -> follow-up 2
        weak,                    # follow-up 2 answer -> cap reached -> main question 1
        grades(5),               # main q1, strong -> still one probe (min 1 follow-up)
        grades(5),               # probe answered well -> main question 2
        grades(4),               # main q2 (clock jumped) -> last question
        grades(4),               # last answer -> "any questions for me?"
    ])                           # the candidate's question is not graded -> close
    interviewer = FakeLLM([f"msg{i}" for i in range(10)])
    saved = []
    store = SessionStore(settings.sessions_dir)
    s = make(settings, block, clock, interviewer, evaluator,
             reporter=FakeLLM([{"pillars": {}, "topics_to_improve": ["Owning your part"]}]),
             persist=lambda sess: (saved.append(sess.done), store.save(sess)))

    first = s.start()
    assert first.message == "msg0" and not first.done
    greeting = last_instruction(interviewer)
    assert "about themselves" in greeting
    # Alex gives only her name, then the level and role (once), as a behavioral interview.
    assert "you are Alex" in greeting and "senior" not in greeting and "Acme" not in greeting
    assert "their SDE-1 Backend Engineer behavioral interview today" in greeting
    system = interviewer.calls[0]["system"]
    assert "BEHAVIORAL interview" in system and "NEVER ask technical" in system

    s.answer("I am a final year student who led a team project.")
    assert "team project" in last_instruction(interviewer)  # derived question
    for _ in range(2):
        s.answer("It was mostly a team thing.")
        assert "probes this angle" in last_instruction(interviewer) or "Probe their last answer" in last_instruction(interviewer)
    s.answer("Not sure.")
    assert "behavioral question about a real past situation" in last_instruction(interviewer)  # cap: no 3rd

    s.answer("I organised the sprint and we shipped on time.")
    assert "Probe their last answer" in last_instruction(interviewer)  # strong, but always one probe
    s.answer("My part was splitting the work and unblocking two teammates.")
    assert "behavioral question about a real past situation" in last_instruction(interviewer)

    clock.advance(23 * MIN)
    final = s.answer("I asked my teammate directly and we agreed a plan.")
    assert final.is_final_question and not final.done
    assert "last question" in last_instruction(interviewer)

    ask = s.answer("I learned to raise problems early.")
    assert not ask.done and not ask.is_final_question
    assert "any questions for you" in last_instruction(interviewer)

    graded_before = len(evaluator.calls)
    closing = s.answer("What does a typical week look like on the team?")
    assert closing.done
    assert len(evaluator.calls) == graded_before  # the candidate's own question is not graded
    assert "Do not ask any question" in last_instruction(interviewer)
    assert saved == [True]

    sources = [a["source"] for a in s.export()["answers"]]
    assert sources == ["intro", "derived", "follow_up", "follow_up", "bank", "follow_up", "bank", "final"]

    roles = [t["role"] for t in s.export()["transcript"]]
    assert roles == ["interviewer"] + ["candidate", "interviewer"] * 9

    # The AI writes the question, so the record holds what it actually said; a probe keeps its root.
    roots = [a["root_question"] for a in s.export()["answers"]]
    assert roots[4:] == ["msg4", "msg4", "msg6", "msg7"]

    # Competency rotation: three different ones from the block, none repeated.
    asked = topics_asked(interviewer)
    assert len(asked) == 3 and len(set(asked)) == 3
    assert set(asked) <= set(block.topic_names)

    # The exact company + role block is in both prompts as context; other roles are not.
    for llm in (interviewer, evaluator):
        system = llm.calls[0]["system"]
        assert "Q-array vs list?" in system and "Q-design a cache?" in system
        assert "Backend" in system and "Acme" in system
        assert "Q-what is a container?" not in system and "Q-joins?" not in system

    saved_file = json.loads((settings.sessions_dir / f"{s.session_id}.json").read_text())
    assert saved_file["done"] is True

    with pytest.raises(SessionClosed):
        s.answer("hello?")

    rep = s.report()
    assert rep.topics_to_improve == ["Owning your part"]
    assert s.report() is rep  # cached


def test_report_before_done_is_refused(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]))
    s.start()
    with pytest.raises(SessionNotDone):
        s.report()


def test_evaluator_failure_changes_nothing_and_retry_works(settings, block, clock):
    evaluator = FakeLLM([LLMError("down"), grades(5)])
    interviewer = FakeLLM(["hello", "next question"])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    with pytest.raises(LLMError):
        s.answer("my intro")
    assert len(s.export()["transcript"]) == 1 and s.export()["answers"] == []
    reply = s.answer("my intro")
    assert reply.message == "next question"
    assert len(s.export()["transcript"]) == 3


def test_interviewer_failure_changes_nothing(settings, block, clock):
    evaluator = FakeLLM([grades(5), grades(5)])
    interviewer = FakeLLM(["hello", LLMError("down"), "ok"])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    with pytest.raises(LLMError):
        s.answer("my intro")
    assert s.export()["answers"] == [] and len(s.export()["transcript"]) == 1
    s.answer("my intro")
    assert len(s.export()["answers"]) == 1


def test_garbage_evaluator_output_degrades_gracefully(settings, block, clock):
    evaluator = FakeLLM(["not json", {"clarity": "x"}, "still not json", "no"])
    interviewer = FakeLLM(["hello", "ok one", "ok two"])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    s.answer("intro")  # degraded evaluation: no follow-up, moves to bank
    assert "reference questions" in last_instruction(interviewer)
    assert s.export()["answers"][0]["evaluation"]["degraded"] is True


def test_blank_answer_gets_a_nudge_without_state_change(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hello"]), FakeLLM([]))
    s.start()
    r = s.answer("   ")
    assert "Take your time" in r.message
    assert len(s.export()["transcript"]) == 1


def test_time_up_before_final_question_closes(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hello", "bye"]), FakeLLM([grades(5)]))
    s.start()
    clock.advance(31 * MIN)
    assert s.answer("late answer").done


def test_empty_block_falls_back_to_own_question(settings, clock):
    from app.question_bank import ReferenceBlock

    empty = ReferenceBlock("Acme", "Backend", "SDE-1", {})
    interviewer = FakeLLM(["hello", "own"])
    s = make(settings, empty, clock, interviewer, FakeLLM([grades(5)]))
    s.start()
    s.answer("intro")
    assert "not covered yet" in last_instruction(interviewer)


def test_topics_cycle_without_immediate_repeats(settings, clock):
    from app.question_bank import ReferenceBlock

    two = ReferenceBlock("Acme", "Backend", "SDE-1", {"sql": ["Q1?"], "os": ["Q2?"]})
    interviewer = FakeLLM(["hello"] + [f"m{i}" for i in range(5)])
    no_probe = settings.model_copy(update={"min_follow_ups": 0})  # isolate rotation from probes
    s = make(no_probe, two, clock, interviewer, FakeLLM([grades(5)] * 5))
    s.start()
    for _ in range(5):
        s.answer("fine")
    asked = topics_asked(interviewer)
    assert len(asked) == 5 and set(asked[:2]) == {"sql", "os"}
    assert all(a != b for a, b in zip(asked, asked[1:]))


def test_general_interview_has_no_company_in_greeting_or_prompts(settings, clock):
    from app.question_bank import ReferenceBlock

    general = ReferenceBlock("General", "Backend", "Fresher", {"sql": ["Q1?"]})
    interviewer = FakeLLM(["hello"])
    s = make(settings, general, clock, interviewer, FakeLLM([]))
    s.start()
    greeting = last_instruction(interviewer)
    assert "you are Alex" in greeting and "senior" not in greeting
    assert "General" not in greeting and "at " + "General" not in interviewer.calls[0]["system"]
    assert "fresher (entry-level) Backend Engineer behavioral interview today" in greeting
    assert s.export()["level"] == "Fresher"


def test_time_up_during_candidate_questions_still_closes(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hello", "q", "last", "any questions?", "bye"]),
             FakeLLM([grades(5), grades(5), grades(5)]))
    s.start()
    s.answer("intro")
    clock.advance(23 * MIN)
    assert s.answer("answer").is_final_question
    s.answer("last answer")
    assert s.answer("No, thank you.").done


def test_resume_final_question_stays_on_the_resume_when_items_run_out(settings, clock):
    """All selected resume items used and no derived question: the last question must
    still be about the resume, not a generic behavioral one."""
    from app.question_bank import ReferenceBlock

    resume = ReferenceBlock(
        "General", "Backend", "SDE-1", {"Backend Engineer at Acme (2022 - 2024)": ["Q?"]},
        mode="resume", ordered=True, context="Backend Engineer at Acme",
        angles={"Backend Engineer at Acme (2022 - 2024)": "technical"},
    )
    interviewer = FakeLLM(["hello", "item", "last"])
    s = make(settings, resume, clock, interviewer, FakeLLM([grades(5), grades(5)]))
    s.start()
    s.answer("intro")                     # -> the only resume item
    clock.advance(23 * MIN)               # final window, the item is already used
    assert s.answer("answer").is_final_question
    final = last_instruction(interviewer)
    assert "resume not covered yet" in final
    assert "behavioral question" not in final


def test_end_early_closes_without_model_calls_and_reports_answers_so_far(settings, block, clock):
    interviewer = FakeLLM(["hi", "next?"])
    evaluator = FakeLLM([grades(5)])
    s = make(settings, block, clock, interviewer, evaluator, reporter=FakeLLM([{
        "pillars": {p: {"lacked": False, "reason": "Fine."} for p in ("trustworthiness", "clarity", "correctness", "depth")},
        "topics_to_improve": ["Structuring stories with STAR"],
    }]))
    with pytest.raises(SessionNotDone):
        s.report()
    s.start()
    s.answer("I am Asha, I interned at Infosys.")
    calls = (len(interviewer.calls), len(evaluator.calls))

    reply = s.end()
    assert reply.done and s.done and reply.message == ""
    assert s.end().done  # idempotent
    assert (len(interviewer.calls), len(evaluator.calls)) == calls  # no model call
    with pytest.raises(SessionClosed):
        s.answer("more")
    assert s.report().topics_to_improve == ["Structuring stories with STAR"]
    assert [n.label for n in s.journey().nodes] == ["About you"]


def test_end_before_any_answer_still_gives_feedback(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]))
    s.start()
    s.end()
    assert all(p.reason for p in s.report().pillars.values())  # "not enough answers", no model call
    assert s.journey().nodes == []
