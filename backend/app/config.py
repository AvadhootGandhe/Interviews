"""Settings, read from environment variables or backend/.env.

Change models and timings here (via env) and nowhere else.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Any LiteLLM model string: anthropic/..., openai/..., ollama/llama3, etc.
    interviewer_model: str = "anthropic/claude-sonnet-5-5"
    evaluator_model: str | None = None  # defaults to interviewer_model
    report_model: str | None = None  # defaults to evaluator_model
    resume_model: str | None = None  # parses uploaded resumes; defaults to evaluator_model
    # Optional key per agent. Empty: the provider key from the env (e.g. GEMINI_API_KEY).
    # The report and resume parser use the evaluator's key.
    interviewer_api_key: str | None = None
    evaluator_api_key: str | None = None

    interviewer_temperature: float = 0.7
    evaluator_temperature: float = 0.0
    report_temperature: float = 0.2

    interview_minutes: float = 30
    final_window_minutes: float = 8
    pass_threshold: float = 3.5
    min_follow_ups: int = 1  # every main question gets at least this many probes
    max_follow_ups: int = 2
    max_derived_chain: int = 2
    # Disrespectful or deliberately off-topic replies: warnings until this many, then the end.
    max_conduct_strikes: int = 3

    # Voice (Deepgram). No key means voice is off and the app is a text chat.
    deepgram_api_key: str | None = None
    deepgram_base_url: str = "https://api.deepgram.com"
    stt_model: str = "nova-3"
    stt_language: str = "en"
    tts_model: str = "aura-2-hera-en"
    voice_silence_ms: int = 2500  # silence after you speak before the answer is sent

    reference_file: Path = BASE_DIR / "data" / "reference.json"
    behavioral_bank_file: Path = BASE_DIR / "data" / "behavioral_bank.json"
    technical_reference_file: Path = BASE_DIR / "data" / "technical_reference.json"  # resume mode only
    sessions_dir: Path = BASE_DIR / "sessions"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Accounts and saved interviews (MongoDB). No URI: no accounts, JSON files in sessions_dir.
    mongodb_uri: str | None = None
    mongodb_db: str = "ai_interview"
    # Secure sign-in cookie. Unset: Secure everywhere except http://localhost (local dev).
    cookie_secure: bool | None = None

    # Vercel sets VERCEL=1. Behind it, the client IP comes from x-real-ip / x-forwarded-for,
    # which Vercel overwrites. Elsewhere, trust those headers only behind your own proxy.
    vercel: bool = False
    trust_proxy_headers: bool | None = None
    api_docs: bool = False  # /api/docs and /api/openapi.json, for local development only

    @model_validator(mode="after")
    def _fill_and_check(self) -> "Settings":
        self.deepgram_api_key = (self.deepgram_api_key or "").strip() or None
        self.interviewer_api_key = (self.interviewer_api_key or "").strip() or None
        self.evaluator_api_key = (self.evaluator_api_key or "").strip() or None
        self.mongodb_uri = (self.mongodb_uri or "").strip() or None
        if not self.evaluator_model:
            self.evaluator_model = self.interviewer_model
        if not self.report_model:
            self.report_model = self.evaluator_model
        if not self.resume_model:
            self.resume_model = self.evaluator_model
        if not 0 < self.final_window_minutes < self.interview_minutes:
            raise ValueError("FINAL_WINDOW_MINUTES must be between 0 and INTERVIEW_MINUTES")
        if not 0 <= self.min_follow_ups <= self.max_follow_ups:
            raise ValueError("MIN_FOLLOW_UPS must be between 0 and MAX_FOLLOW_UPS")
        if self.max_follow_ups < 0 or self.max_derived_chain < 0:
            raise ValueError("MAX_FOLLOW_UPS and MAX_DERIVED_CHAIN must be >= 0")
        if self.max_conduct_strikes < 1:
            raise ValueError("MAX_CONDUCT_STRIKES must be >= 1")
        return self

    @property
    def trusts_proxy(self) -> bool:
        return self.vercel if self.trust_proxy_headers is None else self.trust_proxy_headers

    @property
    def total_seconds(self) -> float:
        return self.interview_minutes * 60

    @property
    def final_window_seconds(self) -> float:
        return self.final_window_minutes * 60


@lru_cache
def get_settings() -> Settings:
    # LiteLLM reads provider keys (ANTHROPIC_API_KEY, ...) from os.environ, so
    # export the keys that live only in backend/.env.
    load_dotenv(BASE_DIR / ".env", override=False)
    return Settings()
