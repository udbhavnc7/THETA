"""
Alembic environment configuration for the THETA backend.

This file is executed by Alembic when running ``alembic upgrade``,
``alembic downgrade``, or ``alembic revision --autogenerate``.

Async support
-------------
SQLAlchemy 2 / asyncpg requires running migrations through the *sync*
``run_migrations_online`` wrapper that calls the async variant via
``asyncio.run``.  The pattern used here is the officially recommended
approach from the Alembic docs.
"""

import asyncio
import os
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context

# ---------------------------------------------------------------------------
# Load .env so that DATABASE_URL is available when running Alembic from the
# command line without a fully configured shell environment.
# ---------------------------------------------------------------------------
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass  # python-dotenv is optional; CI/CD sets env vars directly.

# ---------------------------------------------------------------------------
# Import Base and all model modules so that Base.metadata is populated.
# Each model file must be imported here (or imported transitively) for
# autogenerate to detect new tables.
# ---------------------------------------------------------------------------
# ``database`` must be importable from this file; Alembic adds the
# ``script_location``'s parent (backend/) to sys.path automatically when
# ``prepend_sys_path = .`` is set in alembic.ini.
from database import Base  # noqa: E402  (import after dotenv setup)

# Phase 1 models — imported so that Base.metadata contains all table definitions
# and autogenerate can detect them.
from companies.models import Company, Security  # noqa: F401
from filings.models import Filing, FilingSection  # noqa: F401
from financial_data.models import FinancialFact, FinancialCalculation  # noqa: F401

# Phase 3/4 models — snapshots, analyses, agent runs, claims, theses.
from research.models import (  # noqa: F401
    AgentRun,
    Claim,
    DebateMessage,
    EvidenceReference,
    JudgeReport,
    ModelVersion,
    ResearchAnalysis,
    ResearchSnapshot,
    VerificationResult,
)
from theses.models import Thesis, ThesisAssumption, ThesisVersion  # noqa: F401

# Phase 5/6/7 models - monitoring, evaluation, and user accounts.
from monitoring.models import (  # noqa: F401
    FilingTracker,
    UserAlert,
    Watchlist,
    WatchlistItem,
)
from evaluation.models import (  # noqa: F401
    EvaluationRun,
    EvaluationScenario,
    ModelEvaluationMetric,
    ThesisOutcome,
    VerificationHistory,
)
from auth.models import User  # noqa: F401

# ---------------------------------------------------------------------------
# Alembic Config object (gives access to alembic.ini values).
# ---------------------------------------------------------------------------
config = context.config

# Inject DATABASE_URL into the config so that the ``%(DATABASE_URL)s``
# placeholder in alembic.ini is resolved.  Prefer the validated Settings
# object: it normalises managed-database URLs (e.g. Render's
# ``postgresql://``) to the asyncpg driver required by the async engine.
try:
    from config import settings as _settings

    database_url = _settings.DATABASE_URL
except Exception:  # pragma: no cover - fallback for partially configured envs
    database_url = os.environ.get("DATABASE_URL")

if database_url:
    if database_url.startswith("postgres://"):
        database_url = "postgresql://" + database_url[len("postgres://"):]
    if database_url.startswith("postgresql://"):
        database_url = (
            "postgresql+asyncpg://" + database_url[len("postgresql://"):]
        )
    config.set_main_option("sqlalchemy.url", database_url)

# Set up Python logging from alembic.ini.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Target metadata for --autogenerate support.
target_metadata = Base.metadata


# ---------------------------------------------------------------------------
# Offline migrations (no live DB connection required)
# ---------------------------------------------------------------------------


def run_migrations_offline() -> None:
    """
    Run migrations in 'offline' mode.

    Emits SQL to stdout or a file without connecting to the database.
    Useful for generating migration scripts to review before applying.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


# ---------------------------------------------------------------------------
# Online migrations (async engine)
# ---------------------------------------------------------------------------


async def run_async_migrations() -> None:
    """Create an async engine and run all pending migrations."""
    connectable = create_async_engine(
        config.get_main_option("sqlalchemy.url"),
        poolclass=pool.NullPool,  # Each Alembic run uses a fresh connection.
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def do_run_migrations(connection) -> None:  # type: ignore[type-arg]
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Entry point for online (connected) migrations."""
    asyncio.run(run_async_migrations())


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
