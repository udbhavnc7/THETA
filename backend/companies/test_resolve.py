"""
Unit tests for POST /api/v1/companies/resolve and the underlying service.

Coverage
--------
- Happy path: new company created; CIK normalised; Security row created when
  ticker is provided.
- Idempotency: second resolve with the same CIK returns the existing record
  without creating a duplicate; ``created`` flag is False.
- No-ticker path: company created without a Security row.
- Ticker normalised to uppercase on Security creation (Requirement 1.5).
- CIK normalisation: short CIK padded to 10 digits.
- Existing company returned immediately with its persisted data.
- Ingest task enqueued on creation; NOT re-enqueued on subsequent resolve.
- Response schema includes all required fields (id, cik, name, sector,
  industry, hq, exchange, ticker, created_at).
- 422 when CIK or name is missing from the request body.

Design notes
------------
All tests use an in-process SQLite database via SQLAlchemy's async ``aiosqlite``
driver so they run without a live PostgreSQL instance.  SQLite does not support
all PostgreSQL-specific column types (e.g. UUID as a native type), so we
configure the engine with ``native_enum=False`` and use ``String`` for UUID
columns via the ORM ``default`` / ``server_default`` combination defined in
``companies/models.py``.

The ``AsyncSession`` is created directly (not through FastAPI's ``get_db``
dependency) for service-level tests, while the router tests use FastAPI's
``TestClient`` with a monkey-patched DB session.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch, call

import pytest
import pytest_asyncio
from sqlalchemy import event, MetaData, Table
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool

# Import the models we need so their tables are on Base.metadata.
from companies.models import Company, Security
from companies.service import get_or_create_company, get_primary_ticker


# ---------------------------------------------------------------------------
# In-process async SQLite fixture
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def async_session():
    """
    Yield a fully isolated async SQLAlchemy session backed by an in-memory
    SQLite database.  Only the ``companies`` and ``securities`` tables are
    created so that JSONB columns in other modules do not block SQLite schema
    generation.
    """
    from sqlalchemy import Column, String, Boolean, Text
    from sqlalchemy.orm import declarative_base
    import uuid

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )

    # Build a minimal metadata with only the two tables we need.
    # We re-use the ORM classes' table definitions by reflecting them into
    # a fresh MetaData that uses plain JSON instead of JSONB.
    from sqlalchemy import MetaData as MD, inspect

    # We create only the two tables the service touches.
    async with engine.begin() as conn:
        # companies
        await conn.execute(
            __import__("sqlalchemy", fromlist=["text"]).text("""
            CREATE TABLE IF NOT EXISTS companies (
                id TEXT PRIMARY KEY,
                cik TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                sector TEXT,
                industry TEXT,
                hq TEXT,
                exchange TEXT,
                ingestion_status TEXT NOT NULL DEFAULT 'pending',
                ingestion_error TEXT,
                last_ingested_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """)
        )
        # securities
        await conn.execute(
            __import__("sqlalchemy", fromlist=["text"]).text("""
            CREATE TABLE IF NOT EXISTS securities (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
                ticker TEXT NOT NULL,
                exchange TEXT,
                is_primary INTEGER NOT NULL DEFAULT 0,
                UNIQUE (ticker, exchange)
            )
            """)
        )

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session

    await engine.dispose()


# ---------------------------------------------------------------------------
# Service-level tests
# ---------------------------------------------------------------------------


class TestGetOrCreateCompany:
    """Tests for ``companies.service.get_or_create_company``."""

    @pytest.mark.asyncio
    async def test_creates_new_company(self, async_session):
        company, created = await get_or_create_company(
            db=async_session,
            cik="320193",
            name="Apple Inc.",
            ticker="AAPL",
            exchange="Nasdaq",
        )
        await async_session.commit()

        assert created is True
        assert company.name == "Apple Inc."
        assert company.exchange == "Nasdaq"

    @pytest.mark.asyncio
    async def test_cik_normalised_to_10_digits(self, async_session):
        company, created = await get_or_create_company(
            db=async_session,
            cik="320193",        # 6-digit raw CIK
            name="Apple Inc.",
            ticker=None,
            exchange=None,
        )
        await async_session.commit()

        assert company.cik == "0000320193"

    @pytest.mark.asyncio
    async def test_idempotent_second_call_returns_existing(self, async_session):
        # First call — creates.
        company1, created1 = await get_or_create_company(
            db=async_session,
            cik="320193",
            name="Apple Inc.",
            ticker="AAPL",
            exchange="Nasdaq",
        )
        await async_session.commit()

        # Second call with same CIK — should return existing.
        company2, created2 = await get_or_create_company(
            db=async_session,
            cik="320193",
            name="Apple Inc.",
            ticker="AAPL",
            exchange="Nasdaq",
        )

        assert created1 is True
        assert created2 is False
        assert company1.id == company2.id

    @pytest.mark.asyncio
    async def test_padded_cik_matches_unpadded(self, async_session):
        """CIK "320193" and "0000320193" must resolve to the same record."""
        company1, _ = await get_or_create_company(
            db=async_session, cik="320193", name="Apple Inc.", ticker=None, exchange=None
        )
        await async_session.commit()

        company2, created2 = await get_or_create_company(
            db=async_session, cik="0000320193", name="Apple Inc.", ticker=None, exchange=None
        )

        assert created2 is False
        assert company1.id == company2.id

    @pytest.mark.asyncio
    async def test_security_row_created_with_ticker(self, async_session):
        company, created = await get_or_create_company(
            db=async_session,
            cik="320193",
            name="Apple Inc.",
            ticker="aapl",        # lowercase — should be normalised
            exchange="Nasdaq",
        )
        await async_session.commit()

        ticker = await get_primary_ticker(async_session, company.id)
        assert ticker == "AAPL"   # Req 1.5 — ticker uppercased

    @pytest.mark.asyncio
    async def test_no_security_created_without_ticker(self, async_session):
        company, _ = await get_or_create_company(
            db=async_session,
            cik="320193",
            name="Apple Inc.",
            ticker=None,
            exchange=None,
        )
        await async_session.commit()

        ticker = await get_primary_ticker(async_session, company.id)
        assert ticker is None

    @pytest.mark.asyncio
    async def test_new_company_has_null_sector_industry_hq(self, async_session):
        """Profile fields populated later by ingest_company Celery task."""
        company, _ = await get_or_create_company(
            db=async_session, cik="789019", name="Microsoft Corporation",
            ticker="MSFT", exchange="Nasdaq"
        )
        await async_session.commit()

        assert company.sector is None
        assert company.industry is None
        assert company.hq is None

    @pytest.mark.asyncio
    async def test_different_ciks_create_separate_records(self, async_session):
        c1, _ = await get_or_create_company(
            db=async_session, cik="320193", name="Apple Inc.", ticker="AAPL", exchange="Nasdaq"
        )
        c2, _ = await get_or_create_company(
            db=async_session, cik="789019", name="Microsoft Corporation",
            ticker="MSFT", exchange="Nasdaq"
        )
        await async_session.commit()

        assert c1.id != c2.id
        assert c1.cik != c2.cik


# ---------------------------------------------------------------------------
# Router-level tests (HTTP layer)
# ---------------------------------------------------------------------------


from fastapi.testclient import TestClient
from main import app


def _make_company(
    cik: str = "0000320193",
    name: str = "Apple Inc.",
    exchange: str | None = "Nasdaq",
    sector: str | None = None,
    industry: str | None = None,
    hq: str | None = None,
) -> Company:
    """Return an unsaved Company ORM object for use in mock returns."""
    c = Company(
        id=uuid.uuid4(),
        cik=cik,
        name=name,
        sector=sector,
        industry=industry,
        hq=hq,
        exchange=exchange,
    )
    c.created_at = datetime(2024, 1, 15, 12, 0, 0)
    c.ingestion_status = "pending"
    return c


class TestResolveEndpoint:
    """HTTP-level tests for POST /api/v1/companies/resolve."""

    def _post(self, payload: dict) -> object:
        with TestClient(app) as client:
            return client.post("/api/v1/companies/resolve", json=payload)

    # ------------------------------------------------------------------
    # Happy path — new company
    # ------------------------------------------------------------------

    def test_creates_new_company_returns_200(self):
        company = _make_company()

        with (
            patch("companies.router.get_or_create_company", new_callable=AsyncMock,
                  return_value=(company, True)) as mock_create,
            patch("companies.router.get_primary_ticker", new_callable=AsyncMock,
                  return_value="AAPL"),
            patch("companies.router.get_db"),
            patch("companies.router.celery_worker_count", return_value=1),
            patch("sec_ingestion.tasks.ingest_company") as mock_task,
        ):
            mock_task.delay = MagicMock()
            resp = self._post({"cik": "320193", "name": "Apple Inc.",
                               "ticker": "AAPL", "exchange": "Nasdaq"})

        assert resp.status_code == 200
        body = resp.json()
        assert body["cik"] == company.cik
        assert body["name"] == "Apple Inc."
        assert body["ticker"] == "AAPL"
        assert body["exchange"] == "Nasdaq"
        assert "id" in body
        assert "created_at" in body

    def test_response_includes_all_required_fields(self):
        company = _make_company(sector="Technology", industry="Software", hq="Cupertino, CA")

        with (
            patch("companies.router.get_or_create_company", new_callable=AsyncMock,
                  return_value=(company, True)),
            patch("companies.router.get_primary_ticker", new_callable=AsyncMock,
                  return_value="AAPL"),
            patch("companies.router.get_db"),
            patch("companies.router.celery_worker_count", return_value=1),
            patch("sec_ingestion.tasks.ingest_company") as mock_task,
        ):
            mock_task.delay = MagicMock()
            resp = self._post({"cik": "320193", "name": "Apple Inc.",
                               "ticker": "AAPL", "exchange": "Nasdaq"})

        body = resp.json()
        for field in ("id", "cik", "name", "sector", "industry", "hq",
                      "exchange", "ticker", "created_at"):
            assert field in body, f"Missing field: {field}"
        assert body["sector"] == "Technology"
        assert body["industry"] == "Software"
        assert body["hq"] == "Cupertino, CA"

    # ------------------------------------------------------------------
    # Idempotency — existing company
    # ------------------------------------------------------------------

    def test_existing_company_returns_200_no_new_ingestion(self):
        """Second resolve returns existing record without re-enqueueing ingestion."""
        company = _make_company()

        with (
            patch("companies.router.get_or_create_company", new_callable=AsyncMock,
                  return_value=(company, False)) as mock_create,  # created=False
            patch("companies.router._company_has_sec_data", new_callable=AsyncMock,
                  return_value=True),
            patch("companies.router.get_primary_ticker", new_callable=AsyncMock,
                  return_value="AAPL"),
            patch("companies.router.get_db"),
            patch("companies.router.celery_worker_count", return_value=1),
            patch("sec_ingestion.tasks.ingest_company") as mock_task,
        ):
            mock_task.delay = MagicMock()
            resp = self._post({"cik": "320193", "name": "Apple Inc.",
                               "ticker": "AAPL", "exchange": "Nasdaq"})

        assert resp.status_code == 200
        # ingest_company.delay must NOT be called when data already exists.
        mock_task.delay.assert_not_called()

    def test_existing_empty_company_retries_ingestion(self):
        """A row created earlier without data must ingest on re-selection."""
        company = _make_company()

        with (
            patch("companies.router.get_or_create_company", new_callable=AsyncMock,
                  return_value=(company, False)),
            patch("companies.router._company_has_sec_data", new_callable=AsyncMock,
                  return_value=False),
            patch("companies.router.get_primary_ticker", new_callable=AsyncMock,
                  return_value="AAPL"),
            patch("companies.router.get_db"),
            patch("companies.router.celery_worker_count", return_value=1),
            patch("sec_ingestion.tasks.ingest_company") as mock_task,
        ):
            mock_task.delay = MagicMock()
            resp = self._post({"cik": "320193", "name": "Apple Inc.",
                               "ticker": "AAPL", "exchange": "Nasdaq"})

        assert resp.status_code == 200
        mock_task.delay.assert_called_once_with(str(company.id))

    # ------------------------------------------------------------------
    # Optional ticker / exchange
    # ------------------------------------------------------------------

    def test_resolve_without_ticker(self):
        company = _make_company(exchange=None)

        with (
            patch("companies.router.get_or_create_company", new_callable=AsyncMock,
                  return_value=(company, True)),
            patch("companies.router.get_primary_ticker", new_callable=AsyncMock,
                  return_value=None),
            patch("companies.router.get_db"),
            patch("companies.router.celery_worker_count", return_value=1),
            patch("sec_ingestion.tasks.ingest_company") as mock_task,
        ):
            mock_task.delay = MagicMock()
            resp = self._post({"cik": "320193", "name": "Apple Inc."})

        assert resp.status_code == 200
        assert resp.json()["ticker"] is None

    # ------------------------------------------------------------------
    # Ingest task enqueuing
    # ------------------------------------------------------------------

    def test_ingest_task_enqueued_on_creation(self):
        company = _make_company()

        with (
            patch("companies.router.get_or_create_company", new_callable=AsyncMock,
                  return_value=(company, True)),
            patch("companies.router.get_primary_ticker", new_callable=AsyncMock,
                  return_value="AAPL"),
            patch("companies.router.get_db"),
            patch("companies.router.celery_worker_count", return_value=1),
            patch("sec_ingestion.tasks.ingest_company") as mock_task,
        ):
            mock_task.delay = MagicMock()
            self._post({"cik": "320193", "name": "Apple Inc.",
                        "ticker": "AAPL", "exchange": "Nasdaq"})

        mock_task.delay.assert_called_once_with(str(company.id))

    def test_ingestion_runs_inline_when_no_worker(self):
        """No worker: data is fetched in-process instead of queueing forever."""
        company = _make_company()

        with (
            patch("companies.router.get_or_create_company", new_callable=AsyncMock,
                  return_value=(company, True)),
            patch("companies.router.get_primary_ticker", new_callable=AsyncMock,
                  return_value="AAPL"),
            patch("companies.router.get_db"),
            patch("companies.router.celery_worker_count", return_value=0),
            patch("companies.router._run_ingestion") as mock_inline,
            patch("sec_ingestion.tasks.ingest_company") as mock_task,
        ):
            mock_task.delay = MagicMock()
            resp = self._post({"cik": "320193", "name": "Apple Inc.",
                               "ticker": "AAPL", "exchange": "Nasdaq"})

        assert resp.status_code == 200
        mock_task.delay.assert_not_called()
        mock_inline.assert_called_once_with(str(company.id))

    # ------------------------------------------------------------------
    # Request validation (Req 1.4 — CIK must be provided)
    # ------------------------------------------------------------------

    def test_missing_cik_returns_422(self):
        resp = self._post({"name": "Apple Inc.", "ticker": "AAPL"})
        assert resp.status_code == 422

    def test_missing_name_returns_422(self):
        resp = self._post({"cik": "320193", "ticker": "AAPL"})
        assert resp.status_code == 422

    def test_empty_body_returns_422(self):
        resp = self._post({})
        assert resp.status_code == 422

    # ------------------------------------------------------------------
    # Service receives correct arguments
    # ------------------------------------------------------------------

    def test_service_called_with_correct_args(self):
        company = _make_company()

        with (
            patch("companies.router.get_or_create_company", new_callable=AsyncMock,
                  return_value=(company, True)) as mock_service,
            patch("companies.router.get_primary_ticker", new_callable=AsyncMock,
                  return_value="AAPL"),
            patch("companies.router.get_db"),
            patch("companies.router.celery_worker_count", return_value=1),
            patch("sec_ingestion.tasks.ingest_company") as mock_task,
        ):
            mock_task.delay = MagicMock()
            self._post({"cik": "0000320193", "name": "Apple Inc.",
                        "ticker": "AAPL", "exchange": "Nasdaq"})

        mock_service.assert_awaited_once()
        _, kwargs = mock_service.call_args
        assert kwargs["cik"] == "0000320193"
        assert kwargs["name"] == "Apple Inc."
        assert kwargs["ticker"] == "AAPL"
        assert kwargs["exchange"] == "Nasdaq"
