"""Rebuttal and closing turns for the adversarial debate.

The opening arguments are produced by :mod:`agents.bull_agent` and
:mod:`agents.bear_agent`.  Once both openings exist, each side receives the
opponent's argument and produces a rebuttal; after both rebuttals, each side
writes a closing statement.  Keeping these turns in one module avoids
duplicating nearly identical prompt plumbing for the two sides.

Requirement references
----------------------
- 8.5  opening → exchange → Bull rebuttal → Bear rebuttal → closings
- 8.6  output validated against the Pydantic agent contract
- 8.9  forecasts / management statements distinguished from verified facts
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List

from agents.claude_client import LLMClient
from agents.schemas import ClosingOutput, RebuttalOutput

logger = logging.getLogger(__name__)

_REBUTTAL_SYSTEM = {
    "bull": """You are the Bull (positive) analyst in a structured investment
debate. You have already produced your opening argument. You now receive the
Bear analyst's opening argument. Respond directly to its strongest points,
concede any points that are genuinely supported by the evidence, and explain
why your constructive case still holds.

RULES:
1. Output ONLY valid JSON — no prose, no markdown fences.
2. Do not invent financial figures. Use only figures already present in the
   arguments supplied to you.
3. Distinguish forecasts and management statements from independently verified
   facts.
4. Return this JSON shape:
   {"rebuttal_points": ["..."], "concessions": ["..."], "revised_view": "..."}
""",
    "bear": """You are the Bear (critical) analyst in a structured investment
debate. You have already produced your opening argument. You now receive the
Bull analyst's opening argument. Respond directly to its strongest points,
concede any points that are genuinely supported by the evidence, and explain
why your critical case still holds.

RULES:
1. Output ONLY valid JSON — no prose, no markdown fences.
2. Do not invent financial figures. Use only figures already present in the
   arguments supplied to you.
3. Distinguish forecasts and management statements from independently verified
   facts.
4. Return this JSON shape:
   {"rebuttal_points": ["..."], "concessions": ["..."], "revised_view": "..."}
""",
}

_CLOSING_SYSTEM = {
    "bull": """You are the Bull (positive) analyst delivering your closing
argument in a structured investment debate. Summarise the strongest surviving
points from your case, acknowledge the strongest Bear points, and state the
questions the available evidence cannot resolve.

RULES:
1. Output ONLY valid JSON — no prose, no markdown fences.
2. Do not introduce financial figures that were not already in the debate.
3. Return this JSON shape:
   {"closing_statement": "...", "strongest_points": ["..."],
    "unresolved_questions": ["..."]}
""",
    "bear": """You are the Bear (critical) analyst delivering your closing
argument in a structured investment debate. Summarise the strongest surviving
points from your case, acknowledge the strongest Bull points, and state the
questions the available evidence cannot resolve.

RULES:
1. Output ONLY valid JSON — no prose, no markdown fences.
2. Do not introduce financial figures that were not already in the debate.
3. Return this JSON shape:
   {"closing_statement": "...", "strongest_points": ["..."],
    "unresolved_questions": ["..."]}
""",
}


def _clean_strings(values: Any) -> List[str]:
    if not isinstance(values, list):
        return []
    return [str(item).strip() for item in values if str(item).strip()]


def _normalise_rebuttal(raw: Dict[str, Any]) -> Dict[str, Any]:
    try:
        data = RebuttalOutput.model_validate(raw).model_dump()
    except Exception as exc:  # noqa: BLE001 - free-tier output can be loose
        logger.warning("Rebuttal output failed schema validation: %s", exc)
        data = {
            "rebuttal_points": raw.get("rebuttal_points", []),
            "concessions": raw.get("concessions", []),
            "revised_view": str(raw.get("revised_view") or ""),
        }
    data["rebuttal_points"] = _clean_strings(data.get("rebuttal_points"))
    data["concessions"] = _clean_strings(data.get("concessions"))
    return data


def _normalise_closing(raw: Dict[str, Any]) -> Dict[str, Any]:
    try:
        data = ClosingOutput.model_validate(raw).model_dump()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Closing output failed schema validation: %s", exc)
        data = {
            "closing_statement": str(raw.get("closing_statement") or ""),
            "strongest_points": raw.get("strongest_points", []),
            "unresolved_questions": raw.get("unresolved_questions", []),
        }
    data["strongest_points"] = _clean_strings(data.get("strongest_points"))
    data["unresolved_questions"] = _clean_strings(
        data.get("unresolved_questions")
    )
    return data


async def run_rebuttal(
    *,
    client: LLMClient,
    side: str,
    company_name: str,
    ticker: str,
    own_opening: Dict[str, Any],
    opponent_opening: Dict[str, Any],
    model_version: str | None = None,
    prompt_version: str = "v1.0",
) -> Dict[str, Any]:
    """Run one side's rebuttal against the opponent's opening argument."""
    if side not in ("bull", "bear"):
        raise ValueError(f"side must be 'bull' or 'bear', got {side!r}")

    effective_model = model_version or client.model
    opponent_label = "Bear" if side == "bull" else "Bull"

    user_prompt = f"""Company: {company_name} ({ticker or 'n/a'})

