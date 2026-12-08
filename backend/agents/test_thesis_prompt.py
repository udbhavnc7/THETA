"""Tests that a linked thesis is injected into the analyst prompts."""

from __future__ import annotations

from typing import Any

import pytest

from agents.bear_agent import run_bear_analyst
from agents.bull_agent import run_bull_analyst


class _CaptureClient:
    """Minimal LLM stand-in that records the prompt and echoes the mock output."""

    model = "mock-v1"

    def __init__(self) -> None:
        self.user_prompt = ""

    async def generate_json(self, **kwargs: Any) -> dict[str, Any]:
        self.user_prompt = kwargs["user"]
        return kwargs["mock_payload"]


@pytest.mark.asyncio
async def test_bull_prompt_includes_thesis() -> None:
    client = _CaptureClient()

    await run_bull_analyst(
        client=client,
        company_name="Apple Inc.",
        ticker="AAPL",
        cik="320193",
        financial_facts_text="Revenue: 400B",
        filing_sections_text="MD&A excerpt",
        thesis_text="Services margin expansion sustains growth.",
    )

    assert "<thesis>" in client.user_prompt
    assert "Services margin expansion sustains growth." in client.user_prompt


@pytest.mark.asyncio
async def test_bear_prompt_includes_thesis() -> None:
    client = _CaptureClient()

    await run_bear_analyst(
        client=client,
        company_name="Apple Inc.",
        ticker="AAPL",
        cik="320193",
        financial_facts_text="Revenue: 400B",
        filing_sections_text="MD&A excerpt",
        thesis_text="Hardware demand is cyclical.",
    )

    assert "<thesis>" in client.user_prompt
    assert "Hardware demand is cyclical." in client.user_prompt


@pytest.mark.asyncio
async def test_prompt_omits_thesis_block_when_unlinked() -> None:
    client = _CaptureClient()

    await run_bull_analyst(
        client=client,
        company_name="Apple Inc.",
        ticker="AAPL",
        cik="320193",
        financial_facts_text="Revenue: 400B",
        filing_sections_text="MD&A excerpt",
    )

    assert "<thesis>" not in client.user_prompt
