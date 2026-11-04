from app.question_bank import QuestionBank, ReferenceBlock
from app.role_titles import INDUSTRY_TITLE, job_title

KEYS = ["AI Engineer", "AIOps", "Backend", "Data Engineer", "Database Developer", "DevOps", "Fullstack", "ML Engineer"]


def test_every_data_key_has_a_real_title_everywhere():
    for company in ["General", "Acme", "Amazon", "AWS Bedrock", "Google-Cloud", "Meta", "Facebook", "Microsoft"]:
        for key in KEYS:
            title = job_title(company, key)
            assert title and title != key or key in ("AI Engineer", "Data Engineer")
    assert set(INDUSTRY_TITLE) == set(KEYS)


def test_company_conventions_and_sub_brands():
    assert job_title("Amazon", "Backend") == "Software Development Engineer"
    assert job_title("AWS SageMaker", "Backend") == job_title("Amazon", "Backend")
    assert job_title("Google-Spanner", "DevOps") == "Site Reliability Engineer"
    assert job_title("Facebook", "DevOps") == "Production Engineer"
    assert job_title("Acme", "AIOps") == "MLOps Engineer"
    assert job_title("Metabase", "DevOps") == "DevOps Engineer"  # only an exact family name counts


def test_unknown_key_falls_back_to_itself():
    assert job_title("Acme", "Frontend") == "Frontend"


def test_title_is_display_only_and_the_key_still_resolves():
    bank = QuestionBank({"Amazon": {"Backend": {"teamwork": [["Q?", 15]]}}})
    role = bank.companies()[0]["roles"][0]
    assert role["name"] == "Backend" and role["title"] == "Software Development Engineer"
    assert bank.resolve("Amazon", "Backend", "SDE-1") == ("Amazon", "Backend", "SDE-1")
    assert bank.resolve("Amazon", "Software Development Engineer", "SDE-1") is None
    block = bank.block("Amazon", "Backend", "SDE-1")
    assert block.role == "Backend" and block.role_title == "Software Development Engineer"


def test_prompts_use_the_real_title():
    from app.interview.evaluator import Evaluator
    from app.interview.interviewer import Interviewer
    from app.llm import FakeLLM

    block = ReferenceBlock("Meta", "DevOps", "SDE-2", {"ownership": ["Q?"]})
    assert "Production Engineer role at Meta" in Evaluator(FakeLLM([]), block)._system
    system = Interviewer(FakeLLM([]), "Asha Rao", block)._system
    assert "You are Alex, a senior Production Engineer at Meta" in system
    assert "SDE-2 Production Engineer role" in system
