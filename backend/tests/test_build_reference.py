import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "build_reference", Path(__file__).resolve().parent.parent / "scripts" / "build_reference.py"
)
br = importlib.util.module_from_spec(spec)
spec.loader.exec_module(br)


def test_behavioral_questions_are_kept():
    for q in [
        "Tell me about a time you disagreed with your tech lead on an architecture decision.",
        "Describe a time you had to deliver bad news to a stakeholder.",
        "How do you handle a teammate who takes review feedback personally?",
        "Give an example of when you took ownership of a failing project.",
    ]:
        assert br.is_behavioral(q), q


def test_technical_questions_are_dropped():
    for q in [
        "Explain how a hash map handles collisions.",
        "Design consistent hashing with replication factor 3.",
        "Tell me about a time you had to handle a thundering-herd problem when a cache expired. What pattern?",
        "Describe a time you had to design an idempotent webhook receiver.",
        "In your own words, what problem is dimensional modeling (star schema) trying to solve?",
    ]:
        assert not br.is_behavioral(q), q


def test_only_behavioral_source_topics_count():
    levels = {
        "SDE-1": {
            "Behavioral & Leadership Principles (STAR)": {"questions": [{"question": "Tell me about a time you failed and what you learned."}]},
            "Data Modeling (Star/Snowflake Schema)": {"questions": [{"question": "Tell me about a time you designed a star schema."}]},
            "Kafka": {"questions": [{"question": "Tell me about a time you tuned Kafka consumers."}]},
        }
    }
    found = br.behavioral_by_level(levels)
    qs = {q for comps in found.values() for c in comps.values() for q in c}
    assert qs == {"Tell me about a time you failed and what you learned."}


def test_competency_tags():
    assert br.competency_for("Tell me about a time you disagreed with your manager.", "x") == "Conflict & disagreement"
    assert br.competency_for("Describe a mistake you made in a launch.", "x") == "Failure & learning"
    assert br.competency_for("Describe a time you explained a decision to a non-technical stakeholder.", "x") == "Communication & stakeholders"
    assert br.competency_for("Tell me about something you are proud of.", "Code Review & Mentorship") == "Feedback & mentoring"
