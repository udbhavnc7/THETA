"""
Unit tests for EdgarClient.

Covers:
- User-Agent header is set on every request.
- Exponential backoff on HTTP 429 and 5xx; immediate raise on other 4xx.
- EdgarAPIError raised after 3 retries (4 total attempts), delays 1 s → 2 s → 4 s.
- CIK zero-padding helper.
- search_companies response parsing.
- get_submissions / get_company_facts URL construction.
- get_filing_index URL and HTML parsing.
- Raises RuntimeError when used outside context manager.
"""

from __future__ import annotations

import json
import os
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Set required env vars before backend.config is first imported.
# pydantic-settings reads os.environ during class creation; these stubs
# prevent ValidationError for missing required fields.
# ---------------------------------------------------------------------------
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-testing-only")

from backend.sec_ingestion.edgar_client import EdgarAPIError, EdgarClient  # noqa: E402

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_response(
    status_code: int = 200,
    body: Any = None,
    text: str = "",
) -> MagicMock:
    """Return a MagicMock that mimics an httpx.Response."""
    r = MagicMock()
    r.status_code = status_code
    r.is_success = 200 <= status_code < 300
    r.text = text if text else (json.dumps(body) if body is not None else "")
    r.json = MagicMock(return_value=body if body is not None else {})
    return r


def _mock_httpx_client(get_side_effect: Any) -> MagicMock:
    """
    Build a MagicMock that looks like an httpx.AsyncClient instance.
    ``aclose`` is an AsyncMock so ``await client.aclose()`` works.
    """
    mock = MagicMock()
    mock.get = AsyncMock(side_effect=get_side_effect) if callable(getattr(get_side_effect, "__iter__", None)) or isinstance(get_side_effect, list) else AsyncMock(return_value=get_side_effect)
    mock.aclose = AsyncMock()
    return mock


# ---------------------------------------------------------------------------
# Tests — context manager guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_raises_outside_context_manager():
    """_get must raise RuntimeError when called without __aenter__."""
    client = EdgarClient()
    with pytest.raises(RuntimeError, match="async context manager"):
        await client._get("https://data.sec.gov/test")


# ---------------------------------------------------------------------------
# Tests — User-Agent header
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_user_agent_passed_to_httpx_client():
    """AsyncClient must be constructed with the EDGAR_USER_AGENT header."""
    with patch("httpx.AsyncClient") as MockClient:
        # Make the mock instance's aclose() awaitable.
        mock_instance = MagicMock()
        mock_instance.aclose = AsyncMock()
        MockClient.return_value = mock_instance

        async with EdgarClient():
            pass

        MockClient.assert_called_once()
        headers = MockClient.call_args.kwargs.get("headers", {})
        assert "User-Agent" in headers
        assert headers["User-Agent"]  # non-empty


# ---------------------------------------------------------------------------
# Tests — CIK padding
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cik, expected",
    [
        ("12345", "0000012345"),
        ("0000012345", "0000012345"),
        ("1234567890", "1234567890"),
        ("1", "0000000001"),
        ("  789  ", "0000000789"),
    ],
)
def test_pad_cik(cik, expected):
    assert EdgarClient._pad_cik(cik) == expected


# ---------------------------------------------------------------------------
# Tests — exponential backoff and retry behaviour
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_raises_immediately_on_non_retryable_4xx():
    """HTTP 404 must raise EdgarAPIError without any retry (exactly 1 attempt)."""
    not_found = _make_response(404, text="Not Found")

    async with EdgarClient() as client:
        client._client = MagicMock()
        client._client.get = AsyncMock(return_value=not_found)
        client._client.aclose = AsyncMock()

        with pytest.raises(EdgarAPIError) as exc_info:
            await client._get("https://data.sec.gov/missing")

        assert exc_info.value.status_code == 404
        assert client._client.get.call_count == 1  # no retry


@pytest.mark.asyncio
async def test_retries_on_429_then_succeeds():
    """429 responses should trigger retries; success on the third attempt."""
    too_many = _make_response(429, text="Too Many Requests")
    success = _make_response(200, body={"ok": True})

    async with EdgarClient() as client:
        client._client = MagicMock()
        client._client.get = AsyncMock(
            side_effect=[too_many, too_many, success]
        )
        client._client.aclose = AsyncMock()

        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            result = await client._get("https://data.sec.gov/test")

        assert result.is_success
        assert client._client.get.call_count == 3
        # Should have slept at least twice (between attempts).
        assert mock_sleep.call_count >= 2


@pytest.mark.asyncio
async def test_raises_edgar_api_error_after_all_retries():
    """Persistent 429 must raise EdgarAPIError after 4 total attempts (3 retries)."""
    too_many = _make_response(429, text="Too Many Requests")

    async with EdgarClient() as client:
        client._client = MagicMock()
        client._client.get = AsyncMock(return_value=too_many)
        client._client.aclose = AsyncMock()

        with patch("asyncio.sleep", new_callable=AsyncMock):
            with pytest.raises(EdgarAPIError) as exc_info:
                await client._get("https://data.sec.gov/test")

        assert exc_info.value.status_code == 429
        # 1 initial attempt + 3 retries = 4 total.
        assert client._client.get.call_count == 4


@pytest.mark.asyncio
async def test_retries_on_500_and_raises():
    """HTTP 500 must trigger retry behaviour identical to 429 (4 total attempts)."""
    server_error = _make_response(500, text="Internal Server Error")

    async with EdgarClient() as client:
        client._client = MagicMock()
        client._client.get = AsyncMock(return_value=server_error)
        client._client.aclose = AsyncMock()

        with patch("asyncio.sleep", new_callable=AsyncMock):
            with pytest.raises(EdgarAPIError) as exc_info:
                await client._get("https://data.sec.gov/test")

        assert exc_info.value.status_code == 500
        assert client._client.get.call_count == 4


