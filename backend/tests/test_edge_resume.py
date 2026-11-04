"""Edge cases for Resume mode: PDF checks, redaction, sections, parsing and the question plan."""
import io
import json

import pytest
from pypdf import PdfReader, PdfWriter

from app.config import BASE_DIR
from app.interview.interviewer import RESUME_FINAL_FALLBACK
from app.llm import FakeLLM, LLMError
from app.question_bank import LEVELS, QuestionBank
from app.resume.extract import MAX_BYTES, MAX_PAGES, ResumeFileError, extract_text, redact
from app.resume.parse import MAX_ITEMS, ResumeParseError, ResumeParser
from app.resume.plan import (
    REFS_PER_ITEM, TechnicalReference, build_resume_block, item_terms, opening_angle, resume_context,
)
from app.resume.parse import Resume, ResumeItem
from app.resume.sections import structure

from pdf_util import RESUME_LINES, make_pdf


# ---------- extract_text: size, pages, format ----------

def _pad(pdf: bytes, size: int) -> bytes:
    return pdf + b" " * (size - len(pdf))


def test_file_of_exactly_5_mb_is_accepted():
    assert "PostgreSQL" in extract_text(_pad(make_pdf(RESUME_LINES), MAX_BYTES))


def test_file_one_byte_over_5_mb_is_413():
    with pytest.raises(ResumeFileError) as e:
        extract_text(_pad(make_pdf(RESUME_LINES), MAX_BYTES + 1))
    assert e.value.status == 413


def test_size_is_checked_before_format():
    with pytest.raises(ResumeFileError) as e:
        extract_text(b"x" * (MAX_BYTES + 1))
    assert e.value.status == 413


def test_exactly_10_pages_is_accepted_and_11_is_rejected():
    assert extract_text(make_pdf(RESUME_LINES, pages=MAX_PAGES))
    with pytest.raises(ResumeFileError, match="10 pages") as e:
        extract_text(make_pdf(RESUME_LINES, pages=MAX_PAGES + 1))
    assert e.value.status == 422


@pytest.mark.parametrize("data", [b"", b"   ", b"PK\x03\x04 a zip file", b"\xef\xbb\xbf%PDF-1.4", b"<html>%PDF</html>"])
def test_non_pdf_bytes_are_415(data):
    with pytest.raises(ResumeFileError) as e:
        extract_text(data)
    assert e.value.status == 415


def test_leading_whitespace_before_header_is_allowed():
    assert "Acme Payments" in extract_text(b"\n  " + make_pdf(RESUME_LINES))


def test_empty_page_reads_as_scanned_image():
    with pytest.raises(ResumeFileError, match="scanned image") as e:
        extract_text(make_pdf([]))
    assert e.value.status == 422


def test_text_just_under_the_minimum_is_rejected():
    with pytest.raises(ResumeFileError, match="no readable text"):
        extract_text(make_pdf(["x" * 150]))


@pytest.mark.parametrize("cut", [0.25, 0.5, 0.9])
def test_truncated_pdf_is_a_clean_422(cut):
    pdf = make_pdf(RESUME_LINES)
    with pytest.raises(ResumeFileError) as e:
        extract_text(pdf[: int(len(pdf) * cut)])
    assert e.value.status == 422


def _encrypted(password: str) -> bytes:
    w = PdfWriter()
    w.append(PdfReader(io.BytesIO(make_pdf(RESUME_LINES))))
    w.encrypt(password)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def test_password_protected_pdf_is_rejected():
    with pytest.raises(ResumeFileError, match="password-protected") as e:
        extract_text(_encrypted("secret"))
    assert e.value.status == 422


def test_pdf_encrypted_with_an_empty_password_still_reads():
    assert "Acme Payments" in extract_text(_encrypted(""))


def test_whitespace_is_collapsed():
    text = extract_text(make_pdf(RESUME_LINES))
    assert "  " not in text and "\n\n\n" not in text and text == text.strip()


# ---------- redact ----------

@pytest.mark.parametrize("email", [
    "first.last+tag@sub.domain.co.uk", "A_B@x-y.io", "UPPER@EXAMPLE.COM", "a1@b2.in",
])
def test_tricky_emails_are_redacted(email):
    out = redact(f"Mail: {email} today")
    assert email not in out and "[email]" in out and out.endswith(" today")


def test_email_keeps_trailing_sentence_dot():
    assert redact("Write to a@b.io.") == "Write to [email]."