YOUR OPENING ARGUMENT:
{own_opening}

OPPONENT ({opponent_label}) OPENING ARGUMENT:
{opponent_opening}

Respond to the opponent's argument in the required JSON shape."""

    mock_payload = {
        "rebuttal_points": [
            f"Mock mode: the {opponent_label} argument raises points that require "
            "filing-level evidence before they can be accepted.",
            "Mock mode: the available snapshot does not contain enough parsed "
            "evidence to resolve the disagreement.",
        ],
        "concessions": [
            "Mock mode: any claim not supported by the snapshot remains contested."
        ],
        "revised_view": (
            "Mock mode: no model was called. Configure GEMINI_API_KEY to generate "
            "a real rebuttal from the snapshot."
        ),
    }

    raw = await client.generate_json(
        model=effective_model,
        max_tokens=2048,
        temperature=0.2,
        system=_REBUTTAL_SYSTEM[side],
        user=user_prompt,
        mock_payload=mock_payload,
    )
    result = _normalise_rebuttal(raw)
    result.update(
        {
            "agent_type": side,
            "stage": "rebuttal",
            "model_version": effective_model,
            "prompt_version": prompt_version,
        }
    )
    logger.info("Rebuttal completed for %s (%s)", ticker or company_name, side)
    return result


async def run_closing(
    *,
    client: LLMClient,
    side: str,
    company_name: str,
    ticker: str,
    own_opening: Dict[str, Any],
    opponent_opening: Dict[str, Any],
    own_rebuttal: Dict[str, Any],
    opponent_rebuttal: Dict[str, Any],
    model_version: str | None = None,
    prompt_version: str = "v1.0",
) -> Dict[str, Any]:
    """Run one side's closing statement after both rebuttals."""
    if side not in ("bull", "bear"):
        raise ValueError(f"side must be 'bull' or 'bear', got {side!r}")

    effective_model = model_version or client.model
    opponent_label = "Bear" if side == "bull" else "Bull"

    user_prompt = f"""Company: {company_name} ({ticker or 'n/a'})

YOUR OPENING:
{own_opening}

OPPONENT OPENING:
{opponent_opening}

YOUR REBUTTAL:
{own_rebuttal}

OPPONENT REBUTTAL:
{opponent_rebuttal}

Deliver your closing argument in the required JSON shape."""

    mock_payload = {
        "closing_statement": (
            f"Mock mode: the {side} closing argument is illustrative only. "
            "No model was called and no filing evidence was evaluated."
        ),
        "strongest_points": [
            "Mock mode: no evidence-backed points were generated."
        ],
        "unresolved_questions": [
            "Which claims are supported by the latest filing sections?",
            "Do the reported figures belong to comparable fiscal periods?",
        ],
    }

    raw = await client.generate_json(
        model=effective_model,
        max_tokens=2048,
        temperature=0.2,
        system=_CLOSING_SYSTEM[side],
        user=user_prompt,
        mock_payload=mock_payload,
    )
    result = _normalise_closing(raw)
    result.update(
        {
            "agent_type": side,
            "stage": "closing",
            "model_version": effective_model,
            "prompt_version": prompt_version,
        }
    )
    logger.info("Closing completed for %s (%s)", ticker or company_name, side)
    return result


__all__ = ["run_rebuttal", "run_closing"]