@pytest.mark.asyncio
async def test_backoff_delays_are_1_2_4():
    """Retry sleep delays between attempts must be 1 s, 2 s, then 4 s."""
    failing = _make_response(503, text="Service Unavailable")

    async with EdgarClient() as client:
        client._client = MagicMock()
        client._client.get = AsyncMock(return_value=failing)
        client._client.aclose = AsyncMock()

        sleep_calls: list[float] = []

        async def fake_sleep(seconds: float) -> None:
            sleep_calls.append(seconds)

        with patch("asyncio.sleep", side_effect=fake_sleep):
            with pytest.raises(EdgarAPIError):
                await client._get("https://data.sec.gov/test")

        # Delays of ≥1 s correspond to retry backoffs (smaller values come
        # from the min-interval throttle inside the lock).
        backoff_delays = [d for d in sleep_calls if d >= 1.0]
        assert backoff_delays == [1.0, 2.0, 4.0]


# ---------------------------------------------------------------------------
# Tests — search_companies parsing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_companies_parses_hits():
    """search_companies must extract cik, entity_name, tickers, exchanges."""
    payload = {
        "hits": {
            "hits": [
                {
                    "_source": {
                        "entity_name": "Apple Inc.",
                        "cik": "320193",
                        "tickers": ["AAPL"],
                        "exchanges": ["Nasdaq"],
                    }
                },
                {
                    "_source": {
                        "entity_name": "Apple Hospitality REIT",
                        "cik": "1418121",
                        "tickers": ["APLE"],
                        "exchanges": ["NYSE"],
                    }
                },
            ]
        }
    }
    good_response = _make_response(200, body=payload)

    async with EdgarClient() as client:
        client._client = MagicMock()
        client._client.get = AsyncMock(return_value=good_response)
        client._client.aclose = AsyncMock()

        results = await client.search_companies("Apple")

    assert len(results) == 2
    assert results[0]["entity_name"] == "Apple Inc."
    assert results[0]["tickers"] == ["AAPL"]
    assert results[1]["exchanges"] == ["NYSE"]


@pytest.mark.asyncio
async def test_search_companies_empty_hits():
    """search_companies must return an empty list when EDGAR returns no hits."""
    payload = {"hits": {"hits": []}}
    good_response = _make_response(200, body=payload)

    async with EdgarClient() as client:
        client._client = MagicMock()
        client._client.get = AsyncMock(return_value=good_response)
        client._client.aclose = AsyncMock()

        results = await client.search_companies("zzznomatch")

    assert results == []


# ---------------------------------------------------------------------------
# Tests — get_submissions URL
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_submissions_pads_cik():
    """get_submissions must zero-pad the CIK to 10 digits in the URL."""
    good_response = _make_response(200, body={"cik": "320193"})

    async with EdgarClient() as client:
        mock_http = MagicMock()
        mock_http.get = AsyncMock(return_value=good_response)
        mock_http.aclose = AsyncMock()
        client._client = mock_http

        await client.get_submissions("320193")

        called_url: str = mock_http.get.call_args.args[0]
    assert "CIK0000320193.json" in called_url


# ---------------------------------------------------------------------------
# Tests — get_company_facts URL
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_company_facts_pads_cik():
    """get_company_facts must zero-pad the CIK to 10 digits in the URL."""
    good_response = _make_response(200, body={"cik": "320193"})

    async with EdgarClient() as client:
        mock_http = MagicMock()
        mock_http.get = AsyncMock(return_value=good_response)
        mock_http.aclose = AsyncMock()
        client._client = mock_http

        await client.get_company_facts("320193")

        called_url: str = mock_http.get.call_args.args[0]
    assert "CIK0000320193.json" in called_url
    assert "companyfacts" in called_url


# ---------------------------------------------------------------------------
# Tests — get_filing_index
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_filing_index_strips_dashes_from_accession():
    """get_filing_index must strip dashes from the accession number in the URL."""
    html_body = '<a href="primary.htm">primary-document.htm</a>'
    good_response = _make_response(200, text=html_body)

    async with EdgarClient() as client:
        mock_http = MagicMock()
        mock_http.get = AsyncMock(return_value=good_response)
        mock_http.aclose = AsyncMock()
        client._client = mock_http

        await client.get_filing_index("320193", "0001234567-23-000001")

        called_url: str = mock_http.get.call_args.args[0]
    assert "000123456723000001" in called_url  # dashes removed


@pytest.mark.asyncio
async def test_get_filing_index_excludes_parent_links():
    """Parent-directory links ('..') must be excluded from the returned list."""
    html_body = (
        '<a href="../">Parent</a>'
        '<a href="primary.htm">primary.htm</a>'
    )
    good_response = _make_response(200, text=html_body)

    async with EdgarClient() as client:
        client._client = MagicMock()
        client._client.get = AsyncMock(return_value=good_response)
        client._client.aclose = AsyncMock()

        files = await client.get_filing_index("320193", "000123456723000001")

    assert all(not f["url"].endswith("../") for f in files)
    assert len(files) == 1
    assert files[0]["name"] == "primary.htm"


# ---------------------------------------------------------------------------
# Tests — EdgarAPIError attributes
# ---------------------------------------------------------------------------


def test_edgar_api_error_attributes():
    """EdgarAPIError must expose status_code and message attributes."""
    err = EdgarAPIError(status_code=503, message="Service Unavailable")
    assert err.status_code == 503
    assert err.message == "Service Unavailable"
    assert "503" in str(err)
