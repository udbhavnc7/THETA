"""
Root pytest configuration for the THETA backend test suite.

Provides a minimal environment so tests can import the FastAPI application
without a live database, Redis, or external API keys.
"""
import os

# Set required environment variables before any module-level imports trigger
# pydantic-settings validation.  These values are never used for real I/O in
# unit tests — they only satisfy the Settings model's required-field checks.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("SECRET_KEY", "test-secret-key-32-chars-minimum!")
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("DEBUG", "true")
