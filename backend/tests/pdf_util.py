"""Build small, real text PDFs for tests (no extra dependencies)."""


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(lines: list[str], pages: int = 1) -> bytes:
    content = "BT /F1 11 Tf 50 780 Td 14 TL " + " ".join(f"({_esc(line)}) Tj T*" for line in lines) + " ET"
    page_ids = list(range(5, 5 + pages))
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(f'{p} 0 R' for p in page_ids)}] /Count {pages} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
    ]
    objs += ["<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents 4 0 R >>"] * pages
    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


RESUME_LINES = [
    "Asha Rao - Backend Engineer",
    "asha.rao@example.com | +91 98765 43210 | linkedin.com/in/asharao",
    "EXPERIENCE",
    "Backend Engineer, Acme Payments (2022 - 2024)",
    "- Built a payments reconciliation service in Python and PostgreSQL handling 2M records a day",
    "- Led the migration of cron jobs to Kubernetes with two teammates",
    "PROJECTS",
    "Placement Portal (college) - React, Node.js, Redis caching for the jobs page",
    "LEADERSHIP",
    "Coding club lead, organised weekly sessions for 40 students",
    "SKILLS: Python, PostgreSQL, Kubernetes, React, Node.js, Redis",
]
