"""Tests for provider model aliasing, token budgeting and Groq fallbacks."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock

import pytest

from agents import claude_client
from agents.claude_client import (
    LLMClient,
    _acquire_groq_budget,
    _estimate_request_tokens,
    _note_groq_rate_limit,
    _retry_after_seconds,
    default_model_for_provider,
    normalize_model_name,
)


@pytest.fixture(autouse=True)
def _reset_groq_budget(monkeypatch):
    """Keep module-level pacing state isolated between tests."""
    monkeypatch.setattr(claude_client, "_GROQ_TPM_LIMIT", 8000)
    monkeypatch.setattr(claude_client, "_GROQ_PACING_SECONDS", 0.0)
    monkeypatch.setattr(claude_client, "_GROQ_NEXT_SLOT", 0.0)
    monkeypatch.setattr(claude_client, "_GROQ_TOKEN_USAGE", claude_client.deque())
    yield


def test_retired_groq_model_is_aliased() -> None:
    assert (
        normalize_model_name("groq", "llama-3.3-70b-versatile")
        == "openai/gpt-oss-120b"
    )


def test_other_providers_keep_model_names() -> None:
    assert normalize_model_name("gemini", "gemini-2.5-flash") == "gemini-2.5-flash"
    assert normalize_model_name("anthropic", "claude-sonnet-4") == "claude-sonnet-4"


def test_default_groq_model_ignores_retired_override(monkeypatch) -> None:
    monkeypatch.setattr(
        claude_client.settings, "GROQ_MODEL", "llama-3.3-70b-versatile"
    )
    monkeypatch.delitem(claude_client._RUNTIME_MODEL_OVERRIDES, "groq", raising=False)

    assert default_model_for_provider("groq") == "openai/gpt-oss-120b"


def test_request_estimate_includes_completion_tokens() -> None:
    estimate = _estimate_request_tokens("system prompt", "user prompt", 1500)

    assert estimate >= 1500
    assert estimate > _estimate_request_tokens("system prompt", "user prompt", 0)


def test_rate_limit_body_updates_token_budget(monkeypatch) -> None:
    body = (
        '{"error":{"message":"Rate limit reached ... Limit 6000 ...",'
        '"code":"rate_limit_exceeded"}}'
    )

    _note_groq_rate_limit(20.0, body)

    assert claude_client._GROQ_TPM_LIMIT == 6000
    assert claude_client._GROQ_PACING_SECONDS >= 20.0


def test_retry_after_read_from_header() -> None:
    import httpx

    response = httpx.Response(429, headers={"retry-after": "12.5"})

    assert _retry_after_seconds(response) == 12.5


def test_retry_after_read_from_groq_message() -> None:
    import httpx

    response = httpx.Response(
        429,
        text=(
            '{"error":{"message":"Rate limit reached ... Please try again in '
            '20.7375s. Need more tokens?", "code":"rate_limit_exceeded"}}'
        ),
    )

    assert _retry_after_seconds(response) == pytest.approx(20.7375)


@pytest.mark.asyncio
async def test_budget_allows_request_that_fits(monkeypatch) -> None:
    monkeypatch.setattr(claude_client, "_GROQ_TPM_LIMIT", 8000)

    await _acquire_groq_budget(1200)

    assert len(claude_client._GROQ_TOKEN_USAGE) == 1
    assert claude_client._GROQ_TOKEN_USAGE[-1][1] == 1200


@pytest.mark.asyncio
async def test_budget_waits_when_window_is_full(monkeypatch) -> None:
    monkeypatch.setattr(claude_client, "_GROQ_TPM_LIMIT", 2000)
    # Put the usage just outside the 60s window so the next call proceeds
    # immediately instead of sleeping in the test.
    claude_client._GROQ_TOKEN_USAGE.append((time.monotonic() - 61, 1900))

    await _acquire_groq_budget(500)

    assert claude_client._GROQ_TOKEN_USAGE[-1][1] == 500


@pytest.mark.asyncio
async def test_resolve_groq_model_prefers_current_production_model(
    monkeypatch,
) -> None:
    client = LLMClient(provider="groq", api_key="test-key")
    monkeypatch.setattr(
        client,
        "_list_groq_models",
        AsyncMock(
            return_value=[
                "llama-3.1-8b-instant",
                "openai/gpt-oss-120b",
                "whisper-large-v3",
            ]
        ),
    )

    assert (
        await client._resolve_groq_model("llama-3.3-70b-versatile")
        == "openai/gpt-oss-120b"
    )


@pytest.mark.asyncio
async def test_resolve_groq_model_falls_back_to_catalog_when_preferred_missing(
    monkeypatch,
) -> None:
    client = LLMClient(provider="groq", api_key="test-key")
    monkeypatch.setattr(
        client,
        "_list_groq_models",
        AsyncMock(return_value=["qwen/qwen3.8-27b", "whisper-large-v3"]),
    )

    assert await client._resolve_groq_model("old-model") == "qwen/qwen3.8-27b"