@pytest.mark.parametrize("phone", [
    "+91 98765 43210", "+91-98765-43210", "9876543210", "+44 20 7946 0958", "+1 (415) 555-2671",
    "(555) 123.4567", "+65 6123 4567", "+353 1 234 5678", "+49 30 901820",
])
def test_international_phones_are_redacted(phone):
    out = redact(f"Phone: {phone}")
    assert out == "Phone: [phone]"


@pytest.mark.parametrize("url", [
    "https://asha.dev/portfolio", "http://example.com/a?b=1", "www.asha.dev",
    "linkedin.com/in/asharao", "LinkedIn.com/in/AshaRao", "github.com/asha", "GitHub.com/asha",
    "gitlab.com/asha/project",
])
def test_links_are_redacted(url):
    out = redact(f"See {url} now")
    assert url not in out and "[link]" in out


def test_regional_linkedin_subdomain_hides_the_profile():
    out = redact("in.linkedin.com/in/asharao")
    assert "asharao" not in out


@pytest.mark.parametrize("keep", [
    "2019 - 2021", "Jan 2019 - Dec 2021", "(2019 - 2021)", "2019-2021 | 2021-2023", "12.05.2021",
    "Python 3.10.12", "Version 2.1.0.12345", "40 students", "2M records", "99.95% uptime",
    "cut p99 latency from 850ms to 120ms", "GPA 9.12/10", "Top 100 of 12000",
])
def test_dates_years_versions_and_metrics_are_kept(keep):
    assert redact(keep) == keep


def test_text_without_contact_details_is_unchanged():
    text = "Built a ledger in Go.\nLed 3 interns."
    assert redact(text) == text


def test_redact_handles_empty_and_unicode():
    assert redact("") == ""
    assert redact("Café résumé — 東京 2020") == "Café résumé — 東京 2020"


@pytest.mark.xfail(strict=True, reason="BUG: two year ranges on one line (14+ digits) are taken for a phone number")
def test_two_year_ranges_side_by_side_are_kept():
    assert redact("B.Tech 2015 - 2019 2019 - 2021") == "B.Tech 2015 - 2019 2019 - 2021"


@pytest.mark.xfail(strict=True, reason="BUG: a three-year span like 2020 - 2021 - 2022 is redacted as a phone")
def test_three_year_span_is_kept():
    assert redact("2020 - 2021 - 2022") == "2020 - 2021 - 2022"


@pytest.mark.xfail(strict=True, reason="BUG: plain large numbers (10+ digits) are redacted as phones")
def test_large_metric_is_kept():
    assert redact("served 1500000000 requests") == "served 1500000000 requests"


@pytest.mark.parametrize("site", ["asharao.dev", "AshaRao.dev", "asha.me/blog", "blog.asharao.io", "asharao.com"])
def test_bare_personal_domain_is_redacted(site):
    out = redact(f"Portfolio: {site}.")
    assert "asharao" not in out.lower() and "asha." not in out.lower()
    assert "[link]" in out


@pytest.mark.parametrize("term", ["ASP.NET", "VB.NET", "Node.js", "Vue.js", "Next.js", "socket.io", "Python 3.12", "v2.4.1", "e.g. Kafka"])
def test_tech_names_are_not_taken_for_sites(term):
    assert redact(f"Used {term} daily") == f"Used {term} daily"


# ---------- sections ----------

def test_empty_and_whitespace_text_give_an_empty_outline():
    for text in ("", "   \n\n\t  "):
        o = structure(text)
        assert o.sections == [] and o.skills == [] and o.to_prompt() == ""


def test_text_with_no_headings_is_one_header_section():
    o = structure("Asha Rao\nBuilt things in Go\nLed a team")
    assert [s.kind for s in o.sections] == ["header"]
    assert "TOP OF RESUME" in o.to_prompt()


@pytest.mark.parametrize("heading,kind", [
    ("eXpErIeNcE", "experience"), ("Experience:", "experience"), ("  PROJECTS  ", "project"),
    ("SKILLS & TOOLS", "skills"), ("Honors & Awards", "achievement"), ("ABOUT ME", "summary"),
    ("Extra-Curricular Activities", "leadership"),
])
def test_headings_match_regardless_of_case_colon_and_ampersand(heading, kind):
    o = structure(f"{heading}\nSomething under it")
    assert o.sections[-1].kind == kind


def test_long_line_containing_a_heading_word_is_not_a_heading():
    line = "Experience " + "building distributed systems at scale " * 3
    assert structure(line).sections[0].kind == "header"


