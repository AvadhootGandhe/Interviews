"""Stand-in backend for UI/flow checks without API keys: the real app code with scripted models.

Accounts: in-memory (lost on restart). MONGODB_URI is ignored unless STANDIN_USE_MONGO=1, so a
real cluster in backend/.env is never written to. STANDIN_ACCOUNTS=off runs without accounts, like a server with no MongoDB.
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
    warning = re.search(r'this is your (\w+) warning\. In one short sentence say why: ([^.]+)\.', last)
    if warning:
        again = re.search(r'ask the current question again in fresh words: "([^"]*)"', last)
        ending = "One more reply like that will end the interview." if warning.group(1) == "final" \
            else "Repeated replies like that will end the interview."
        question = (again.group(1) if again else "") or "Tell me about yourself."
        return f"This is my {warning.group(1)} warning: {warning.group(2)}. {ending} Let's go back to it. {question}"
    if "simpler, easier version" in last:
        return "That's completely fine. Think of any similar moment, even from college or a team project. What happened there?"
    moving_on = "you'll move on" in last  # the next question gets a kind lead-in
    reply = _scripted(last)
    return f"No problem at all, let's move on. {reply}" if moving_on else reply


def _scripted(last):
    if "Do not ask any question" in last:
        return "Good question. Most weeks mix planning, building and reviews, though I can't share team specifics. Thanks so much, Asha, that's the interview. You can read your feedback now."
    if "questions for you" in last:
        return "Thanks, that's all my questions. Do you have any questions for me?"
    if "last question" in last:
        topic = re.search(r'about "([^"]+)" from their resume', last)
        if topic:
            return f"We're almost out of time, so one last question, about {topic.group(1)}. What would you do differently if you built it again?"
        return "We're almost out of time, so one last question. Tell me about a time you received tough feedback. What did you change?"
    if "based on their resume" in last:
        return "Hi Asha, I'm Alex. I'll be conducting your SDE-1 Backend Engineer interview today, based on your resume, and it takes about thirty minutes. To start, tell me a bit about yourself."
    if "about themselves" in last:
        return "Hi Asha, I'm Alex. I'll be conducting your SDE-1 Backend Engineer behavioral interview today, and it takes about thirty minutes. To start, tell me a bit about yourself."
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


def conduct_of(messages) -> str:
    """[rude] in the latest answer reads as disrespectful, [offtopic] as off topic."""
    latest = messages[-1]["content"].rsplit("LATEST ANSWER TO GRADE", 1)[-1].lower()
    return "disrespectful" if "[rude]" in latest else "off_topic" if "[offtopic]" in latest else "ok"


def evaluator(system, messages, schema):
    calls["eval"] += 1
    weak = calls["eval"] == 2
    v = 2 if weak else 4
    return {"trustworthiness": v, "clarity": 4, "correctness": v, "depth": 2 if weak else 4,
            "gaps": ["no concrete detail"] if weak else [], "weakest_pillar": "depth",
            "follow_up_angle": "what exactly did you build?",
            # The intro opens a thread, so the path map shows a branch under "About you".
            "derived_question": "Tell me more about your internship at Infosys." if calls["eval"] == 1 else None,
            "topic": "dsa", "off_topic": False, "conduct": conduct_of(messages),
            "wants_to_end": "[end]" in latest_answer(messages),
            "cannot_answer": "[idk]" in latest_answer(messages)}


def latest_answer(messages) -> str:
    """The answer being graded; [end] asks to end, [idk] can't answer."""
    return messages[-1]["content"].rsplit("LATEST ANSWER TO GRADE", 1)[-1].lower()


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
# backend/.env may point at a real cluster: use MongoDB only when asked for explicitly.
if accounts_off or os.environ.get("STANDIN_USE_MONGO") != "1":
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
