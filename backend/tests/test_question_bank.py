import json

import pytest

from app.question_bank import LEVELS, QuestionBank, ReferenceBlock


def test_companies_list_roles_and_levels_with_general_first(bank):
    names = [c["name"] for c in bank.companies()]
    assert names == ["General", "Acme", "Zeta"]
    acme = next(c for c in bank.companies() if c["name"] == "Acme")
    assert acme["roles"] == [
        {"name": "Backend", "title": "Backend Engineer", "levels": list(LEVELS)},
        {"name": "DevOps", "title": "DevOps Engineer", "levels": list(LEVELS)},
    ]
    zeta = next(c for c in bank.companies() if c["name"] == "Zeta")
    assert zeta["roles"] == [{"name": "Backend", "title": "Backend Engineer", "levels": ["SDE-1"]}]


def test_resolve_is_case_insensitive_and_checks_role_and_level(bank):
    assert bank.resolve(" acme ", "backend", "sde-1") == ("Acme", "Backend", "SDE-1")
    assert bank.resolve("Acme", "Frontend", "SDE-1") is None
    assert bank.resolve("Nope", "Backend", "SDE-1") is None
    assert bank.resolve("Zeta", "Backend", "SDE-2") is None  # level has no questions there
    assert bank.block("Zeta", "DevOps", "SDE-1") is None


def test_block_is_exactly_the_company_role_and_level(block):
    assert (block.company, block.role, block.level) == ("Acme", "Backend", "SDE-1")
    assert block.topic_names == ["dsa", "system-design", "behavioral", "dbms"]
    text = block.as_prompt()
    assert "## dsa\n- Q-array vs list?" in text
    assert "Q-what is a container?" not in text  # other role, same company
    assert "Q-joins?" not in text and "Q-general sql?" not in text  # other companies


def test_block_only_holds_questions_for_the_chosen_level():
    bank = QuestionBank({"A": {"R": {"t": [["fresher q", 1], ["sde1 q", 2], ["both q", 3]]}}})
    assert bank.block("A", "R", "Fresher").topics == {"t": ["fresher q", "both q"]}
    assert bank.block("A", "R", "SDE-1").topics == {"t": ["sde1 q", "both q"]}
    assert bank.block("A", "R", "Senior") is None


def test_general_block_and_titles(bank):
    g = bank.block("general", "Backend", "Senior")
    assert g.is_general and g.company == "General"
    assert block_title(bank, "Senior") == "senior (SDE-3 and above)"
    assert block_title(bank, "SDE-1") == "SDE-1"


def block_title(bank, level):
    return bank.block("Acme", "Backend", level).level_title


def test_empty_topics_and_companies_are_dropped():
    b = QuestionBank({"A": {"R": {}}, "B": {"R": {"t": [["q", 15]]}}})
    assert [c["name"] for c in b.companies()] == ["B"]


def test_from_file_and_missing_file(tmp_path):
    f = tmp_path / "ref.json"
    f.write_text(json.dumps({"companies": {"A": {"Backend": {"sql": [["Joins?", 2]]}}}}))
    assert QuestionBank.from_file(f).block("a", "backend", "SDE-1").topics == {"sql": ["Joins?"]}
    with pytest.raises(FileNotFoundError, match="build_reference"):
        QuestionBank.from_file(tmp_path / "missing.json")


def test_shipped_reference_file_loads():
    from app.config import BASE_DIR

    b = QuestionBank.from_file(BASE_DIR / "data" / "reference.json")
    block = b.block("Amazon", "Backend", "SDE-1")
    assert block and len(block.topic_names) > 5
    assert all(isinstance(q, str) and q for qs in block.topics.values() for q in qs)
    general = b.block("General", "Backend", "SDE-1")
    assert general and general.is_general
    assert b.companies()[0]["name"] == "General"


BANK = {
    "Conflict & disagreement": [["Bank: disagreed with a teammate?", 3], ["Bank: pushed back on a senior?", 12]],
    "Failure & learning": [["Bank: a time you failed?", 15]],
    "Teamwork & collaboration": [["Bank: uneven team project?", 3]],
}


def test_bank_tops_up_thin_blocks_for_the_level():
    bank = QuestionBank({"Acme": {"Backend": {"Ownership & impact": [["Own: drove a fix?", 2]]}}}, BANK)
    sde1 = bank.block("Acme", "Backend", "SDE-1")
    assert sde1.topics["Ownership & impact"] == ["Own: drove a fix?"]  # company first
    assert "Bank: disagreed with a teammate?" in sde1.topics["Conflict & disagreement"]
    assert "Bank: pushed back on a senior?" not in sde1.topics["Conflict & disagreement"]  # wrong level
    senior = bank.block("Acme", "Backend", "Senior")
    assert senior.topics["Conflict & disagreement"] == ["Bank: pushed back on a senior?"]


def test_with_a_bank_every_role_works_even_without_its_own_questions():
    bank = QuestionBank({"Acme": {"Backend": {}}}, BANK)
    assert bank.companies() == [{"name": "Acme", "roles": [{"name": "Backend", "title": "Backend Engineer", "levels": list(LEVELS)}]}]
    assert bank.block("Acme", "Backend", "Fresher").topic_names


def test_rich_blocks_are_not_padded():
    rich = {f"C{i}": [[f"q{i}-{j}", 15] for j in range(5)] for i in range(4)}
    bank = QuestionBank({"Acme": {"Backend": rich}}, BANK)
    assert set(bank.block("Acme", "Backend", "SDE-1").topic_names) == set(rich)


def test_shipped_data_is_behavioral_and_bank_loads():
    from app.config import BASE_DIR

    b = QuestionBank.from_file(BASE_DIR / "data" / "reference.json", BASE_DIR / "data" / "behavioral_bank.json")
    fresher = b.block("Amazon", "Backend", "Fresher")
    assert fresher and len(fresher.topic_names) >= 5  # freshers are covered by the bank
    import re
    tech = re.compile(r"cache|kubernetes|schema|latency|webhook|algorithm|sql join", re.I)
    for company in ("Amazon", "Google", "General"):
        for level in ("Fresher", "SDE-1", "SDE-2", "Senior"):
            block = b.block(company, "Backend", level)
            assert block is not None
            assert not any(tech.search(q) for qs in block.topics.values() for q in qs)
