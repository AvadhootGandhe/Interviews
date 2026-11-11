"""Edge cases for conduct warnings, termination and the short greeting."""
import pytest

from app.config import Settings
from app.interview.evaluator import SYSTEM_PROMPT
from app.interview.interviewer import Interviewer, render_instruction
from app.interview.models import Action
from app.llm import FakeLLM, LLMError
from app.question_bank import QuestionBank

from conftest import DATA, grades
from test_session import last_instruction, make

MIN = 60


def test_snapshot_restore_round_trip_keeps_warnings(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi", "warn1"]), FakeLLM([grades(4, conduct="off_topic")]))
    s.start()
    s.answer("recipes please")
    snap = s.snapshot()
    assert snap["warnings"] == 1 and snap["end_reason"] is None

    # A fresh session carries on: the next offence is the final warning.
    interviewer = FakeLLM(["warn2"])
    t = make(settings, block, clock, interviewer, FakeLLM([grades(4, conduct="off_topic")]))
    t.restore(snap)
    assert t.answer("more recipes").warning == 2
    assert "final warning" in last_instruction(interviewer)


def test_restore_of_old_snapshot_without_new_keys(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]))
    s.start()
    snap = s.snapshot()
    del snap["warnings"], snap["end_reason"]
    t = make(settings, block, clock, FakeLLM([]), FakeLLM([]))
    t.restore(snap)
    assert t.export()["warnings"] == 0 and t.export()["end_reason"] is None


def test_terminated_snapshot_round_trip(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi", "w1", "w2"]),
             FakeLLM([grades(4, conduct="disrespectful")] * 3))
    s.start()
    for _ in range(3):
        s.answer("rude")
    t = make(settings, block, clock, FakeLLM([]), FakeLLM([]))
    t.restore(s.snapshot())
    assert t.done and t.export()["end_reason"] == "conduct" and t.export()["warnings"] == 2


def test_warning_is_atomic_when_the_interviewer_fails(settings, block, clock):
    def boom(*_):
        raise LLMError("down")

    interviewer = FakeLLM(["hi", boom, "warn1"])
    evaluator = FakeLLM([grades(4, conduct="off_topic"), grades(4, conduct="off_topic")])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    before = s.snapshot()
    with pytest.raises(LLMError):
        s.answer("off topic")
    assert s.snapshot() == before
    assert s.answer("off topic").warning == 1  # the same answer can be sent again


def test_warning_on_a_follow_up_keeps_the_follow_up_count(settings, block, clock):
    interviewer = FakeLLM(["hi", "main q", "probe", "warn"])
    evaluator = FakeLLM([grades(5), grades(5), grades(4, conduct="off_topic")])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    s.answer("intro")
    s.answer("main answer")  # strong, but every main question gets one probe
    cur = s._current
    assert cur.source == "follow_up" and cur.follow_ups_used == 1
    s.answer("what's the weather?")
    assert s._current == cur and s._derived_chain == 0 and s._final_asked is False


def test_warning_repeats_a_bank_question_by_its_actual_wording(settings, block, clock):
    interviewer = FakeLLM(["hi", "Tell me about a conflict.", "warn"])
    evaluator = FakeLLM([grades(5), grades(4, conduct="disrespectful")])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    s.answer("intro")
    s.answer("rude")
    assert '"Tell me about a conflict."' in last_instruction(interviewer)


def test_max_conduct_strikes_validated(tmp_path):
    with pytest.raises(ValueError):
        Settings(_env_file=None, max_conduct_strikes=0, sessions_dir=tmp_path)
    assert Settings(_env_file=None, sessions_dir=tmp_path).max_conduct_strikes == 3


def test_two_strike_limit_makes_the_first_warning_final(tmp_path, block, clock):
    settings = Settings(_env_file=None, interviewer_model="fake/model", sessions_dir=tmp_path,
                        max_conduct_strikes=2, mongodb_uri=None)
    interviewer = FakeLLM(["hi", "warn"])
    s = make(settings, block, clock, interviewer, FakeLLM([grades(4, conduct="off_topic")] * 2))
    s.start()
    assert s.answer("x").warning == 1
    assert "final warning" in last_instruction(interviewer)
    assert s.answer("x").end_reason == "conduct"


def test_evaluator_prompt_explains_conduct_apart_from_off_topic():
    assert "conduct: a moderation flag, NOT a pillar" in SYSTEM_PROMPT
    assert "that is the off_topic boolean above" in SYSTEM_PROMPT
    assert 'When in doubt, use "ok"' in SYSTEM_PROMPT


def test_warning_instruction_renders_without_payload():
    text = render_instruction(Action.WARNING, {})
    assert "{" not in text and "}" not in text


# -- short greeting ----------------------------------------------------------

@pytest.mark.parametrize("mode", ["behavioral", "resume"])
def test_greeting_is_short_and_names_the_role_once(mode):
    block = QuestionBank({**DATA, "Amazon": {"AI Engineer": {"teamwork": [["Q?", 15]]}}}).block(
        "Amazon", "AI Engineer", "SDE-2")
    if mode == "resume":
        import dataclasses
        block = dataclasses.replace(block, mode="resume")
    llm = FakeLLM(["hi"])
    Interviewer(llm, "Priya Shah", block).speak(Action.GREETING, {"minutes": "30"}, [])
    text = llm.calls[0]["messages"][-1]["content"]
    assert "Greet Priya by first name" in text and "you are Alex" in text
    assert "senior" not in text.lower() and "Amazon" not in text
    assert text.count(block.role_title) == 1
    assert f"{block.level_title} {block.role_title}" in text
    assert "about 30 minutes" in text and "about themselves" in text
    assert ("based on their resume" in text) == (mode == "resume")
    # The persona stays senior in the system prompt.
    assert "senior" in llm.calls[0]["system"]
