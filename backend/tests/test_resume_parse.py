import pytest

from app.llm import FakeLLM
from app.resume.parse import MAX_BULLETS, MAX_ITEMS, ResumeParseError, ResumeParser


def raw(**over):
    data = {
        "headline": "Backend engineer, 2 years",
        "skills": ["Python", " PostgreSQL ", ""],
        "items": [
            {"kind": "experience", "title": "Backend Engineer", "organization": "Acme", "period": "2022 - 2024",
             "summary": "Payments backend.", "bullets": ["Built reconciliation"], "technologies": ["Python", "PostgreSQL"]},
            {"kind": "project", "title": "Placement Portal", "bullets": [], "technologies": ["React"]},
            {"kind": "leadership", "title": "", "bullets": []},
        ],
    }
    data.update(over)
    return data


def test_parses_items_with_ids_and_cleans_lists():
    llm = FakeLLM([raw()])
    resume = ResumeParser(llm).parse("text")
    assert [i.title for i in resume.items] == ["Backend Engineer", "Placement Portal"]  # empty title dropped
    assert len({i.id for i in resume.items}) == 2
    assert resume.skills == ["Python", "PostgreSQL"]
    assert resume.item(resume.items[0].id).organization == "Acme"
    assert "RESUME (sectioned by a parser)" in llm.calls[0]["messages"][0]["content"]


def test_caps_bullets_and_items():
    many = [{"kind": "project", "title": f"P{i}", "bullets": [f"b{j}" for j in range(12)]} for i in range(30)]
    resume = ResumeParser(FakeLLM([raw(items=many)])).parse("text")
    assert len(resume.items) == MAX_ITEMS and all(len(i.bullets) == MAX_BULLETS for i in resume.items)


def test_bad_output_twice_raises_and_empty_resume_raises():
    with pytest.raises(ResumeParseError):
        ResumeParser(FakeLLM(["not json", {"items": "nope"}])).parse("text")
    with pytest.raises(ResumeParseError):
        ResumeParser(FakeLLM([raw(items=[])])).parse("text")


def test_retries_once_then_succeeds():
    resume = ResumeParser(FakeLLM(["garbage", raw()])).parse("text")
    assert len(resume.items) == 2


def test_model_gets_python_sections_and_python_skills_are_kept():
    text = "Asha Rao\nEXPERIENCE\nSDE-1, Acme 2022 - 2024\n• Built a ledger\nSKILLS: Go, Kafka"
    llm = FakeLLM([raw(skills=["Python", "go"])])
    resume = ResumeParser(llm).parse(text)
    sent = llm.calls[0]["messages"][0]["content"]
    assert "[SECTION: EXPERIENCE | kind hint: experience]" in sent and "- Built a ledger" in sent
    assert resume.skills == ["Go", "Kafka", "Python"]  # parser's first, model's extras, no duplicates
