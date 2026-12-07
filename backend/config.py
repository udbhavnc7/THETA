"""
Application configuration loaded from environment variables.

All secrets (API keys, database credentials, JWT signing key) are sourced
exclusively from environment variables or a .env file — never from source
code — satisfying Requirement 17.6.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ── Database ──────────────────────────────────────────────────────────────
    DATABASE_URL: str  # async PostgreSQL DSN, e.g. postgresql+asyncpg://...

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        """Accept managed-database URLs and add the asyncpg driver.

        Render (and most managed Postgres providers) hand out URLs such as
        ``postgresql://user:pass@host/db`` or the legacy ``postgres://``
        form.  SQLAlchemy's async engine requires the explicit driver
        ``postgresql+asyncpg://``; normalise it here so the platform works
        unchanged in local Docker and on Render.
        """
        if not value:
            return value
        if value.startswith("postgres://"):
            value = "postgresql://" + value[len("postgres://"):]
        if value.startswith("postgresql://"):
            value = "postgresql+asyncpg://" + value[len("postgresql://"):]
        return value

    # ── Cache / Broker ────────────────────────────────────────────────────────
    REDIS_URL: str  # e.g. redis://localhost:6379/0

    # ── AI Provider ───────────────────────────────────────────────────────────
    # One of: auto | groq | gemini | anthropic | mock
    #   auto      → Groq when a Groq key is present, else Gemini, else Anthropic,
    #               else mock
    #   groq      → Groq via its OpenAI-compatible endpoint (free tier)  [default]
    #   gemini    → Google Gemini via its OpenAI-compatible endpoint (free tier)
    #   anthropic → Anthropic Claude Messages API (fallback only)
    #   mock      → deterministic in-process responses (no network, no key)
    LLM_PROVIDER: Literal["auto", "groq", "gemini", "anthropic", "mock"] = "auto"

    # Groq (primary provider — replaces Claude). Free key: https://console.groq.com/keys
    # Add it to the repository-root `.env` locally, or to the Render service's
    # Environment settings in production. Never commit a real key.
    GROQ_API_KEY: str | None = None
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    # Free-tier GPT-OSS limit. The client paces requests against this rolling
    # window and adjusts automatically if Groq advertises a different value.
    GROQ_TPM_LIMIT: int = 8000

    GEMINI_API_KEY: str | None = None
    # Google also documents GOOGLE_API_KEY as the conventional env var name.
    GOOGLE_API_KEY: str | None = None
    # Stable, free-tier model recommended by Google for new projects.  The
    # former default (gemini-2.0-flash) was shut down and must not be used.
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta/openai"

    ANTHROPIC_API_KEY: str | None = None
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-20240620"

    # Shared LLM HTTP behaviour
    LLM_TIMEOUT_SECONDS: float = 90.0
    LLM_MAX_RETRIES: int = 3
    LLM_MAX_OUTPUT_TOKENS: int = 4096

    # Maximum number of filing-section characters sent to an agent.  Gemini's
    # free tier has a generous context window, but keeping prompts bounded
    # controls latency and cost on every provider.
    MAX_FILING_CONTEXT_CHARS: int = 48_000

    @model_validator(mode="after")
    def _promote_google_api_key(self) -> "Settings":
        """Treat ``GOOGLE_API_KEY`` as a synonym for ``GEMINI_API_KEY``."""
        if not self.GEMINI_API_KEY and self.GOOGLE_API_KEY:
            self.GEMINI_API_KEY = self.GOOGLE_API_KEY
        return self

    # ── Authentication ────────────────────────────────────────────────────────
    SECRET_KEY: str  # cryptographically random string used to sign JWTs
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── SEC EDGAR ─────────────────────────────────────────────────────────────
    # Required by SEC fair-access policy; format: "AppName/Version (email)"
    EDGAR_USER_AGENT: str = "THETA-Platform/1.0 (contact@theta.example)"

    # ── CORS ──────────────────────────────────────────────────────────────────
    # Allowed origins for the FastAPI CORS middleware.  The env var is read as
    # a plain string ("http://a,http://b" or a JSON array string) so that
    # pydantic-settings never attempts to JSON-decode it into a list (which
    # crashes startup with a SettingsError on Render).  ``CORS_ORIGINS`` below
    # exposes it as a list for the FastAPI middleware.
    CORS_ORIGINS_RAW: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        validation_alias="CORS_ORIGINS",
    )

    @property
    def CORS_ORIGINS(self) -> list[str]:
        text = (self.CORS_ORIGINS_RAW or "").strip()
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        return [part.strip() for part in text.split(",") if part.strip()]

    # Optional regex for additional origins (e.g. https://.*\.onrender\.com)
    CORS_ORIGIN_REGEX: str | None = None

    # ── Runtime ───────────────────────────────────────────────────────────────
    DEBUG: bool = False
    ENVIRONMENT: str = "development"
    # Keep OpenAPI docs available in production when explicitly enabled.
    ENABLE_DOCS: bool = False
    # Run the debate inline (FastAPI BackgroundTasks) if the Celery broker is
    # unavailable.  This makes local development work without Redis while
    # production still uses the Celery worker.
    RUN_DEBATE_INLINE_FALLBACK: bool = True


# Module-level singleton — import this everywhere instead of constructing
# Settings() multiple times.
settings = Settings()