def test_bullet_lines_are_never_headings():
    o = structure("PROJECTS\n- Skills\n- Education")
    assert [s.kind for s in o.sections] == ["project"]


def test_duplicate_headings_make_separate_sections_and_skills_dedupe():
    o = structure("SKILLS\nPython, Go\nPROJECTS\nX\n- did x\nPROJECTS\nY\n- did y\nSKILLS\npython; Rust")
    assert [s.kind for s in o.sections] == ["skills", "project", "project", "skills"]
    assert o.skills == ["Python", "Go", "Rust"]


def test_inline_heading_keeps_its_content():
    o = structure("PROJECTS: Built a compiler in Rust")
    assert o.sections[0].entries == [["Built a compiler in Rust"]]


def test_unicode_content_and_bullets_survive():
    o = structure("Projects\n日本語プロジェクト\n• 東京 で作った\n➤ Café app")
    assert o.sections[0].entries == [["日本語プロジェクト", "- 東京 で作った", "- Café app"]]


def test_skills_split_on_bullets_pipes_and_semicolons_and_dedupe_case():
    o = structure("Skills\n• Python • Go | Rust; python; PYTHON")
    assert o.skills == ["Python", "Go", "Rust"]


def test_skill_longer_than_40_chars_is_dropped():
    o = structure("Skills\nPython, " + "x" * 41)
    assert o.skills == ["Python"]


@pytest.mark.xfail(strict=True, reason="BUG: sections._skills strips the leading dot, so '.NET' becomes 'NET'")
def test_dotnet_skill_keeps_its_dot():
    assert ".NET" in structure("Skills\nC#, .NET, Node.js").skills


def test_dated_roles_split_into_entries():
    o = structure("EXPERIENCE\nSWE  2019 - 2021\n- did x\nSWE2  2021 - Present\n- did y")
    assert [e[0] for e in o.sections[0].entries] == ["SWE  2019 - 2021", "SWE2  2021 - Present"]


# ---------- parser ----------

def _raw(items=None, **over):
    data = {"headline": " Backend engineer ", "skills": [], "items": items if items is not None else [
        {"kind": "experience", "title": "Backend Engineer"},
    ]}
    data.update(over)
    return data


def test_parser_accepts_json_inside_code_fences_and_chatter():
    reply = "Sure!\n```json\n" + json.dumps(_raw()) + "\n```\nHope that helps."
    resume = ResumeParser(FakeLLM([reply])).parse("text")
    assert resume.items[0].title == "Backend Engineer" and resume.headline == "Backend engineer"


@pytest.mark.parametrize("bad", [
    "not json", "[1, 2, 3]", {"items": "nope"}, {"items": [{"kind": "hobby", "title": "Chess"}]},
    {"items": [{"title": "No kind"}]}, {"items": None},
])
def test_each_kind_of_bad_reply_is_retried_once(bad):
    llm = FakeLLM([bad, _raw()])
    assert ResumeParser(llm).parse("text").items[0].title == "Backend Engineer"
    assert len(llm.calls) == 2


def test_two_bad_replies_fail_after_exactly_two_calls():
    llm = FakeLLM(["nope", "still nope", _raw()])
    with pytest.raises(ResumeParseError, match="could not be read"):
        ResumeParser(llm).parse("text")
    assert len(llm.calls) == 2


def test_provider_error_is_not_swallowed():
    with pytest.raises(LLMError):
        ResumeParser(FakeLLM([LLMError("down")])).parse("text")


def test_all_blank_titles_means_no_entries_and_no_retry():
    llm = FakeLLM([_raw(items=[{"kind": "project", "title": "   "}]), _raw()])
    with pytest.raises(ResumeParseError, match="No experience"):
        ResumeParser(llm).parse("text")
    assert len(llm.calls) == 1


def test_server_ids_are_unique_and_short_hex():
    many = [{"kind": "project", "title": "Same title"} for _ in range(MAX_ITEMS)]
    resume = ResumeParser(FakeLLM([_raw(items=many)])).parse("text")
    ids = [i.id for i in resume.items]
    assert len(set(ids)) == MAX_ITEMS
    assert all(len(i) == 10 and int(i, 16) >= 0 for i in ids)


def test_model_cannot_choose_the_id():
    item = {"kind": "project", "title": "P", "id": "evil-id"}
    resume = ResumeParser(FakeLLM([_raw(items=[item])])).parse("text")
    assert resume.items[0].id != "evil-id"


