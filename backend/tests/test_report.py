import json

from app.interview.models import EvaluatedAnswer, Evaluation, RawEvaluation
from app.interview.report import Reporter, has_violation, pillar_facts
from app.llm import FakeLLM

from conftest import grades


def answer(value=4, **kw) -> EvaluatedAnswer:
    ev = Evaluation.from_raw(RawEvaluation.model_validate(grades(value, **kw)))
    return EvaluatedAnswer(
        root_question="Q", asked="Q", source="bank", topic="dsa", answer="my answer", evaluation=ev
    )


def draft(**overrides):
    d = {
        "pillars": {
            "trustworthiness": {"lacked": False, "reason": "Your examples sounded first-hand."},
            "clarity": {"lacked": False, "reason": "You stayed on point."},
            "correctness": {"lacked": True, "reason": "Your hash map explanation skipped collisions."},
            "depth": {"lacked": True, "reason": "You never discussed trade-offs."},
        },
        "topics_to_improve": ["Hash map collisions", "Trade-off reasoning"],
    }
    d.update(overrides)
    return d


def test_pillar_facts_use_mean_and_single_very_weak_answer():
    answers = [answer(5), answer(5, depth=2)]
    facts = pillar_facts(answers, 3.5)
    assert facts == {"trustworthiness": False, "clarity": False, "correctness": False, "depth": True}


def test_facts_override_the_models_lacked_flags():
    llm = FakeLLM([draft()])
    rep = Reporter(llm).build([answer(5), answer(5)])  # nothing actually lacked
    assert all(not p.lacked for p in rep.pillars.values())


def test_digits_trigger_one_regeneration():
    bad = draft()
    bad["pillars"]["depth"]["reason"] = "You scored 2 out of 5 on depth."
    llm = FakeLLM([bad, draft()])
    rep = Reporter(llm).build([answer(2), answer(2)])
    assert len(llm.calls) == 2
    assert "pillars.depth.reason" in llm.calls[1]["messages"][-1]["content"]
    assert rep.pillars["depth"].reason == "You never discussed trade-offs."


def test_still_bad_after_retry_is_stripped():
    bad = draft()
    bad["pillars"]["depth"]["reason"] = "You scored 2 out of 5. You skipped trade-offs."
    bad["pillars"]["clarity"]["reason"] = "Overall you did fine."
    bad["topics_to_improve"] = ["Top 10 topics", "Hash maps"]
    llm = FakeLLM([bad, bad])
    rep = Reporter(llm).build([answer(2), answer(2)])
    assert rep.pillars["depth"].reason == "You skipped trade-offs."
    assert rep.pillars["clarity"].reason == "This held up well." or rep.pillars["clarity"].lacked
    assert rep.topics_to_improve == ["Hash maps"]
    blob = json.dumps(rep.model_dump())
    assert not has_violation(blob.replace('"', ""))


def test_no_numbers_anywhere_in_the_final_report():
    rep = Reporter(FakeLLM([draft()])).build([answer(2), answer(3)])
    assert not has_violation(json.dumps(rep.model_dump()))


def test_no_valid_answers_makes_a_report_without_calling_the_model():
    llm = FakeLLM([])
    rep = Reporter(llm).build([])
    assert llm.calls == []
    assert all("enough answers" in p.reason and p.judged is False for p in rep.pillars.values())
    assert rep.topics_to_improve == []


def test_degraded_answers_are_ignored():
    llm = FakeLLM([])
    degraded = EvaluatedAnswer(
        root_question="Q", asked="Q", source="bank", topic="x", answer="a",
        evaluation=Evaluation.fallback(),
    )
    rep = Reporter(llm).build([degraded])
    assert llm.calls == []
    assert all(not p.lacked for p in rep.pillars.values())


def test_topics_are_capped_at_six():
    rep = Reporter(FakeLLM([draft(topics_to_improve=[f"Topic {c}" for c in "abcdefgh"])])).build(
        [answer(2), answer(2)]
    )
    assert len(rep.topics_to_improve) == 6
