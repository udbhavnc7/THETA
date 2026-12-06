"""
SQLAlchemy async engine, session factory, and declarative base.

Also provides a *synchronous* engine and session factory for use in Celery
tasks, which run outside an async event loop.

Usage
-----
- Import ``engine`` when you need a raw async connection (e.g. Alembic env.py).
- Import ``AsyncSessionLocal`` to create ad-hoc sessions in tests or scripts.
- Inject ``get_db`` as a FastAPI dependency to get a managed AsyncSession.
- Import ``Base`` in every model module and let Alembic discover them via
  ``target_metadata = Base.metadata``.
- Import ``SyncSessionLocal`` inside Celery tasks where async is unavailable.
- Import ``get_sync_db`` as a context manager in Celery task helpers.

Requirement 6.2 — all database writes go through these shared objects so that
row-level metadata (timestamps, source references) is consistently enforced by
the ORM layer.
"""

from collections.abc import AsyncGenerator, Generator
from contextlib import contextmanager

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from config import settings

# ---------------------------------------------------------------------------
# Async engine (FastAPI / asyncio)
# ---------------------------------------------------------------------------
# echo=False in production; flip to True (or use DEBUG env var) locally.
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    # Keep a small pool — Celery workers each create their own engine instance.
    pool_pre_ping=True,
)

# ---------------------------------------------------------------------------
# Async session factory (FastAPI / asyncio)
# ---------------------------------------------------------------------------
# expire_on_commit=False keeps ORM objects usable after the session commits,
# which is important for returning Pydantic-serialisable objects from
# endpoint handlers without an active session.
AsyncSessionLocal = async_sessionmaker(
    engine,
    expire_on_commit=False,
)

# ---------------------------------------------------------------------------
# Sync engine (Celery tasks — psycopg2)
# ---------------------------------------------------------------------------
# Celery tasks run in a standard (non-async) Python thread.  We derive a
# synchronous DSN by replacing the asyncpg driver with psycopg2.
# e.g. "postgresql+asyncpg://user:pass@host/db"
#   → "postgresql+psycopg2://user:pass@host/db"
_sync_database_url: str = settings.DATABASE_URL.replace(
    "postgresql+asyncpg://", "postgresql+psycopg2://"
).replace(
    "postgresql+asyncpg:", "postgresql+psycopg2:"
)

# The sync engine is created lazily so that the module can be imported in
# environments where psycopg2 is not installed (e.g. during FastAPI startup
# on a container that only has asyncpg).  ``_get_sync_engine()`` is called
# the first time ``get_sync_db()`` is used, which only happens inside Celery
# worker processes that have psycopg2-binary installed.
_sync_engine = None


def _get_sync_engine():
    """Return (or lazily create) the synchronous SQLAlchemy engine."""
    global _sync_engine
    if _sync_engine is None:
        from sqlalchemy import create_engine as _create_engine

        _sync_engine = _create_engine(
            _sync_database_url,
            echo=settings.DEBUG,
            pool_pre_ping=True,
            # Each Celery worker process keeps its own connection pool.
            pool_size=5,
            max_overflow=10,
        )
    return _sync_engine


# Public alias used by Celery tasks and tests that import the engine directly.
# Returns the engine on first access; subsequent accesses return the same object.
class _SyncEngineProxy:
    """Thin proxy so ``sync_engine.connect()`` etc. work transparently."""

    def __getattr__(self, name):  # type: ignore[override]
        return getattr(_get_sync_engine(), name)


sync_engine = _SyncEngineProxy()

# ---------------------------------------------------------------------------
# Sync session factory (Celery tasks)
# ---------------------------------------------------------------------------
# ``SyncSessionLocal`` is built on first call for the same lazy-load reason.
_SyncSessionLocal = None


def _get_sync_session_factory():
    global _SyncSessionLocal
    if _SyncSessionLocal is None:
        _SyncSessionLocal = sessionmaker(
            bind=_get_sync_engine(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _SyncSessionLocal


class _SyncSessionLocalProxy:
    """Proxy so ``SyncSessionLocal()`` creates a session transparently."""

    def __call__(self):
        return _get_sync_session_factory()()


SyncSessionLocal = _SyncSessionLocalProxy()

# ---------------------------------------------------------------------------
# Declarative base
# ---------------------------------------------------------------------------
# All ORM model classes inherit from this Base.  Alembic reads
# ``Base.metadata`` to generate migration scripts.
Base = declarative_base()

# ---------------------------------------------------------------------------
# FastAPI dependency (async)
# ---------------------------------------------------------------------------


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    Yield a database session for the duration of a single HTTP request.

    On success the session is committed and closed automatically.
    On any exception the session is rolled back before the exception
    propagates, leaving the database in a consistent state.

    Example::

        @router.get("/items/{id}")
        async def read_item(db: AsyncSession = Depends(get_db)):
            ...
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# Sync context manager (Celery tasks)
# ---------------------------------------------------------------------------


@contextmanager
def get_sync_db() -> Generator[Session, None, None]:
    """
    Yield a synchronous SQLAlchemy session for use inside Celery tasks.

    Commits on clean exit, rolls back on exception, always closes.

    Example::

        with get_sync_db() as db:
            company = db.query(Company).filter_by(id=company_id).first()
    """
    session: Session = _get_sync_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


__all__ = [
    "engine",
    "AsyncSessionLocal",
    "sync_engine",
    "SyncSessionLocal",
    "Base",
    "get_db",
    "get_sync_db",
]
