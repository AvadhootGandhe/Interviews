"""Candidate profile: rendering, validation, and how it reaches Alex and the evaluator."""
import dataclasses

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.interview.evaluator import Evaluator
from app.interview.interviewer import Interviewer
from app.interview.profile import CandidateProfile, profile_text
from app.llm import FakeLLM
from app.main import create_app
from app.resume.plan import TechnicalReference

from conftest import grades
from pdf_util import RESUME_LINES, make_pdf

STUDENT = {
    "kind": "student", "name": "Asha", "degree": "B.Tech / B.E.", "major": "Computer Science", "year": "final",
    "internships": "one", "internship_note": "payments team at Acme", "interests": ["Backend", "Data"],
    "goal": "full_time",
}
PRO = {
    "kind": "professional", "current_role": "Backend Engineer", "experience": "3_5", "company": "Acme",
    "skills": ["Java", "AWS", "SQL"], "led": "projects", "target_role": "Senior Backend Engineer",
}


def text(data: dict) -> str:
    return profile_text(CandidateProfile(**data))


# ---------- rendering ----------

def test_student_full():
    assert text(STUDENT) == (
        "Final-year B.Tech / B.E. (Computer Science) student.\n"
        "One internship (payments team at Acme).\n"
        "Interested in Backend and Data, preparing for a first full-time job."
    )


def test_professional_full():
    assert text(PRO) == (
        "Working professional, currently Backend Engineer at Acme, 3-5 years of experience.\n"
        "Main skills: Java, AWS and SQL.\n"
        "Has led projects, aiming for Senior Backend Engineer."
    )


@pytest.mark.parametrize("data, expected", [
    ({"kind": "student"}, "Student."),
    ({"kind": "professional"}, "Working professional."),
    ({"kind": "student", "year": "graduated", "degree": "MCA"}, "Recent MCA graduate."),
    ({"kind": "student", "year": "graduated"}, "Recent graduate."),
    ({"kind": "student", "major": "Physics"}, "Physics student."),
    ({"kind": "student", "year": "2"}, "Second-year student."),
    ({"kind": "student", "internships": "none", "internship_note": "ignored"}, "Student.\nNo internships yet."),
    ({"kind": "student", "goal": "both"}, "Student.\nPreparing for an internship or a first full-time job."),
    ({"kind": "professional", "target_role": "SRE"}, "Working professional.\nAiming for SRE."),
    ({"kind": "professional", "skills": ["Go"]}, "Working professional.\nMain skills: Go."),
])
def test_partial_profiles(data, expected):
    assert text(data) == expected


def test_none_is_empty():
    assert profile_text(None) == ""


def test_text_is_at_most_four_lines_and_has_no_digit_grades():
    out = text(STUDENT)
    assert len(out.splitlines()) <= 4
    assert "cgpa" not in out.lower()


def test_whitespace_is_trimmed():
    assert text({"kind": "professional", "current_role": "  SRE  "}) == "Working professional, currently SRE."


# ---------- validation ----------

@pytest.mark.parametrize("bad", [
    {},  # kind is required
    {"kind": "teacher"},
    {"kind": "student", "cgpa": "9.1"},  # grades are never accepted
    {"kind": "student", "year": "5"},
    {"kind": "student", "major": "x" * 81},
    {"kind": "student", "internship_note": "x" * 201},
    {"kind": "student", "interests": ["a"] * 6},
    {"kind": "professional", "skills": ["a"] * 9},
    {"kind": "professional", "skills": ["x" * 81]},
    {"kind": "professional", "skills": ["  "]},
    {"kind": "professional", "experience": "10"},
    {"kind": "professional", "led": "maybe"},
])
def test_invalid_profiles_are_rejected(bad):
    with pytest.raises(ValidationError):
        CandidateProfile(**bad)


def test_limits_are_inclusive():
    CandidateProfile(kind="student", major="x" * 80, internship_note="y" * 200, interests=["a"] * 5)
    CandidateProfile(kind="professional", skills=["s"] * 8)


# ---------- prompts ----------

def prompts(block):
    return Interviewer(FakeLLM([]), "Asha", block)._system, Evaluator(FakeLLM([]), block)._system


