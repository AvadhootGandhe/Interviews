import pytest

from app.resume.extract import ResumeFileError, extract_text, redact

from pdf_util import RESUME_LINES, make_pdf


def test_extracts_text_from_a_real_pdf():
    text = extract_text(make_pdf(RESUME_LINES))
    assert "Backend Engineer, Acme Payments" in text and "PostgreSQL" in text


def test_rejects_non_pdf_large_long_and_empty_files():
    with pytest.raises(ResumeFileError) as e:
        extract_text(b"hello, I am not a pdf" * 20)
    assert e.value.status == 415
    with pytest.raises(ResumeFileError) as e:
        extract_text(b"%PDF" + b"0" * (5 * 1024 * 1024 + 10))
    assert e.value.status == 413
    with pytest.raises(ResumeFileError, match="10 pages"):
        extract_text(make_pdf(RESUME_LINES, pages=11))
    with pytest.raises(ResumeFileError, match="no readable text"):
        extract_text(make_pdf(["Just a name"]))
    with pytest.raises(ResumeFileError, match="could not be read"):
        extract_text(b"%PDF-1.4\n garbage that is not really a pdf " * 10)


def test_contact_details_are_removed_but_dates_and_numbers_kept():
    text = "\n".join(RESUME_LINES)
    clean = redact(text)
    assert "asha.rao@example.com" not in clean and "[email]" in clean
    assert "98765" not in clean and "[phone]" in clean
    assert "linkedin.com/in/asharao" not in clean and "[link]" in clean
    assert "2022 - 2024" in clean and "2M records" in clean and "40 students" in clean
