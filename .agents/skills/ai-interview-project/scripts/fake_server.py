"""Stand-in backend for UI/flow checks without API keys: the real app code with scripted models.

Accounts: with MONGODB_URI set it uses that MongoDB; otherwise in-memory accounts (lost on
restart). STANDIN_ACCOUNTS=off runs without accounts, like a server with no MongoDB.
"""
import os, re, sys, tempfile, time
from pathlib import Path

# repo/.agents/skills/ai-interview-project/scripts/ -> repo/backend
sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))
from app.config import Settings
from app.db import memory_repos
from app.llm import FakeLLM
from app.main import create_app
from app.question_bank import QuestionBank

offset = {"s": 0.0}
calls = {"eval": 0}


def clock():
    return time.time() + offset["s"]


def interviewer(system, messages, schema):
    time.sleep(1.5)
    last = messages[-1]["content"]
    if "Do not ask any question" in last:
        return "Good question. Most weeks mix planning, building and reviews, though I can't share team specifics. Thanks so much, Asha, that's the interview. You can read your feedback now."
    if "questions for you" in last:
        return "Thanks, that's all my questions. Do you have any questions for me?"
    if "last question" in last:
        topic = re.search(r'about "([^"]+)" from their resume', last)
        if topic:
            return f"We're almost out of time, so one last question, about {topic.group(1)}. What would you do differently if you built it again?"
        return "We're almost out of time, so one last question. Tell me about a time you received tough feedback. What did you change?"
    if "gone through their resume" in last:
        return "Hi Asha, I'm Alex, a senior backend engineer at Google. I've gone through your resume and I'll be going through your experience and projects today. It should take about thirty minutes. To start, tell me a bit about yourself."
    if "about themselves" in last:
        return "Hi Asha, I'm Alex, a senior backend engineer at Google. I'll be conducting your SDE-1 Backend behavioral interview today, about real situations from your experience. It should take about thirty minutes. To start, tell me a bit about yourself."
    item = re.search(r'next item on their resume: "([^"]+)"', last)
    if item:
        angle = "what you built and one key decision you made" if "technical angle" in last else "your own role and the impact"
        return f"Let's talk about {item.group(1).strip()}. Walk me through {angle}."
    derived = re.search(r'deserves a follow-on\. Ask this, phrased naturally and kept behavioral: "([^"]+)"', last)
    if derived:
        return derived.group(1)
    if "Probe their last answer" in last:
        return "That's helpful. What was your part specifically, and how did it turn out in the end?"
    return "Thanks for sharing that. Tell me about a time you disagreed with a teammate. How did you handle it?"


def resume_parser(system, messages, schema):
    """Stand-in for the resume-reading model: a fixed, realistic resume."""
    return {
        "headline": "Backend engineer, 2 years, payments",
        "skills": ["Python", "PostgreSQL", "Kubernetes", "React", "Node.js", "Redis"],
        "items": [
            {"kind": "experience", "title": "Backend Engineer", "organization": "Acme Payments", "period": "2022 - 2024",
             "summary": "Payments backend.", "bullets": ["Built a reconciliation service in Python and PostgreSQL",
                                                         "Moved cron jobs to Kubernetes"],
             "technologies": ["Python", "PostgreSQL", "Kubernetes"]},
            {"kind": "project", "title": "Placement Portal", "organization": "College", "period": "2021",
             "bullets": ["Jobs page with Redis caching"], "technologies": ["React", "Node.js", "Redis"]},
            {"kind": "leadership", "title": "Coding club lead", "organization": "College", "period": "2020 - 2021",
             "bullets": ["Weekly sessions for 40 students"], "technologies": []},
            {"kind": "education", "title": "B.Tech Computer Science", "organization": "State University", "period": "2018 - 2022",
             "bullets": [], "technologies": []},
        ],
    }


def evaluator(system, messages, schema):
    calls["eval"] += 1
    weak = calls["eval"] == 2
    v = 2 if weak else 4
    return {"trustworthiness": v, "clarity": 4, "correctness": v, "depth": 2 if weak else 4,
            "gaps": ["no concrete detail"] if weak else [], "weakest_pillar": "depth",
            "follow_up_angle": "what exactly did you build?",
            # The intro opens a thread, so the path map shows a branch under "About you".
            "derived_question": "Tell me more about your internship at Infosys." if calls["eval"] == 1 else None,
            "topic": "dsa", "off_topic": False}


def report(system, messages, schema):
    return {
        "pillars": {
            "trustworthiness": {"lacked": True, "reason": "When you described your project you said 'we' throughout and couldn't say which part you built yourself."},
            "clarity": {"lacked": False, "reason": "Your answers stayed on the question."},
            "correctness": {"lacked": False, "reason": "Your array and linked list comparison was accurate."},
            "depth": {"lacked": True, "reason": "You named your approach but never explained the trade-offs you weighed against alternatives."},
        },
        "topics_to_improve": ["Time complexity of common operations", "Explaining trade-offs", "Owning your part in team projects"],
    }


PATH_LABELS = ["Internship at Infosys", "Disagreement with a teammate", "Owning a deadline", "Tough feedback", "Team project"]


def journey(system, messages, schema):
    """Names each step of the path map, in order."""
    ids = re.findall(r"## Step (\S+)", messages[0]["content"])
    return {"labels": {sid: PATH_LABELS[i % len(PATH_LABELS)] for i, sid in enumerate(ids)}}


settings = Settings(interviewer_model="fake/model", sessions_dir=Path(tempfile.gettempdir()) / "ai-interview-sessions")
bank = QuestionBank.from_file(settings.reference_file, settings.behavioral_bank_file)
accounts_off = os.environ.get("STANDIN_ACCOUNTS", "").lower() == "off"
if accounts_off:
    settings.mongodb_uri = None
repos = None if settings.mongodb_uri or accounts_off else memory_repos()  # None: create_app connects or goes without
app = create_app(
    settings, bank=bank, clock=clock, repos=repos,
    llm_factory=lambda s: (FakeLLM([interviewer] * 100), FakeLLM([evaluator] * 100), FakeLLM([report] * 5)),
    resume_llm=FakeLLM([resume_parser] * 1000),
    journey_llm=FakeLLM([journey] * 1000),
)


@app.post("/api/_debug/advance")
def advance(minutes: float):
    offset["s"] += minutes * 60
    return {"offset_seconds": offset["s"]}