def test_unknown_fields_are_ignored_and_bullets_are_cleaned():
    item = {"kind": "project", "title": "P", "bullets": ["  a ", "", "   "], "technologies": [" Go "], "rating": 5}
    resume = ResumeParser(FakeLLM([_raw(items=[item])])).parse("text")
    assert resume.items[0].bullets == ["a"] and resume.items[0].technologies == ["Go"]


def test_skills_are_capped_at_40():
    resume = ResumeParser(FakeLLM([_raw(skills=[f"S{i}" for i in range(60)])])).parse("text")
    assert len(resume.skills) == 40


def test_long_text_is_cut_to_20000_chars_for_the_model():
    llm = FakeLLM([_raw()])
    ResumeParser(llm).parse("word " * 10000)
    assert len(llm.calls[0]["messages"][0]["content"]) <= 20000 + 100


def test_empty_text_still_makes_one_call():
    llm = FakeLLM([_raw()])
    ResumeParser(llm).parse("")
    assert len(llm.calls) == 1


# ---------- plan ----------

TECH = TechnicalReference({
    "topics": {
        "PostgreSQL": {"aliases": ["postgresql"], "questions": [["PG q1", 15], ["PG q2", 15], ["PG senior", 8]]},
        "Go": {"aliases": ["go"], "questions": [["Go q1", 15], ["Go q2", 15]]},
        "React": {"aliases": ["react"], "questions": [["React q1", 1]]},
    },
    "projects": [["Project deep dive", 15], ["Fresher project", 1]],
})
BANK = QuestionBank({}, {
    "Leadership & influence": [["Bank: led?", 15], ["Bank: led 2?", 15], ["Bank: led 3?", 15]],
    "Ownership & impact": [["Bank: owned?", 15], ["Bank: owned 2?", 15], ["Bank: owned 3?", 15]],
})


def _item(kind, title, tech=(), **kw):
    return ResumeItem(id=title.lower().replace(" ", "-"), kind=kind, title=title, technologies=list(tech), **kw)


RESUME = Resume(headline="", skills=["Go"], items=[
    _item("experience", "Engineer", ["Postgres"], organization="Acme"),
    _item("project", "Ledger", ["Go"]),
    _item("leadership", "Club Lead"),
    _item("education", "B.Tech"),
    _item("achievement", "Hackathon Winner"),
])
ALL_IDS = [i.id for i in RESUME.items]


def _block(ids, mix="balanced", level="SDE-1", resume=RESUME):
    return build_resume_block(resume, ids, company="Acme", role="Backend", level=level, mix=mix, tech=TECH, bank=BANK)


def test_zero_items_gives_no_block():
    assert _block([]) is None
    assert _block(["missing", "also-missing"]) is None


def test_one_item_selected():
    b = _block(["ledger"], mix="technical")
    assert b.topic_names == ["Ledger"] and b.angles == {"Ledger": "technical"}


def test_all_items_selected_keep_resume_order_whatever_the_request_order():
    b = _block(list(reversed(ALL_IDS)))
    assert b.topic_names == ["Hackathon Winner", "B.Tech", "Club Lead", "Ledger", "Engineer at Acme"]
    b = _block(ALL_IDS)
    assert len(b.topic_names) == len(RESUME.items)


@pytest.mark.parametrize("mix,expected", [
    ("technical", ["technical", "technical", "behavioral", "technical", "technical"]),
    ("behavioral", ["behavioral"] * 5),
    ("balanced", ["technical", "behavioral", "behavioral", "behavioral", "technical"]),
])
def test_every_mix_sets_the_angles(mix, expected):
    b = _block(ALL_IDS, mix=mix)
    assert [b.angles[t] for t in b.topic_names] == expected


@pytest.mark.parametrize("mix", ["technical", "balanced", "behavioral"])
@pytest.mark.parametrize("index", [0, 1, 2, 7])
def test_leadership_always_opens_behaviorally(mix, index):
    assert opening_angle(RESUME.items[2], index, mix) == "behavioral"


def test_leadership_first_in_balanced_uses_leadership_bank():
    b = _block(["club-lead", "engineer"], mix="balanced")
    assert b.angles == {"Club Lead": "behavioral", "Engineer at Acme": "behavioral"}  # index 1 -> behavioral
    assert b.topics["Club Lead"] == ["Bank: led?", "Bank: led 2?"]
    assert "Bank: owned?" in b.topics["Engineer at Acme"]


def test_behavioral_experience_uses_ownership_bank_not_leadership():
    b = _block(["engineer"], mix="behavioral")
    refs = b.topics["Engineer at Acme"]
    assert "Bank: owned?" in refs and not any("led" in r for r in refs)


