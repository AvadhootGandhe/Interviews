from app.question_bank import QuestionBank
from app.resume.parse import Resume, ResumeItem
from app.resume.plan import TechnicalReference, build_resume_block, item_label, opening_angle

TECH = TechnicalReference({
    "topics": {
        "PostgreSQL": {"aliases": ["postgresql"], "questions": [["PG q1", 15], ["PG senior q", 8]]},
        "Kubernetes": {"aliases": ["kubernetes"], "questions": [["K8s q1", 15]]},
        "React": {"aliases": ["react"], "questions": [["React q1", 15]]},
        "Node.js": {"aliases": ["node.js"], "questions": [["Node q1", 15]]},
        "AWS": {"aliases": ["aws"], "questions": [["AWS q1", 15]]},
        "GCP": {"aliases": ["gcp"], "questions": [["GCP q1", 15]]},
        "Go": {"aliases": ["go"], "questions": [["Go q1", 15]]},
    },
    "projects": [["How does your project work end to end?", 15]],
})
BANK = QuestionBank({}, {"Leadership & influence": [["Bank: led a group?", 15]], "Ownership & impact": [["Bank: owned something?", 15]]})


def item(kind, title, tech=(), **kw):
    return ResumeItem(id=title.lower().replace(" ", "-"), kind=kind, title=title, technologies=list(tech), **kw)


RESUME = Resume(
    headline="Backend engineer",
    skills=["Python", "Postgres", "Kubernetes", "React"],
    items=[
        item("experience", "Backend Engineer", ["Postgres"], organization="Acme", period="2022 - 2024",
             bullets=["Moved cron jobs to Kubernetes"]),
        item("project", "Placement Portal", ["React.js", "Node"]),
        item("leadership", "Coding Club Lead"),
        item("education", "B.Tech Computer Science"),
    ],
)


def test_skill_matching_handles_common_spellings():
    assert TECH.match(["Postgres", "k8s", "React.js", "NodeJS"]) == ["PostgreSQL", "Kubernetes", "React", "Node.js"]
    assert TECH.match(["AWS Lambda", "Google Cloud", "Golang"]) == ["AWS", "GCP", "Go"]
    assert TECH.match(["Django"]) == []  # "go" does not match inside another word


def test_questions_respect_the_level():
    assert TECH.questions(["PostgreSQL"], "SDE-1", 5) == ["PG q1"]
    assert TECH.questions(["PostgreSQL"], "Senior", 5) == ["PG q1", "PG senior q"]


def test_opening_angles_follow_the_mix():
    exp, proj, lead = RESUME.items[0], RESUME.items[1], RESUME.items[2]
    assert [opening_angle(i, n, "balanced") for n, i in enumerate([exp, proj])] == ["technical", "behavioral"]
    assert opening_angle(proj, 1, "technical") == "technical"
    assert opening_angle(exp, 0, "behavioral") == "behavioral"
    assert opening_angle(lead, 0, "technical") == "behavioral"  # leadership is always behavioral


def test_block_follows_selected_items_in_order_with_context():
    ids = ["placement-portal", "backend-engineer", "missing-id", "coding-club-lead"]
    block = build_resume_block(RESUME, ids, company="Acme", role="Backend", level="SDE-1",
                               mix="technical", tech=TECH, bank=BANK)
    assert block.mode == "resume" and block.ordered
    labels = block.topic_names
    assert labels == ["Placement Portal", "Backend Engineer at Acme (2022 - 2024)", "Coding Club Lead"]
    assert block.topics["Placement Portal"][:2] == ["React q1", "Node q1"]
    assert "How does your project work end to end?" in block.topics["Placement Portal"]
    assert "K8s q1" in block.topics[labels[1]] and "PG q1" in block.topics[labels[1]]  # skills mentioned in bullets
    assert block.topics["Coding Club Lead"] == ["Bank: led a group?"]
    assert block.angles == {labels[0]: "technical", labels[1]: "technical", labels[2]: "behavioral"}
    assert "Moved cron jobs to Kubernetes" in block.context and "B.Tech" not in block.context  # only selected items


def test_nothing_selected_gives_no_block():
    assert build_resume_block(RESUME, ["nope"], company="Acme", role="Backend", level="SDE-1",
                              mix="balanced", tech=TECH, bank=BANK) is None


def test_label_without_org_or_period():
    assert item_label(RESUME.items[1]) == "Placement Portal"
