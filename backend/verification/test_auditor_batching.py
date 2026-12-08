"""Tests for batched auditor verification."""

from __future__ import annotations

import re
from typing import Any
from unittest.mock import AsyncMock

import pytest

from agents.schemas import ClaimStatus
from verification import auditor_agent
from verification.auditor_agent import run_auditor_verify


class _BatchClient:
    """Stub LLM that verifies every claim id present in the prompt."""

    model = "stub-model"

    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[str] = []
        self.fail_on = fail_on

    async def generate_json(self, **kwargs: Any) -> dict[str, Any]:
        prompt = kwargs["user"]
        self.calls.append(prompt)
        if self.fail_on and self.fail_on in prompt:
            raise RuntimeError("simulated provider failure")
        claim_ids = re.findall(r'<claim id="([^"]+)">', prompt)
        return {
            "verification_results": {
                claim_id: {
                    "status": ClaimStatus.verified,
                    "justification": "Matches the filing evidence.",
                }
                for claim_id in claim_ids
            }
        }


def _claims(count: int) -> list[dict[str, Any]]:
    return [
        {
            "claim_id": f"c{index}",
            "statement": f"Claim number {index}.",
            "category": "financial",
            "position": "bull",
        }
        for index in range(count)
    ]


@pytest.mark.asyncio
async def test_large_claim_set_is_split_into_batches() -> None:
    client = _BatchClient()

    result = await run_auditor_verify(
        client=client,
        claims=_claims(13),
        filing_references="10-K excerpt",
    )

    assert len(client.calls) == 5  # 3 + 3 + 3 + 3 + 1
    assert all(call.count("<claim id=") <= 3 for call in client.calls)
    assert len(result["verification_results"]) == 13
    assert result["verification_summary"]["verified"] == 13
    assert result["verification_summary"]["total"] == 13


@pytest.mark.asyncio
async def test_failed_batch_does_not_discard_other_results(monkeypatch) -> None:
    monkeypatch.setattr(auditor_agent.asyncio, "sleep", AsyncMock())
    client = _BatchClient(fail_on="Claim number 7.")

    result = await run_auditor_verify(
        client=client,
        claims=_claims(13),
        filing_references="10-K excerpt",
        max_retries=1,
    )

    statuses = {
        claim_id: entry["status"]
        for claim_id, entry in result["verification_results"].items()
    }
    assert statuses["c0"] == ClaimStatus.verified
    assert statuses["c7"] == ClaimStatus.unverified
    assert result["verification_summary"]["total"] == 13
