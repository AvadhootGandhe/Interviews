"""Edge cases for app/config.py: defaults, env overrides and validation."""
import pytest
from pydantic import ValidationError
from pydantic_settings import SettingsError

from app.config import Settings

ENV_VARS = [
    "INTERVIEWER_MODEL", "EVALUATOR_MODEL", "REPORT_MODEL", "RESUME_MODEL",
    "INTERVIEWER_API_KEY", "EVALUATOR_API_KEY", "DEEPGRAM_API_KEY",
    "INTERVIEW_MINUTES", "FINAL_WINDOW_MINUTES", "PASS_THRESHOLD",
    "MIN_FOLLOW_UPS", "MAX_FOLLOW_UPS", "MAX_DERIVED_CHAIN", "VOICE_SILENCE_MS",
    "TTS_MODEL", "CORS_ORIGINS",
]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Never read the developer's real env or backend/.env."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def make(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_defaults():
    s = make()
    assert s.interviewer_model == "anthropic/claude-sonnet-5-5"
    assert s.evaluator_model == s.report_model == s.resume_model == s.interviewer_model
    assert s.interviewer_api_key is None and s.evaluator_api_key is None and s.deepgram_api_key is None
    assert (s.interview_minutes, s.final_window_minutes) == (30, 8)
    assert (s.min_follow_ups, s.max_follow_ups, s.max_derived_chain) == (1, 2, 2)
    assert s.pass_threshold == 3.5
    assert s.tts_model == "aura-2-hera-en"
    assert s.total_seconds == 1800 and s.final_window_seconds == 480


def test_model_fallback_chain():
    s = make(interviewer_model="a/x", evaluator_model="b/y")
    assert (s.evaluator_model, s.report_model, s.resume_model) == ("b/y", "b/y", "b/y")
    s = make(interviewer_model="a/x", report_model="c/z")
    assert (s.evaluator_model, s.report_model, s.resume_model) == ("a/x", "c/z", "a/x")
    s = make(interviewer_model="a/x", evaluator_model="", report_model="")
    assert s.evaluator_model == s.report_model == "a/x"  # empty string means "not set"


@pytest.mark.parametrize("field", ["deepgram_api_key", "interviewer_api_key", "evaluator_api_key"])
@pytest.mark.parametrize("value", ["", "   ", "\t\n"])
def test_blank_keys_become_none(field, value):
    assert getattr(make(**{field: value}), field) is None


def test_keys_are_trimmed():
    s = make(deepgram_api_key="  dg-key \n", evaluator_api_key=" ev ")
    assert s.deepgram_api_key == "dg-key" and s.evaluator_api_key == "ev"


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("INTERVIEWER_MODEL", "gemini/flash")
    monkeypatch.setenv("INTERVIEW_MINUTES", "45")
    monkeypatch.setenv("FINAL_WINDOW_MINUTES", "10.5")
    monkeypatch.setenv("MAX_FOLLOW_UPS", "3")
    monkeypatch.setenv("VOICE_SILENCE_MS", "1200")
    monkeypatch.setenv("CORS_ORIGINS", '["https://app.test"]')
    s = make()
    assert s.interviewer_model == s.evaluator_model == "gemini/flash"
    assert s.interview_minutes == 45 and s.final_window_minutes == 10.5
    assert s.max_follow_ups == 3 and s.voice_silence_ms == 1200
    assert s.cors_origins == ["https://app.test"]
    assert s.total_seconds == 2700


def test_env_names_are_case_insensitive(monkeypatch):
    monkeypatch.setenv("interviewer_model", "lower/case")
    assert make().interviewer_model == "lower/case"


@pytest.mark.parametrize("name,value", [
    ("INTERVIEW_MINUTES", "thirty"),
    ("FINAL_WINDOW_MINUTES", ""),
    ("MIN_FOLLOW_UPS", "1.5"),
    ("MAX_FOLLOW_UPS", "two"),
    ("PASS_THRESHOLD", "high"),
    ("VOICE_SILENCE_MS", "fast"),
    ("CORS_ORIGINS", "not-json"),
])
def test_bad_numeric_env_values_fail_loudly(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises((ValidationError, SettingsError)):
        make()


@pytest.mark.parametrize("kw", [
    {"final_window_minutes": 0},
    {"final_window_minutes": -1},
    {"final_window_minutes": 30},            # equal to the interview
    {"final_window_minutes": 31},
    {"interview_minutes": 0},
    {"interview_minutes": -5},
    {"min_follow_ups": -1},
    {"min_follow_ups": 3, "max_follow_ups": 2},
    {"max_follow_ups": -1, "min_follow_ups": 0},
    {"max_derived_chain": -1},
])
def test_invalid_combinations_are_rejected(kw):
    with pytest.raises(ValidationError):
        make(**kw)


@pytest.mark.parametrize("kw", [
    {"final_window_minutes": 0.01},
    {"final_window_minutes": 29.99},
    {"min_follow_ups": 0, "max_follow_ups": 0},
    {"min_follow_ups": 2, "max_follow_ups": 2},
    {"max_derived_chain": 0},
])
def test_boundary_combinations_are_allowed(kw):
    make(**kw)


def test_unknown_env_keys_are_ignored(monkeypatch):
    monkeypatch.setenv("SOME_UNRELATED_SETTING", "x")
    make()


def test_env_file_is_read(tmp_path):
    env = tmp_path / ".env"
    env.write_text("INTERVIEWER_MODEL=file/model\nDEEPGRAM_API_KEY=  \n")
    s = Settings(_env_file=env)
    assert s.interviewer_model == "file/model" and s.deepgram_api_key is None


def test_real_env_beats_env_file(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("INTERVIEWER_MODEL=file/model\n")
    monkeypatch.setenv("INTERVIEWER_MODEL", "env/model")
    assert Settings(_env_file=env).interviewer_model == "env/model"


@pytest.mark.xfail(strict=True, reason="BUG: PASS_THRESHOLD is not range-checked; a value outside 1-5 "
                                        "makes every answer weak (or none), silently changing follow-ups")
def test_pass_threshold_outside_pillar_scale_is_rejected():
    with pytest.raises(ValidationError):
        make(pass_threshold=10)
