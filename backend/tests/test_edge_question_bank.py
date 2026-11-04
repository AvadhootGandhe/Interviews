"""Edge cases for the reference question bank: level masks, lookups, General pool and bank top-up."""
import json

import pytest

from app.question_bank import GENERAL, LEVEL_BIT, LEVELS, THIN_QUESTIONS, THIN_TOPICS, QuestionBank, ReferenceBlock


def one_bit_bank() -> QuestionBank:
    return QuestionBank({"A": {"Backend": {"t": [[f"q-{lv}", bit] for lv, bit in LEVEL_BIT.items()]}}})


@pytest.mark.parametrize("level", LEVELS)
def test_each_mask_bit_selects_only_its_level(level):
    block = one_bit_bank().block("A", "Backend", level)
    assert block.topics == {"t": [f"q-{level}"]}


@pytest.mark.parametrize("mask,levels", [
    (0, []), (1, ["Fresher"]), (6, ["SDE-1", "SDE-2"]), (9, ["Fresher", "Senior"]), (15, list(LEVELS)), (31, list(LEVELS)),
])
def test_mask_decides_offered_levels(mask, levels):
    bank = QuestionBank({"A": {"Backend": {"t": [["q", mask]]}}})
    offered = [r["levels"] for c in bank.companies() for r in c["roles"]]
    assert offered == ([levels] if levels else [])


def test_mask_zero_question_is_never_used():
    bank = QuestionBank({"A": {"Backend": {"t": [["never", 0], ["ok", 2]]}}})
    assert bank.block("A", "Backend", "SDE-1").topics == {"t": ["ok"]}


def test_topic_empty_at_this_level_is_dropped():
    bank = QuestionBank({"A": {"Backend": {"senior-only": [["s", 8]], "all": [["a", 15]]}}})
    assert bank.block("A", "Backend", "SDE-1").topic_names == ["all"]


@pytest.mark.parametrize("company,role,level", [
    ("Nope", "Backend", "SDE-1"), ("A", "Frontend", "SDE-1"), ("A", "Backend", "Intern"),
    ("", "Backend", "SDE-1"), ("A", "", "SDE-1"), ("A", "Backend", ""), ("A", "Backend", "sde 1"),
])
def test_unknown_company_role_or_level_gives_none(company, role, level):
    bank = one_bit_bank()
    assert bank.resolve(company, role, level) is None and bank.block(company, role, level) is None


def test_resolve_trims_and_ignores_case_everywhere():
    assert one_bit_bank().resolve("  a ", " BACKEND ", " senior ") == ("A", "Backend", "Senior")


def test_bank_questions_with_unknown_level_or_competency_are_empty():
    bank = QuestionBank({}, {"C": [["q", 15]]})
    assert bank.bank_questions("C", "Intern") == []
    assert bank.bank_questions("Missing", "SDE-1") == []
    assert bank.bank_questions("C", "SDE-1") == ["q"]


def test_empty_bank_competencies_are_ignored():
    bank = QuestionBank({"A": {"Backend": {}}}, {"Empty": []})
    assert bank.companies() == []  # an empty bank is no bank


def test_general_is_listed_first_even_with_lowercase_competitors():
    bank = QuestionBank({"aaa": {"Backend": {"t": [["q", 15]]}}, GENERAL: {"Backend": {"t": [["g", 15]]}}})
    assert [c["name"] for c in bank.companies()] == [GENERAL, "aaa"]


def test_general_block_is_general_and_only_its_questions():
    bank = QuestionBank({"A": {"Backend": {"t": [["a", 15]]}}, GENERAL: {"Backend": {"t": [["g", 15]]}}})
    g = bank.block("GENERAL", "backend", "Fresher")
    assert g.is_general and g.topics == {"t": ["g"]}
    assert not bank.block("A", "Backend", "Fresher").is_general


def test_companies_sorted_case_insensitively_and_roles_by_title():
    bank = QuestionBank({
        "beta": {"DevOps": {"t": [["q", 15]]}, "Backend": {"t": [["q", 15]]}},
        "Alpha": {"Backend": {"t": [["q", 15]]}},
    })
    out = bank.companies()
    assert [c["name"] for c in out] == ["Alpha", "beta"]
    assert [r["title"] for r in out[1]["roles"]] == ["Backend Engineer", "DevOps Engineer"]


