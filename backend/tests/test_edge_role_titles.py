"""Edge cases for real job titles: company families, sub-brands, spelling variants and fallbacks."""
import pytest

from app.role_titles import _FAMILY_TITLES, INDUSTRY_TITLE, job_title

KEYS = list(INDUSTRY_TITLE)


@pytest.mark.parametrize("company,family", [
    ("Amazon", "amazon"), ("AWS", "amazon"), ("AWS Bedrock", "amazon"), ("AWS-RDS", "amazon"), ("aws_sagemaker", "amazon"),
    ("Google", "google"), ("Google-Cloud", "google"), ("Google-DeepMind", "google"), ("DeepMind", "google"),
    ("Meta", "meta"), ("Facebook", "meta"), ("Meta Platforms", "meta"),
    ("Microsoft", "microsoft"), ("Microsoft Azure", "microsoft"),
])
@pytest.mark.parametrize("key", KEYS)
def test_every_family_and_sub_brand_uses_its_titles(company, family, key):
    assert job_title(company, key) == _FAMILY_TITLES[family][key]


@pytest.mark.parametrize("company", ["AMAZON", "amazon", "  Amazon  ", "\tAWS\tBedrock", "aWs-EMR"])
def test_case_and_whitespace_do_not_matter(company):
    assert job_title(company, "Backend") == "Software Development Engineer"


@pytest.mark.parametrize("company", [
    "Acme", "General", "", "   ", "Metabase", "Amazonia", "Googler Inc", "Microsoftware", "Netflix",
])
@pytest.mark.parametrize("key", KEYS)
def test_unknown_companies_use_industry_titles(company, key):
    assert job_title(company, key) == INDUSTRY_TITLE[key]


def test_every_family_covers_every_key():
    for titles in _FAMILY_TITLES.values():
        assert set(titles) == set(INDUSTRY_TITLE)
        assert all(t.strip() == t and t for t in titles.values())


@pytest.mark.parametrize("company", ["Acme", "Amazon"])
def test_unknown_or_wrong_case_key_falls_back_to_itself(company):
    assert job_title(company, "Frontend") == "Frontend"
    assert job_title(company, "backend") == "backend"  # keys are exact; resolve() makes them canonical
    assert job_title(company, "") == ""


def test_family_titles_differ_from_raw_keys():
    for company in ("Amazon", "Google", "Meta", "Microsoft", "Acme"):
        assert job_title(company, "AIOps") != "AIOps"
        assert job_title(company, "Backend") != "Backend"


@pytest.mark.xfail(strict=True, reason="BUG: '<Product>/<Company>' and '<Product>-<Company>' names in reference.json "
                                       "(e.g. 'Spanner/Google', 'Redshift-AWS', 'Instagram/Meta') miss the family titles")
@pytest.mark.parametrize("company,family", [
    ("Spanner/Google", "google"), ("Redshift-AWS", "amazon"), ("Instagram/Meta", "meta"),
    ("Azure/Microsoft", "microsoft"), ("GoogleCloud", "google"),
])
def test_product_slash_company_names_use_the_family(company, family):
    assert job_title(company, "DevOps") == _FAMILY_TITLES[family]["DevOps"]
