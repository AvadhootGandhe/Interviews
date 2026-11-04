from app.interview.journey import INTRO_LABEL, MAX_LABEL_CHARS, JourneyBuilder, clean_label, threads
from app.interview.models import EvaluatedAnswer, Evaluation
from app.llm import FakeLLM, LLMError

from test_session import make
from conftest import grades


def ans(root, parent=None, source="bank", topic="teamwork", question="Q", answer="A"):
    return EvaluatedAnswer(
        root_question=question, asked=question, source=source, topic=topic, answer=answer,
        evaluation=Evaluation(trustworthiness=4, clarity=4, correctness=4, depth=4),
        root_id=root, parent_id=parent,
    )


SAMPLE = [
    ans("intro", source="intro", topic="introduction", question="Tell me about yourself."),
    ans("d1", parent="intro", source="derived", topic="general", question="Tell me about the internship."),
    ans("d1", parent="intro", source="follow_up", topic="general", question="Tell me about the internship."),  # follow-up merges
    ans("b1", topic="conflict", question="A time you disagreed?"),
    ans("d2", parent="b1", source="derived", question="How did the PM react?"),
]


def test_threads_merge_follow_ups_and_keep_branches():
    ts = threads(SAMPLE)
    assert [(t.id, t.parent) for t in ts] == [("intro", None), ("d1", "intro"), ("b1", None), ("d2", "b1")]
    assert len(ts[1].answers) == 2


def test_parent_that_never_appeared_becomes_a_new_branch():
    assert threads([ans("x", parent="missing")])[0].parent is None


def test_labels_come_from_the_model_and_intro_is_fixed():
    llm = FakeLLM([{"labels": {"d1": "Internship at Infosys", "b1": "Disagreement with PM.", "d2": "PM's reaction", "intro": "x"}}])
    nodes = JourneyBuilder(llm).build(SAMPLE).nodes
    assert [n.label for n in nodes] == [INTRO_LABEL, "Internship at Infosys", "Disagreement with PM", "PM's reaction"]
    assert [n.parent for n in nodes] == [None, "intro", None, "b1"]
    prompt = llm.calls[0]["messages"][0]["content"]
    assert "Step d1" in prompt and "Step intro" not in prompt


def test_model_failure_or_bad_labels_fall_back_to_topic_names():
    for reply in (LLMError("down"), "not json", {"labels": "nope"}, {"labels": {"d1": "Weak answer", "b1": ""}}):
        nodes = JourneyBuilder(FakeLLM([reply])).build(SAMPLE).nodes
        assert nodes[0].label == INTRO_LABEL
        assert nodes[2].label == "Conflict"  # topic name
        assert nodes[1].label == "Tell me about the internship"  # general topic: the question
    assert JourneyBuilder(None).build(SAMPLE).nodes[2].label == "Conflict"


def test_lazy_model_is_only_made_when_needed():
    made = []
    builder = JourneyBuilder(lambda: made.append(1) or FakeLLM([{"labels": {}}]))
    assert made == []
    builder.build(SAMPLE)
    assert made == [1]


def test_clean_label_is_short_and_tidy():
    long = clean_label("a really very long label about the payments service rewrite project")
    assert len(long) <= MAX_LABEL_CHARS and not long.endswith(" ") and long[0] == "A"
    assert clean_label('  "team   lead role!" ') == "Team   lead role".replace("   ", " ")


def test_session_records_threads_and_caches_the_journey(settings, block, clock):
    evaluator = FakeLLM([grades(5, derived_question="Tell me about that internship."), grades(5), grades(5)])
    labels = FakeLLM([{"labels": {}}])
    s = make(settings, block, clock, FakeLLM([f"m{i}" for i in range(6)]), evaluator)
    s._journey_builder = JourneyBuilder(labels)
    s.start()
    s.answer("I studied CS and interned at Infosys.")  # intro -> derived question
    s.answer("I built a dashboard there.")  # strong derived answer -> next main question
    clock.advance(31 * 60)
    s.answer("My part was the API.")  # time is up -> close
    assert s.done

    answers = s.export()["answers"]
    assert [(a["source"], a["parent_id"]) for a in answers] == [
        ("intro", None), ("derived", "intro"), ("bank", None),
    ]
    assert len({a["root_id"] for a in answers}) == 3

    journey = s.journey()
    assert [(n.label, n.parent) for n in journey.nodes][:2] == [
        (INTRO_LABEL, None), ("Tell me about that internship", "intro"),
    ]
    assert journey.nodes[2].parent is None and journey.nodes[2].label  # a new branch, named by topic
    assert s.journey() is journey and len(labels.calls) == 1  # cached
    assert s.export()["journey"]["nodes"][0]["label"] == INTRO_LABEL


def test_journey_before_done_is_refused(settings, block, clock):
    import pytest
    from app.interview.session import SessionNotDone

    s = make(settings, block, clock, FakeLLM(["hi"]), FakeLLM([]))
    s.start()
    with pytest.raises(SessionNotDone):
        s.journey()