def test_no_profile_prompts_are_unchanged(block):
    assert prompts(block) == prompts(dataclasses.replace(block, profile=""))
    iv, ev = prompts(block)
    assert "CANDIDATE BACKGROUND" not in iv and "CANDIDATE BACKGROUND" not in ev


def test_profile_reaches_both_prompts_and_keeps_behavioral_rules(block):
    background = text(STUDENT)
    plain_iv, plain_ev = prompts(block)
    iv, ev = prompts(dataclasses.replace(block, profile=background))
    assert iv.startswith(plain_iv) and ev.startswith(plain_ev)  # appended, nothing else changed
    for system in (iv, ev):
        assert "CANDIDATE BACKGROUND" in system and background in system
    assert "NEVER ask technical" in iv
    assert "never ask technical questions because of the skills" in iv
    assert "grades" in iv
    assert "four pillars only" in ev


def test_profile_braces_do_not_break_formatting(block):
    iv, _ = prompts(dataclasses.replace(block, profile="Likes {curly} braces"))
    assert "Likes {curly} braces" in iv


# ---------- HTTP ----------

PARSED = {
    "headline": "Backend engineer", "skills": ["Python"],
    "items": [{"kind": "project", "title": "Placement Portal", "bullets": ["Redis caching"], "technologies": ["Redis"]}],
}


@pytest.fixture
def made(settings, bank, clock):
    scripts: dict = {}

    def factory(_settings):
        scripts["interviewer"] = FakeLLM([f"line {i}" for i in range(6)])
        scripts["evaluator"] = FakeLLM([grades(5)] * 6)
        scripts["report"] = FakeLLM([])
        return scripts["interviewer"], scripts["evaluator"], scripts["report"]

    tech = TechnicalReference({"topics": {}, "projects": []})
    app = create_app(settings, bank=bank, llm_factory=factory, clock=clock, resume_llm=FakeLLM([PARSED] * 3), tech=tech)
    return TestClient(app), scripts


BASE = {"name": "Asha", "company": "Acme", "role": "Backend", "level": "SDE-1"}


def test_start_with_profile(made):
    client, scripts = made
    r = client.post("/api/sessions", json={**BASE, "profile": STUDENT})
    assert r.status_code == 200
    system = scripts["interviewer"].calls[0]["system"]
    assert "Final-year B.Tech / B.E. (Computer Science) student." in system
    assert "never ask technical questions because of the skills" in system


def test_start_without_profile_has_no_background(made):
    client, scripts = made
    assert client.post("/api/sessions", json=BASE).status_code == 200
    assert client.post("/api/sessions", json={**BASE, "profile": None}).status_code == 200
    assert "CANDIDATE BACKGROUND" not in scripts["interviewer"].calls[0]["system"]


def test_name_comes_from_request_not_profile(made):
    client, scripts = made
    client.post("/api/sessions", json={**BASE, "profile": {**STUDENT, "name": "Someone Else"}})
    system = scripts["interviewer"].calls[0]["system"]
    before = system.split("CANDIDATE BACKGROUND")[0]
    assert "Asha" in before and "Someone Else" not in before


@pytest.mark.parametrize("profile", [
    {**STUDENT, "cgpa": "9.2"},
    {"kind": "student", "interests": ["a"] * 6},
    {"degree": "BCA"},
    "a plain string",
])
def test_bad_profile_is_422(made, profile):
    client, scripts = made
    assert client.post("/api/sessions", json={**BASE, "profile": profile}).status_code == 422
    assert "interviewer" not in scripts  # nothing started


def test_resume_mode_with_profile(made):
    client, scripts = made
    up = client.post("/api/resume", files={"file": ("cv.pdf", make_pdf(RESUME_LINES), "application/pdf")}).json()
    r = client.post("/api/sessions", json={
        **BASE, "mode": "resume", "resume_id": up["resume_id"],
        "item_ids": [up["resume"]["items"][0]["id"]], "profile": PRO,
    })
    assert r.status_code == 200
    system = scripts["interviewer"].calls[0]["system"]
    assert "RESUME DEEP-DIVE" in system and "Main skills: Java, AWS and SQL." in system
    assert "because of the skills" not in system  # the behavioral-only rule is not added in Resume mode
    sid = r.json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/answer", json={"text": "I am Asha, a backend engineer."}).status_code == 200
    assert "four pillars only" in scripts["evaluator"].calls[0]["system"]
