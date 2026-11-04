"""Edge cases for the no-number report and the interview path map."""
import json

import pytest

from app.interview.journey import (
    INTRO_LABEL,
    MAX_LABEL_CHARS,
    JourneyBuilder,
    clean_label,
    fallback_label,
    threads,
)
from app.interview.models import PILLARS, EvaluatedAnswer, Evaluation, RawEvaluation
from app.interview.report import Reporter, has_violation, pillar_facts
from app.llm import FakeLLM, LLMError

from conftest import grades


def answer(value=4, text="my answer", **kw) -> EvaluatedAnswer:
    ev = Evaluation.from_raw(RawEvaluation.model_validate(grades(value, **kw)))
    return EvaluatedAnswer(root_question="Q", asked="Q", source="bank", topic="teamwork", answer=text, evaluation=ev)


def good_draft(topics=("Quantifying the result",)):
    return {
        "pillars": {p: {"lacked": False, "reason": "You gave a clear example."} for p in PILLARS},
        "topics_to_improve": list(topics),
    }


# -- has_violation ---------------------------------------------------------

@pytest.mark.parametrize("text", [
    "You got 3", "Overall fine", "A strong hire", "no-hire", "No hire", "Your score was low",
    "ratings", "fifty percent", "percentage", "SCORES", "٣ answers",  # Arabic-Indic digit
])
def test_violations_detected(text):
    assert has_violation(text)


@pytest.mark.parametrize("text", [
    "You explained hiring a teammate.", "Underscored the point.", "Overalls are clothes.",
    "Your story was clear.", "",
])
def test_words_that_only_contain_forbidden_parts_are_fine(text):
    assert not has_violation(text)


# -- pillar facts ---------------------------------------------------------

def test_facts_boundary_mean_exactly_threshold_is_not_lacking():
    facts = pillar_facts([answer(3), answer(4)], 3.5)  # mean 3.5, min 3
    assert facts == {p: False for p in PILLARS}


def test_single_grade_of_two_lacks_even_with_high_mean():
    facts = pillar_facts([answer(5), answer(5), answer(5, clarity=2)], 3.5)
    assert facts["clarity"] and not facts["depth"]


def test_facts_ignore_degraded_answers():
    deg = EvaluatedAnswer(root_question="Q", asked="Q", source="bank", topic="x", answer="a",
                          evaluation=Evaluation(trustworthiness=1, clarity=1, correctness=1, depth=1, degraded=True))
    assert pillar_facts([answer(5), deg], 3.5) == {p: False for p in PILLARS}
    assert pillar_facts([deg], 3.5) == {p: False for p in PILLARS}


# -- reporter --------------------------------------------------------------

def test_clean_draft_makes_exactly_one_call():
    llm = FakeLLM([good_draft()])
    Reporter(llm).build([answer(5)])
    assert len(llm.calls) == 1


def test_bad_topic_alone_triggers_regeneration():
    llm = FakeLLM([good_draft(topics=["Top 3 skills"]), good_draft()])
    rep = Reporter(llm).build([answer(5)])
    assert len(llm.calls) == 2 and "topics_to_improve[0]" in llm.calls[1]["messages"][-1]["content"]
    assert rep.topics_to_improve == ["Quantifying the result"]


def test_regeneration_happens_at_most_once():
    bad = good_draft(topics=["Score 5"])
    bad["pillars"]["depth"]["reason"] = "You scored 1."
    llm = FakeLLM([bad, bad])
    rep = Reporter(llm).build([answer(5)])
    assert len(llm.calls) == 2
    assert rep.pillars["depth"].reason == "This held up well." and rep.topics_to_improve == []


def test_all_sentences_stripped_falls_back_to_fact_based_text():
    bad = good_draft()
    for p in PILLARS:
        bad["pillars"][p]["reason"] = "You got 2. Overall weak."
    rep = Reporter(FakeLLM([bad, bad])).build([answer(1)])
    assert all(p.lacked and p.reason == "This area needs more work." for p in rep.pillars.values())


def test_unparseable_report_twice_still_gives_a_full_report():
    rep = Reporter(FakeLLM(["not json", "still not"])).build([answer(2)])
    assert set(rep.pillars) == set(PILLARS) and rep.topics_to_improve == []
    assert all(p.lacked and p.reason for p in rep.pillars.values())


@pytest.mark.parametrize("draft", [
    {}, {"pillars": None}, {"pillars": []}, {"pillars": {"depth": "text"}},
    {"pillars": {"depth": {"reason": 5}}}, {"pillars": {p: {} for p in PILLARS}},
])
def test_malformed_pillars_fall_back_per_pillar(draft):
    rep = Reporter(FakeLLM([draft])).build([answer(5)])
    assert all(p.reason == "This held up well." and not p.lacked for p in rep.pillars.values())


def test_non_string_and_blank_topics_are_dropped():
    rep = Reporter(FakeLLM([good_draft(topics=["  Owning your part  ", "", "  ", 7, None, {"a": 1}])])).build([answer(5)])
    assert rep.topics_to_improve == ["Owning your part"]


@pytest.mark.xfail(strict=True, reason="BUG: report.py iterates a string topics_to_improve letter by letter")
def test_string_topics_are_not_split_into_letters():
    draft = good_draft()
    draft["topics_to_improve"] = "Owning your part"
    rep = Reporter(FakeLLM([draft])).build([answer(5)])
    assert all(len(t) > 1 for t in rep.topics_to_improve)


