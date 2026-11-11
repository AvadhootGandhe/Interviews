"""Conduct warnings and termination: policy, session and API."""
import pytest
from fastapi.testclient import TestClient

from app.interview.interviewer import INSTRUCTIONS, terminate_message
from app.interview.models import Action, Evaluation, RawEvaluation
from app.interview.policy import PolicyState, next_step
from app.interview.session import INTRO_TEXT, SessionClosed
from app.llm import FakeLLM
from app.main import create_app

from conftest import grades
from test_session import last_instruction, make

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


# -- policy ------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["disrespectful", "off_topic"])
def test_warning_on_first_and_second_offence_terminate_on_third(kind):
    bad = ev(conduct=kind)
    assert next_step(state(strikes=0), bad, 5 * MIN) is Action.WARNING
    assert next_step(state(strikes=1), bad, 5 * MIN) is Action.WARNING
    assert next_step(state(strikes=2), bad, 5 * MIN) is Action.TERMINATE


def test_close_beats_conduct():
    bad = ev(conduct="disrespectful")
    assert next_step(state(strikes=2), bad, 31 * MIN) is Action.CLOSE  # time up
    assert next_step(state(strikes=2, candidate_asked=True), bad, 5 * MIN) is Action.CLOSE


def test_conduct_beats_the_rest_of_the_order():
    bad = ev(2, conduct="off_topic", derived_question="Why?")
    assert next_step(state(final_asked=True), bad, 5 * MIN) is Action.WARNING
    assert next_step(state(), bad, 25 * MIN) is Action.WARNING  # inside the final window
    assert next_step(state(is_main=True, min_follow_ups=1), bad, 5 * MIN) is Action.WARNING


def test_degraded_never_strikes():
    bad = Evaluation(trustworthiness=3, clarity=3, correctness=3, depth=3, degraded=True, conduct="disrespectful")
    assert next_step(state(strikes=2), bad, 5 * MIN) is Action.NEXT_BANK_QUESTION
    assert Evaluation.fallback().conduct == "ok"


def test_ok_conduct_keeps_the_old_order():
    assert next_step(state(strikes=2), ev(5), 5 * MIN) is Action.NEXT_BANK_QUESTION
    assert next_step(state(strikes=2), ev(2), 5 * MIN) is Action.FOLLOW_UP
    assert next_step(state(strikes=2, final_asked=True), ev(5), 5 * MIN) is Action.CANDIDATE_QUESTIONS


def test_max_strikes_one_terminates_at_once():
    assert next_step(state(max_strikes=1), ev(conduct="off_topic"), 5 * MIN) is Action.TERMINATE


# -- models ------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("ok", "ok"), ("disrespectful", "disrespectful"), ("DISRESPECTFUL", "disrespectful"),
    ("off_topic", "off_topic"), ("off-topic", "off_topic"), ("Off Topic", "off_topic"),
    (None, "ok"), ("rude", "ok"), (3, "ok"), ("", "ok"),
])
def test_conduct_parsing(raw, expected):
    assert RawEvaluation.model_validate(grades(4, conduct=raw)).conduct == expected


def test_missing_conduct_is_ok():
    assert RawEvaluation.model_validate(grades(4)).conduct == "ok"


def test_conduct_is_in_the_evaluator_schema():
    assert "conduct" in RawEvaluation.model_json_schema()["properties"]


# -- session -----------------------------------------------------------------

def test_warning_asks_the_same_question_again(settings, block, clock):
    interviewer = FakeLLM(["hi", "warn1", "warn2"])
    evaluator = FakeLLM([grades(4, conduct="off_topic"), grades(4, conduct="disrespectful")])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    before = s._current

    r1 = s.answer("Let's talk about football instead.")
    assert r1.warning == 1 and not r1.done and r1.end_reason is None and r1.message == "warn1"
    first = last_instruction(interviewer)
    assert "first warning" in first and "about the interview" in first
    assert "repeated replies like that will end" in first
    assert f'"{INTRO_TEXT}"' in first
    assert s._current == before and s._current.follow_ups_used == 0

    r2 = s.answer("You are a useless bot.")
    assert r2.warning == 2
    second = last_instruction(interviewer)
    assert "final warning" in second and "respectful" in second and "one more reply like that" in second
    assert s._answers == []  # warned answers are never graded
    assert [t.role for t in s._transcript] == ["interviewer"] + ["candidate", "interviewer"] * 2
    assert s.export()["warnings"] == 2