def test_unknown_skills_give_no_technical_refs():
    resume = Resume(headline="", skills=[], items=[_item("experience", "Dev", ["Cobol-9000", "Zzz"])])
    b = _block(["dev"], mix="technical", resume=resume)
    assert b.topics["Dev"] == []


def test_refs_are_capped_and_round_robin():
    assert TECH.questions(["PostgreSQL", "Go"], "SDE-1", 3) == ["PG q1", "Go q1", "PG q2"]
    assert TECH.questions(["PostgreSQL", "Go"], "SDE-1", 0) == []
    assert TECH.questions(["Nope"], "SDE-1", 5) == []
    assert len(TECH.questions(["PostgreSQL", "Go"], "Senior", 100)) == 5


def test_questions_do_not_mutate_the_reference():
    TECH.questions(["Go"], "SDE-1", 10)
    assert TECH.questions(["Go"], "SDE-1", 10) == ["Go q1", "Go q2"]


@pytest.mark.parametrize("level", LEVELS)
def test_project_examples_follow_level(level):
    ex = TECH.project_examples(level, 5)
    assert ("Fresher project" in ex) == (level == "Fresher")
    assert "Project deep dive" in ex


def test_technical_refs_per_item_never_exceed_the_cap():
    big = TechnicalReference({"topics": {"Go": {"aliases": ["go"], "questions": [[f"q{i}", 15] for i in range(20)]}}, "projects": []})
    resume = Resume(headline="", skills=[], items=[_item("experience", "Dev", ["Go"])])
    b = build_resume_block(resume, ["dev"], company="A", role="Backend", level="SDE-1", mix="technical", tech=big, bank=BANK)
    assert len(b.topics["Dev"]) == REFS_PER_ITEM


def test_items_with_the_same_label_stay_separate():
    resume = Resume(headline="", skills=[], items=[
        ResumeItem(id="a", kind="project", title="App"), ResumeItem(id="b", kind="project", title="App"),
    ])
    b = _block(["a", "b"], resume=resume)
    assert len(b.topic_names) == 2 and b.topic_names[0].strip() == b.topic_names[1].strip()


def test_skills_are_matched_from_bullets_only_when_mentioned():
    resume = Resume(headline="", skills=["Go", "Rust"], items=[_item("project", "Ledger", bullets=["Wrote it in Go"])])
    assert item_terms(resume, resume.items[0]) == ["Go"]


def test_context_has_no_contact_free_blank_lines_and_skips_empty_headline():
    ctx = resume_context(RESUME, RESUME.items[:1])
    assert not ctx.startswith("Headline") and ctx.startswith("Skills: Go") and "[experience] Engineer at Acme" in ctx


def test_missing_technical_file_gives_an_empty_reference(tmp_path):
    t = TechnicalReference.from_file(tmp_path / "none.json")
    assert t.match(["Python"]) == [] and t.project_examples("SDE-1", 3) == []


SHIPPED = TechnicalReference.from_file(BASE_DIR / "data" / "technical_reference.json")


@pytest.mark.parametrize("term,topic", [
    ("Postgres", "PostgreSQL"), ("k8s", "Kubernetes"), ("Golang", "Go"), ("nodejs", "Node.js"),
    ("reactjs", "React"), ("sklearn", "scikit-learn"), ("Google Cloud", "GCP"), (".NET", ".NET"),
])
def test_shipped_synonyms_match(term, topic):
    assert topic in SHIPPED.match([term])


@pytest.mark.xfail(strict=True, reason="BUG: plan._tokens maps 'c#'/'dotnet' to '.net' but aliases are stripped to 'net'")
@pytest.mark.parametrize("term", ["C#", "dotnet"])
def test_csharp_matches_dotnet(term):
    assert ".NET" in SHIPPED.match([term])


@pytest.mark.xfail(strict=True, reason="BUG: synonyms also expand the aliases ('spring boot' -> spring boot boot), so the short form never matches")
@pytest.mark.parametrize("term,topic", [("Spring", "Spring Boot"), ("springboot", "Spring Boot"), ("Tailwind", "Tailwind CSS")])
def test_short_forms_match_multiword_topics(term, topic):
    assert topic in SHIPPED.match([term])


# ---------- final fallback ----------

def test_resume_final_fallback_is_resume_aware():
    text = RESUME_FINAL_FALLBACK.lower()
    assert "resume" in text and "one question" in text
    assert "tell me about a time" not in text
