"""Tests for provider model aliasing and Groq fallback selection."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from agents import claude_client
from agents.claude_client import (
    LLMClient,
    default_model_for_provider,
    normalize_model_name,
)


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
