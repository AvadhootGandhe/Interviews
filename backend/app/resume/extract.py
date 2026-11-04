"""Read text out of an uploaded PDF resume, and remove contact details before any model sees it."""
from __future__ import annotations

import io
import re

from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_BYTES = 4 * 1024 * 1024  # Vercel refuses request bodies over 4.5 MB
MAX_PAGES = 10
MIN_TEXT = 200  # fewer characters than this: probably a scanned image


class ResumeFileError(Exception):
    """The file cannot be used. `status` is the HTTP status the API should return."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def extract_text(data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ResumeFileError("This file is larger than 4 MB.", 413)
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise ResumeFileError("Please upload a PDF.", 415)
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ResumeFileError("This PDF is password-protected.")
        if len(reader.pages) > MAX_PAGES:
            raise ResumeFileError("This resume is longer than 10 pages.")
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        text += _form_fields(reader)
    except ResumeFileError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise ResumeFileError("This PDF could not be read.") from exc
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < MIN_TEXT:
        raise ResumeFileError("This PDF has no readable text (it may be a scanned image).")
    return text


def _form_fields(reader: PdfReader) -> str:
    """Values typed into a fillable PDF form, which page text does not include."""
    try:
        fields = reader.get_fields() or {}
    except Exception:  # a broken form must not block the rest of the resume
        return ""
    lines = []
    for name, f in fields.items():
        value = f.get("/V") if hasattr(f, "get") else None
        if isinstance(value, str) and value.strip() and value.strip() not in ("/Off", "/Yes"):
            lines.append(f"{name}: {value.strip()}")
    return "\n" + "\n".join(lines) if lines else ""


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_URL = re.compile(r"(https?://\S+|www\.\S+|\b(linkedin|github|gitlab)\.com/\S+)", re.IGNORECASE)
_PHONE_CANDIDATE = re.compile(r"\+?[\d(][\d\s().-]{8,}\d")
# Bare personal sites like "asharao.dev". Only common lowercase endings, so tech names
# like "ASP.NET" or "Node.js" stay; library names that look like sites are kept too.
_BARE_SITE = re.compile(
    r"\b[A-Za-z0-9][\w-]*(?:\.[\w-]+)*\.(?:com|dev|io|me|net|org|co|app|page|site|xyz|tech|blog|info|in)\b(?:/\S*)?"
)
_NOT_SITES = {"socket.io", "asp.net", "ado.net", "vb.net"}


def redact(text: str) -> str:
    """Replace email addresses, links and phone numbers. Year ranges like 2019 - 2021 are kept."""
    text = _EMAIL.sub("[email]", text)
    text = _URL.sub("[link]", text)
    text = _BARE_SITE.sub(lambda m: m.group(0) if m.group(0).lower() in _NOT_SITES else "[link]", text)

    def phone(m: re.Match) -> str:
        return "[phone]" if sum(c.isdigit() for c in m.group(0)) >= 10 else m.group(0)

    return _PHONE_CANDIDATE.sub(phone, text)
