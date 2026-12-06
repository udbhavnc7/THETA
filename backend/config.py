"""
Application configuration loaded from environment variables.

All secrets (API keys, database credentials, JWT signing key) are sourced
exclusively from environment variables or a .env file — never from source
code — satisfying Requirement 17.6.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ── Database ──────────────────────────────────────────────────────────────
    DATABASE_URL: str  # async PostgreSQL DSN, e.g. postgresql+asyncpg://...

    # ── Cache / Broker ────────────────────────────────────────────────────────
    REDIS_URL: str  # e.g. redis://localhost:6379/0

    # ── AI Provider ───────────────────────────────────────────────────────────
    ANTHROPIC_API_KEY: str

    # ── Authentication ────────────────────────────────────────────────────────
    SECRET_KEY: str  # cryptographically random string used to sign JWTs
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── SEC EDGAR ─────────────────────────────────────────────────────────────
    # Required by SEC fair-access policy; format: "AppName/Version (email)"
    EDGAR_USER_AGENT: str = "THETA-Platform/1.0 (contact@theta.example)"

    # ── CORS ──────────────────────────────────────────────────────────────────
    # Allowed origins for the FastAPI CORS middleware
    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # ── Runtime ───────────────────────────────────────────────────────────────
    DEBUG: bool = False
    ENVIRONMENT: str = "development"


# Module-level singleton — import this everywhere instead of constructing
# Settings() multiple times.
settings = Settings()
