import os
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Tests never touch a real database: backend/.env may point MONGODB_URI at Atlas,
# and get_settings() loads .env without overriding what is already set.
os.environ["MONGODB_URI"] = ""

from app.config import Settings  # noqa: E402
from app.question_bank import QuestionBank  # noqa: E402


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def grades(value: int = 4, **overrides) -> dict:
    """An evaluator JSON reply. All pillars = value unless overridden."""
    data = {
        "trustworthiness": value, "clarity": value, "correctness": value, "depth": value,
        "gaps": [], "weakest_pillar": "correctness", "follow_up_angle": "",
        "derived_question": None, "topic": "general", "off_topic": False,
    }
    data.update(overrides)
    return data


ALL = 15  # all four levels
DATA = {
    "Acme": {
        "Backend": {
            "dsa": [["Q-array vs list?", ALL]],
            "system-design": [["Q-design a cache?", ALL]],
            "behavioral": [["Q-conflict story?", ALL]],
            "dbms": [["Q-sql index?", ALL]],
        },
        "DevOps": {"docker": [["Q-what is a container?", ALL]]},
    },
    "Zeta": {"Backend": {"sql": [["Q-joins?", 2]]}},  # SDE-1 only
    "General": {"Backend": {"sql": [["Q-general sql?", ALL]]}},
}


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def bank() -> QuestionBank:
    return QuestionBank(DATA)


@pytest.fixture
def block(bank):
    return bank.block("Acme", "Backend", "SDE-1")


@pytest.fixture
def rng() -> random.Random:
    return random.Random(1)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        _env_file=None, deepgram_api_key=None,  # tests never use the real backend/.env keys
        mongodb_uri=None,  # and never reach a real database
        cookie_secure=False,  # the test client talks plain http to "testserver"
        interviewer_model="fake/model", sessions_dir=tmp_path / "sessions",
        interview_minutes=30, final_window_minutes=8,
    )
