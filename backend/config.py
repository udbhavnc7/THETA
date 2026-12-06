"""
Application configuration loaded from environment variables.

All secrets (API keys, database credentials, JWT signing key) are sourced
exclusively from environment variables or a .env file — never from source
code — satisfying Requirement 17.6.
"""

from pydantic import field_validator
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
    # Optional regex for additional origins (e.g. https://.*\.onrender\.com)
    CORS_ORIGIN_REGEX: str | None = None

    # ── Runtime ───────────────────────────────────────────────────────────────
    DEBUG: bool = False
    ENVIRONMENT: str = "development"
    # Keep OpenAPI docs available in production when explicitly enabled.
    ENABLE_DOCS: bool = False


# Module-level singleton — import this everywhere instead of constructing
# Settings() multiple times.
settings = Settings()
