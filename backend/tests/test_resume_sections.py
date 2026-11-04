from app.resume.sections import structure

MESSY = """ASHA RAO
Work Experience:
Software Engineer Intern   Jan 2023 – Jun 2023
Flipkart
• Built a Kafka consumer in Go that cut order lag by 40% using
batched commits
SDE-1   Jul 2023 – Present
Swiggy
▪ Owns the delivery ETA service
Technical Skills
Languages: Python, Go, Java
Tools: Docker | Kubernetes | CI/CD
Positions of Responsibility
Lead, Coding Club   2021 - 2022
- Ran 20 workshops
EDUCATION
B.Tech CSE   2019 - 2023"""


def test_sections_get_their_kind_and_order():
    o = structure(MESSY)
    assert [(s.heading, s.kind) for s in o.sections] == [
        ("", "header"), ("Work Experience", "experience"), ("Technical Skills", "skills"),
        ("Positions of Responsibility", "leadership"), ("EDUCATION", "education"),
    ]


def test_entries_bullets_and_wrapped_lines():
    exp = structure(MESSY).sections[1]
    assert len(exp.entries) == 2  # a new dated role starts a new entry
    first = exp.entries[0]
    assert first[:2] == ["Software Engineer Intern   Jan 2023 – Jun 2023", "Flipkart"]
    assert first[2] == "- Built a Kafka consumer in Go that cut order lag by 40% using batched commits"
    assert exp.entries[1][-1] == "- Owns the delivery ETA service"


def test_skills_from_labelled_lines_and_inline_heading():
    assert structure(MESSY).skills == ["Python", "Go", "Java", "Docker", "Kubernetes", "CI/CD"]
    assert structure("SKILLS: Python, PostgreSQL, Kubernetes, React, Node.js, Redis, AWS").skills[-1] == "AWS"


def test_capital_company_names_are_not_headings_and_no_headings_still_works():
    o = structure("EXPERIENCE\nACME PAYMENTS\nBackend engineer")
    assert [s.kind for s in o.sections] == ["experience"]
    plain = structure("Just some text about my work")
    assert plain.sections[0].kind == "header" and "Just some text" in plain.to_prompt()


def test_icon_bars_and_technology_lines_split_entries_without_bullets():
    text = """PROJECTS
|Zukimo - AI Interview Evaluation Github
Built an AI interview platform.
Technologies / Tools Used : Python, FastAPI
|Legal RAG System | Github
Built a hybrid RAG system.
Technologies / Tools Used : Python, ChromaDB
Industry Academic Project
Automated room scheduling.
|
- """
    entries = structure(text).sections[-1].entries
    assert [e[0] for e in entries] == [
        "Zukimo - AI Interview Evaluation Github", "Legal RAG System | Github", "Industry Academic Project",
    ]
    assert all(len(e) <= 3 for e in entries)  # the stray "|" and "-" lines were dropped