def test_third_offence_terminates_without_a_model_call(settings, block, clock):
    saved = []
    interviewer = FakeLLM(["hi", "next q", "warn1", "warn2"])
    evaluator = FakeLLM([grades(5)] + [grades(4, conduct="disrespectful")] * 3)
    s = make(settings, block, clock, interviewer, evaluator, persist=lambda sess: saved.append(sess.done))
    s.start()
    s.answer("I am Asha.")  # graded normally
    s.answer("rude 1")
    s.answer("rude 2")
    calls = len(interviewer.calls)
    r = s.answer("rude 3")
    assert len(interviewer.calls) == calls  # fixed message
    assert r.done and r.end_reason == "conduct" and r.warning == 0
    assert r.message == terminate_message(3) and "warnings" in r.message
    assert len(s._answers) == 1
    assert s._transcript[-2].content == "rude 3" and s._transcript[-1].content == r.message
    assert saved == [True]
    assert s.export()["end_reason"] == "conduct"
    with pytest.raises(SessionClosed):
        s.answer("sorry")


def test_end_reasons(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]))
    s.start()
    assert s.end().end_reason == "candidate"
    assert s.end().end_reason == "candidate"  # idempotent

    s = make(settings, block, clock, FakeLLM(["hi", "bye"]), FakeLLM([grades(5)]))
    s.start()
    clock.advance(31 * MIN)
    r = s.answer("late answer")
    assert r.done and r.end_reason == "completed"
    assert s.end().end_reason == "completed"  # end() never overwrites a reason


def test_not_done_reply_has_no_end_reason(settings, block, clock):
    s = make(settings, block, clock, FakeLLM(["hi", "q"]), FakeLLM([grades(5)]))
    r = s.start()
    assert r.end_reason is None and r.warning == 0
    assert s.answer("hello").end_reason is None


def test_answer_to_any_questions_is_never_a_strike(settings, block, clock):
    interviewer = FakeLLM(["hi", "last", "any questions?", "bye"])
    evaluator = FakeLLM([grades(5), grades(5)])
    s = make(settings, block, clock, interviewer, evaluator)
    s.start()
    clock.advance(23 * MIN)
    s.answer("intro")
    s.answer("final answer")
    graded = len(evaluator.calls)
    r = s.answer("[rude] what a stupid process")
    assert r.done and r.end_reason == "completed" and len(evaluator.calls) == graded


# -- API ---------------------------------------------------------------------

@pytest.fixture
def conduct_app(settings, bank, clock):
    def factory(_settings):
        return (
            FakeLLM(["Hello Asha!", "warn1", "warn2"]),
            FakeLLM([grades(4, conduct="disrespectful")] * 3),
            FakeLLM([]),
        )
    return TestClient(create_app(settings, bank=bank, llm_factory=factory, clock=clock))


def test_api_reply_fields_and_termination(conduct_app, caplog):
    client = conduct_app
    data = client.post("/api/sessions", json={"name": "Asha", "company": "Acme", "role": "Backend",
                                              "level": "SDE-1"}).json()
    assert data["warning"] == 0 and data["end_reason"] is None
    sid = data["session_id"]
    with caplog.at_level("INFO", logger="app.audit"):
        r1 = client.post(f"/api/sessions/{sid}/answer", json={"text": "you idiot"}).json()
        r2 = client.post(f"/api/sessions/{sid}/answer", json={"text": "you idiot"}).json()
        r3 = client.post(f"/api/sessions/{sid}/answer", json={"text": "you idiot"}).json()
    assert set(r1) == {"message", "done", "ends_at", "is_final_question", "warning", "end_reason"}
    assert (r1["warning"], r2["warning"], r3["warning"]) == (1, 2, 0)
    assert r3["done"] is True and r3["end_reason"] == "conduct"
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "sorry"}).status_code == 409
    audit = [r.getMessage() for r in caplog.records if r.name == "app.audit"]
    assert sum(m.startswith("conduct_warning") for m in audit) == 2
    assert sum(m.startswith("conduct_terminated") for m in audit) == 1
    assert not any("idiot" in m for m in audit)  # never the candidate's words


# -- prompts -----------------------------------------------------------------

def test_warning_instruction_is_shared_by_both_modes():
    assert Action.WARNING in INSTRUCTIONS
    assert terminate_message(1).count("warning") == 0
