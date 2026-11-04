"""Real job titles for the role keys in the question data.

The data groups questions under 8 generic keys ("Backend", "AIOps", ...). Those keys are
only for looking up reference questions. Candidates see, and the interviewer uses, the
title the company actually hires for: "Software Development Engineer" at Amazon,
"Production Engineer" at Meta, "Backend Engineer" elsewhere.
"""
from __future__ import annotations

import re

# Standard industry titles, used when a company has no known naming of its own.
INDUSTRY_TITLE = {
    "Backend": "Backend Engineer",
    "Fullstack": "Full Stack Engineer",
    "DevOps": "DevOps Engineer",
    "AI Engineer": "AI Engineer",
    "ML Engineer": "Machine Learning Engineer",
    "Database Developer": "Database Engineer",
    "Data Engineer": "Data Engineer",
    "AIOps": "MLOps Engineer",
}

# Companies with their own well-known title conventions. Sub-brands share them
# ("AWS Bedrock", "Google-Cloud", "Facebook").
_FAMILY_TITLES = {
    "amazon": {
        "Backend": "Software Development Engineer",
        "Fullstack": "Software Development Engineer, Full Stack",
        "DevOps": "Systems Development Engineer",
        "AI Engineer": "Software Development Engineer, AI/ML",
        "ML Engineer": "Machine Learning Engineer",
        "Database Developer": "Database Engineer",
        "Data Engineer": "Data Engineer",
        "AIOps": "Software Development Engineer, ML Infrastructure",
    },
    "google": {
        "Backend": "Software Engineer, Backend",
        "Fullstack": "Software Engineer, Full Stack",
        "DevOps": "Site Reliability Engineer",
        "AI Engineer": "Software Engineer, AI/ML",
        "ML Engineer": "Software Engineer, Machine Learning",
        "Database Developer": "Software Engineer, Databases",
        "Data Engineer": "Data Engineer",
        "AIOps": "Site Reliability Engineer, Machine Learning",
    },
    "meta": {
        "Backend": "Software Engineer, Infrastructure",
        "Fullstack": "Software Engineer, Product",
        "DevOps": "Production Engineer",
        "AI Engineer": "Software Engineer, AI",
        "ML Engineer": "Software Engineer, Machine Learning",
        "Database Developer": "Production Engineer, Databases",
        "Data Engineer": "Data Engineer",
        "AIOps": "Production Engineer, AI Infrastructure",
    },
    "microsoft": {
        "Backend": "Software Engineer, Backend",
        "Fullstack": "Software Engineer, Full Stack",
        "DevOps": "Site Reliability Engineer",
        "AI Engineer": "Software Engineer, AI",
        "ML Engineer": "Machine Learning Engineer",
        "Database Developer": "Software Engineer, Databases",
        "Data Engineer": "Data Engineer",
        "AIOps": "Software Engineer, AI Infrastructure",
    },
}

_FAMILY_OF = {
    "amazon": "amazon", "aws": "amazon",
    "google": "google", "deepmind": "google",
    "meta": "meta", "facebook": "meta",
    "microsoft": "microsoft",
}


def _family(company: str) -> str | None:
    first = re.split(r"[\s\-_]+", company.strip().lower(), maxsplit=1)[0]
    return _FAMILY_OF.get(first)


def job_title(company: str, role: str) -> str:
    """The title shown for this role at this company (the role key if it is unknown)."""
    family = _family(company)
    if family and role in _FAMILY_TITLES[family]:
        return _FAMILY_TITLES[family][role]
    return INDUSTRY_TITLE.get(role, role)