def test_extra_pillars_from_model_are_ignored():
    draft = good_draft()
    draft["pillars"]["confidence"] = {"lacked": True, "reason": "Extra."}
    rep = Reporter(FakeLLM([draft])).build([answer(5)])
    assert set(rep.pillars) == set(PILLARS)


def test_long_answers_are_excerpted_and_few_answers_noted():
    llm = FakeLLM([good_draft()])
    Reporter(llm).build([answer(5, text="word " * 500)])
    prompt = llm.calls[0]["messages"][0]["content"]
    assert prompt.startswith("Only a few answers")
    data = json.loads(prompt.split("\n\n", 1)[1])
    assert len(data["answers"][0]["answer_excerpt"]) == 350
    assert not any(ch.isdigit() for ch in json.dumps(data["answers"][0]["levels"]))  # levels are words


def test_three_answers_have_no_thin_evidence_note():
    llm = FakeLLM([good_draft()])
    Reporter(llm).build([answer(5)] * 3)
    assert not llm.calls[0]["messages"][0]["content"].startswith("Only a few")


def test_resume_mode_report_prompt_allows_technical_topics():
    r = Reporter(FakeLLM([]), mode="resume", level_title="SDE-2")
    b = Reporter(FakeLLM([]), level_title="SDE-2")
    assert "resume deep-dive mock interview" in r._system and "Never technical topics." not in r._system
    assert "Never technical topics." in b._system and "SDE-2 behavioral" in b._system


def test_reporter_provider_failure_propagates():
    with pytest.raises(LLMError):
        Reporter(FakeLLM([LLMError("down")])).build([answer(5)])


# -- journey ---------------------------------------------------------------

def ans(root, parent=None, topic="teamwork", question="Q", text="A"):
    return EvaluatedAnswer(root_question=question, asked=question, source="bank", topic=topic, answer=text,
                           evaluation=Evaluation(trustworthiness=4, clarity=4, correctness=4, depth=4),
                           root_id=root, parent_id=parent)


def test_deep_derived_chain_keeps_every_parent_link():
    chain = [ans("intro", topic="introduction")] + [ans(f"d{i}", parent="intro" if i == 0 else f"d{i-1}") for i in range(5)]
    ts = threads(chain)
    assert [t.parent for t in ts] == [None, "intro", "d0", "d1", "d2", "d3"]


def test_answers_without_root_id_become_separate_threads():
    ts = threads([ans(""), ans(""), ans("")])
    assert [t.id for t in ts] == ["answer-0", "answer-1", "answer-2"]


def test_follow_up_returning_to_an_earlier_thread_merges_into_it():
    ts = threads([ans("a"), ans("b"), ans("a", text="later")])
    assert [t.id for t in ts] == ["a", "b"] and ts[0].answers == ["A", "later"]


def test_empty_answers_make_no_model_call():
    llm = FakeLLM([])
    assert JourneyBuilder(llm).build([]).nodes == [] and llm.calls == []


def test_intro_only_makes_no_model_call():
    llm = FakeLLM([])
    nodes = JourneyBuilder(llm).build([ans("intro", topic="introduction")]).nodes
    assert [n.label for n in nodes] == [INTRO_LABEL] and llm.calls == []


@pytest.mark.parametrize("reply", [
    RuntimeError("boom"), LLMError("down"), "```json\n{oops}```", "[]", {"labels": None},
    {"labels": ["a", "b"]}, {"nope": {}},
])
def test_any_labelling_failure_falls_back(reply):
    nodes = JourneyBuilder(FakeLLM([reply])).build([ans("b1", topic="conflict-resolution")]).nodes
    assert nodes[0].label == "Conflict resolution"


def test_lazy_factory_failure_falls_back():
    def broken():
        raise RuntimeError("no key")

    nodes = JourneyBuilder(broken).build([ans("b1", topic="ownership")]).nodes
    assert nodes[0].label == "Ownership"


def test_non_string_label_values_are_coerced():
    nodes = JourneyBuilder(FakeLLM([{"labels": {"b1": 42}}])).build([ans("b1")]).nodes
    assert nodes[0].label == "42"


@pytest.mark.parametrize("label", ["Great teamwork", "WEAK story", "Needs to improve", "...", "   "])
def test_judging_or_empty_labels_fall_back(label):
    nodes = JourneyBuilder(FakeLLM([{"labels": {"b1": label}}])).build([ans("b1", topic="teamwork")]).nodes
    assert nodes[0].label == "Teamwork"


def test_model_cannot_rename_the_intro():
    nodes = JourneyBuilder(FakeLLM([{"labels": {"intro": "My life story", "b1": "X"}}])).build(
        [ans("intro", topic="introduction"), ans("b1")]).nodes
    assert nodes[0].label == INTRO_LABEL


def test_fallback_label_for_general_topic_uses_the_question():
    t = threads([ans("d1", topic="general", question="How did the PM react to that?")])[0]
    assert fallback_label(t) == "How did the PM react to that"
    assert fallback_label(threads([ans("d2", topic="general", question="   ")])[0]) == "Conversation"


def test_clean_label_edges():
    assert clean_label("") == ""
    assert clean_label("?!.") == ""
    assert clean_label("x" * 50) == "X" + "x" * (MAX_LABEL_CHARS - 1)  # no space: hard cut
    cut = clean_label("Payments and & billing service, the long rewrite")
    assert len(cut) <= MAX_LABEL_CHARS and not cut.endswith(("&", ",", " "))
    assert clean_label("ünicode start") == "Ünicode start"
