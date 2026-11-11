"""Edge cases for how the interviewer and evaluator build their prompts."""
import pytest

from app.interview.evaluator import _MAX_TURN_CHARS, Evaluator
from app.interview.interviewer import (
    INSTRUCTIONS,
    RESUME_INSTRUCTIONS,
    Interviewer,
    render_instruction,
    senior_title,
)
from app.interview.models import Action, CurrentQuestion, Turn
from app.llm import FakeLLM, LLMError, LLMFormatError
from app.question_bank import QuestionBank, ReferenceBlock

from conftest import DATA, grades

Q = CurrentQuestion(text="Q?", root_text="Main Q?", source="bank", root_id="r", topic="teamwork")


def amazon_block(role="AIOps"):
    return QuestionBank({**DATA, "Amazon": {role: {"teamwork": [["Q-team?", 15]]}}}).block("Amazon", role, "Senior")


def resume_block():
    return ReferenceBlock(
        "General", "AIOps", "Fresher", {"Robotics {club} lead": ["Q?"]}, mode="resume", ordered=True,
        context="Built a {weird} robot.", angles={"Robotics {club} lead": "behavioral"},
    )


# -- role titles, never raw keys --------------------------------------------

@pytest.mark.parametrize("role", ["AIOps", "Backend", "AI Engineer", "ML Engineer"])
def test_prompts_use_real_job_title_not_data_key(role):
    block = amazon_block(role)
    assert block.role_title != role or role == "Backend"
    interviewer_llm, evaluator_llm = FakeLLM(["hello"]), FakeLLM([grades(4)])
    Interviewer(interviewer_llm, "Asha", block).speak(Action.GREETING, {"minutes": "30"}, [])
    Evaluator(evaluator_llm, block).evaluate(question=Q, answer="a", transcript=[])
    for text in (interviewer_llm.calls[0]["system"], interviewer_llm.calls[0]["messages"][-1]["content"],
                 evaluator_llm.calls[0]["system"]):
        assert block.role_title in text
        if role != "Backend":  # "Backend" is a word inside "Backend Engineer"
            assert f" {role} role" not in text and f"{role} candidates" not in text


def test_level_title_used_not_level_key():
    block = amazon_block()
    llm = FakeLLM(["hello"])
    Interviewer(llm, "Asha", block).speak(Action.GREETING, {"minutes": "30"}, [])
    assert "senior (SDE-3 and above)" in llm.calls[0]["system"]
    ev = Evaluator(FakeLLM([grades(4)]), block)
    assert "senior (SDE-3 and above)" in ev._system


def test_senior_persona_in_system_prompt_not_in_greeting():
    block = amazon_block()
    assert senior_title(block) == f"senior {block.role_title}"
    llm = FakeLLM(["hello"])
    Interviewer(llm, "Asha", block).speak(Action.GREETING, {"minutes": "30"}, [])
    assert f"Alex, a senior {block.role_title} at Amazon" in llm.calls[0]["system"]
    greeting = llm.calls[0]["messages"][-1]["content"]
    # "senior" may appear only as the candidate's level ("senior (SDE-3 and above)").
    assert greeting.lower().count("senior") == 1 and "Amazon" not in greeting


def test_evaluator_without_block_defaults_to_sde1_and_has_no_context():
    ev = Evaluator(FakeLLM([]))
    assert "SDE-1 software engineer" in ev._system and "CONTEXT" not in ev._system


def test_general_company_never_named_in_evaluator():
    block = QuestionBank(DATA).block("General", "Backend", "SDE-1")
    ev = Evaluator(FakeLLM([]), block)
    assert " at General" not in ev._system


# -- mode differences ------------------------------------------------------

def test_behavioral_and_resume_system_prompts_differ():
    b = Interviewer(FakeLLM([]), "Asha", amazon_block())._system
    r = Interviewer(FakeLLM([]), "Asha", resume_block())._system
    assert "BEHAVIORAL interview" in b and "NEVER ask technical" in b and "RESUME" not in b
    assert "RESUME DEEP-DIVE" in r and "Built a {weird} robot." in r and "NEVER ask technical" not in r


def test_resume_evaluator_includes_resume_context_behavioral_does_not():
    r = Evaluator(FakeLLM([]), resume_block())._system
    b = Evaluator(FakeLLM([]), amazon_block())._system
    assert "resume deep-dive" in r and "Built a {weird} robot." in r
    assert "resume" not in b.lower()


def test_braces_in_topics_and_resume_do_not_break_formatting():
    llm = FakeLLM(["hi", "q"])
    iv = Interviewer(llm, "Asha", resume_block())
    iv.speak(Action.NEXT_BANK_QUESTION, {"topic": "Robotics {club} lead"}, [])
    assert "Robotics {club} lead" in llm.calls[0]["messages"][-1]["content"]


def test_resume_mode_overrides_only_some_instructions():
    for action in Action:
        # Fixed server messages, or (MOVE_ON) planned into a normal next question.
        if action in (Action.TERMINATE, Action.END_REQUESTED, Action.MOVE_ON):
            continue
        b = render_instruction(action, {"topic": "x"}, "behavioral")
        r = render_instruction(action, {"topic": "x"}, "resume")
        if action in RESUME_INSTRUCTIONS or action is Action.FINAL_QUESTION:
            assert b != r, action
        else:
            assert b == r, action