BANK = {
    "Conflict": [["Bank: conflict fresher", 1], ["Bank: conflict all", 15]],
    "Failure": [["Bank: failure all", 15]],
}


def test_fresher_with_no_company_questions_is_filled_from_the_bank():
    bank = QuestionBank({"A": {"Backend": {"Own": [["sde only", 2]]}}}, BANK)
    fresher = bank.block("A", "Backend", "Fresher")
    assert "Own" not in fresher.topics
    assert fresher.topics["Conflict"] == ["Bank: conflict fresher", "Bank: conflict all"]
    assert fresher.topics["Failure"] == ["Bank: failure all"]
    assert "Fresher" in [r["levels"] for c in bank.companies() for r in c["roles"]][0]


def test_top_up_does_not_duplicate_a_company_question():
    bank = QuestionBank({"A": {"Backend": {"Conflict": [["Bank: conflict all", 15]]}}}, BANK)
    assert bank.block("A", "Backend", "SDE-1").topics["Conflict"] == ["Bank: conflict all"]


def test_thin_by_question_count_is_topped_up():
    topics = {f"C{i}": [["q", 15]] for i in range(THIN_TOPICS)}  # enough topics, too few questions
    bank = QuestionBank({"A": {"Backend": topics}}, BANK)
    assert "Conflict" in bank.block("A", "Backend", "SDE-1").topics


def test_exactly_at_the_thresholds_is_not_topped_up():
    per = -(-THIN_QUESTIONS // THIN_TOPICS)
    topics = {f"C{i}": [[f"q{i}-{j}", 15] for j in range(per)] for i in range(THIN_TOPICS)}
    bank = QuestionBank({"A": {"Backend": topics}}, BANK)
    assert set(bank.block("A", "Backend", "SDE-1").topics) == set(topics)


def test_without_a_bank_thin_blocks_stay_thin():
    bank = QuestionBank({"A": {"Backend": {"t": [["only", 15]]}}})
    assert bank.block("A", "Backend", "SDE-1").topics == {"t": ["only"]}


def test_block_does_not_mutate_the_data():
    data = {"A": {"Backend": {"Conflict": [["mine", 15]]}}}
    bank = QuestionBank(data, BANK)
    bank.block("A", "Backend", "SDE-1")
    bank.block("A", "Backend", "SDE-1")
    assert data["A"]["Backend"]["Conflict"] == [["mine", 15]]
    assert bank.block("A", "Backend", "SDE-1").topics["Conflict"].count("Bank: conflict all") == 1


def test_from_file_with_missing_bank_path_still_loads(tmp_path):
    f = tmp_path / "ref.json"
    f.write_text(json.dumps({"companies": {"A": {"Backend": {"t": [["q", 15]]}}}}))
    bank = QuestionBank.from_file(f, tmp_path / "no-bank.json")
    assert bank.block("A", "Backend", "Fresher").topics == {"t": ["q"]}


def test_from_file_with_bank(tmp_path):
    f, b = tmp_path / "ref.json", tmp_path / "bank.json"
    f.write_text(json.dumps({"companies": {"A": {"Backend": {}}}}))
    b.write_text(json.dumps({"competencies": BANK}))
    assert QuestionBank.from_file(f, b).block("A", "Backend", "Fresher").topic_names == ["Conflict", "Failure"]


def test_reference_block_titles_and_prompt():
    blk = ReferenceBlock("Amazon", "Backend", "Fresher", {"t": ["q1", "q2"], "empty": []})
    assert blk.role_title == "Software Development Engineer"
    assert blk.level_title == "fresher (entry-level)"
    assert ReferenceBlock("A", "Backend", "Odd", {}).level_title == "Odd"
    assert blk.as_prompt() == "## t\n- q1\n- q2\n## empty"
    assert ReferenceBlock("A", "Backend", "SDE-1", {}).as_prompt() == ""
    assert blk.mode == "behavioral" and not blk.ordered and blk.angles == {}