def test_final_question_template_depends_on_payload():
    with_topic = render_instruction(Action.FINAL_QUESTION, {"topic": "ownership"})
    with_question = render_instruction(Action.FINAL_QUESTION, {"question": "Why?"})
    assert '"ownership"' in with_topic and '"Why?"' in with_question


def test_missing_payload_values_render_blank_not_crash():
    for action in INSTRUCTIONS:
        text = render_instruction(action, {})
        assert "{" not in text and "}" not in text


def test_list_payload_values_are_joined():
    text = render_instruction(Action.NO_BANK_LEFT, {"covered_topics": ["a", "b"], "level_title": "SDE-1"})
    assert "(a; b are covered)" in text


# -- interviewer message shape ---------------------------------------------

def test_opening_note_inserted_when_transcript_starts_with_interviewer():
    llm = FakeLLM(["q"])
    iv = Interviewer(llm, "Asha Rao", amazon_block())
    iv.speak(Action.NEXT_BANK_QUESTION, {"topic": "teamwork"},
             [Turn(role="interviewer", content="Hi"), Turn(role="candidate", content="I am Asha")])
    msgs = llm.calls[0]["messages"]
    assert msgs[0]["role"] == "user" and "just started" in msgs[0]["content"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[-1]["content"].startswith("I am Asha\n\n[INSTRUCTION FOR THIS TURN")


def test_instruction_is_its_own_message_after_an_interviewer_turn():
    llm = FakeLLM(["q"])
    Interviewer(llm, "Asha", amazon_block()).speak(Action.CLOSE, {}, [Turn(role="interviewer", content="Hi")])
    msgs = llm.calls[0]["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[-1]["content"].startswith("[INSTRUCTION FOR THIS TURN")


def test_first_name_only_in_greeting_and_extra_spaces_ignored():
    llm = FakeLLM(["hi"])
    Interviewer(llm, "  Asha   Rao ", amazon_block()).speak(Action.GREETING, {"minutes": "30"}, [])
    assert "Greet Asha by first name" in llm.calls[0]["messages"][-1]["content"]


@pytest.mark.parametrize("reply", ["", "   \n", None, {"text": "hi"}])
def test_empty_or_non_text_interviewer_reply_raises(reply):
    with pytest.raises(LLMError):
        Interviewer(FakeLLM([reply]), "Asha", amazon_block()).speak(Action.CLOSE, {}, [])


def test_interviewer_reply_is_trimmed():
    assert Interviewer(FakeLLM(["  hi there \n"]), "Asha", amazon_block()).speak(Action.CLOSE, {}, []) == "hi there"


# -- evaluator parsing -----------------------------------------------------

def test_evaluator_accepts_fenced_json_with_chatter():
    raw = 'Sure!\n```json\n{"trustworthiness": 2, "clarity": 3, "correctness": 4, "depth": 5}\n```'
    e = Evaluator(FakeLLM([raw])).evaluate(question=Q, answer="a", transcript=[])
    assert not e.degraded and (e.trustworthiness, e.depth) == (2, 5)


def test_evaluator_partial_json_uses_defaults_for_optional_fields():
    e = Evaluator(FakeLLM([{"trustworthiness": 4, "clarity": 4, "correctness": 4, "depth": 4}])).evaluate(
        question=Q, answer="a", transcript=[])
    assert not e.degraded and e.gaps == [] and e.topic == "general" and e.derived_question is None


def test_evaluator_retries_once_then_succeeds():
    llm = FakeLLM(["no json here", grades(5)])
    e = Evaluator(llm).evaluate(question=Q, answer="a", transcript=[])
    assert not e.degraded and len(llm.calls) == 2


def test_evaluator_gives_up_after_two_bad_replies():
    llm = FakeLLM([{"depth": 3}, LLMFormatError("bad"), grades(5)])
    e = Evaluator(llm).evaluate(question=Q, answer="a", transcript=[])
    assert e.degraded and len(llm.calls) == 2


def test_evaluator_json_array_reply_degrades():
    e = Evaluator(FakeLLM(["[1, 2, 3]", "[]"])).evaluate(question=Q, answer="a", transcript=[])
    assert e.degraded


def test_evaluator_provider_error_propagates():
    with pytest.raises(LLMError):
        Evaluator(FakeLLM([LLMError("down")])).evaluate(question=Q, answer="a", transcript=[])


def test_evaluator_prompt_marks_follow_ups_and_truncates_long_turns():
    llm = FakeLLM([grades(4)])
    follow = CurrentQuestion(text="What was your part?", root_text="Tell me about a conflict.",
                             source="follow_up", root_id="r", topic="conflict")
    long = "x" * (_MAX_TURN_CHARS + 500)
    Evaluator(llm).evaluate(question=follow, answer="my full answer " + long,
                            transcript=[Turn(role="candidate", content=long)])
    prompt = llm.calls[0]["messages"][0]["content"]
    assert "Main question: Tell me about a conflict." in prompt
    assert "follow-up that probed: What was your part?" in prompt
    assert "Candidate: " + "x" * _MAX_TURN_CHARS + "\n" in prompt
    assert prompt.endswith("my full answer " + long)  # the graded answer is never cut


def test_evaluator_prompt_for_main_question_has_no_follow_up_line():
    llm = FakeLLM([grades(4)])
    Evaluator(llm).evaluate(question=Q, answer="a", transcript=[])
    assert "follow-up that probed" not in llm.calls[0]["messages"][0]["content"]
    assert llm.calls[0]["json_schema"]["required"]  # schema sent to the model
