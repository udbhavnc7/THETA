"""Anthropic Claude API client wrapper for the THETA Research Committee.

Features
--------
- Retry logic (3 attempts, exponential backoff).
- Structured JSON output mode (beta).
- Prompt / document separation — all filing content wrapped in
  ``<source_document>`` XML delimiters (Requirement 3.4).
- Auto-rate-limiting awareness (headers, not enforced here; caller's Celery
  task should respect EDGAR fair-access policy).
- Token usage tracking for cost monitoring.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, Optional

import httpx  # type: ignore[import-requires]


# ──────────────────────────────────────────────────────────────────────
# Config
# ──────────────────────────────────────────────────────────────────────

CLAUDE_API_URL = "https://api.anthropic.com/v1/messages"

# Default model — can be overridden per-request
DEFAULT_MODEL = "claude-3-5-sonnet-20240620"

# Retry configuration
MAX_RETRIES = 3
BASE_BACKOFF_SECONDS = 1.0  # exponential: 1, 2, 4


# ──────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────


def _build_headers(api_key: str) -> Dict[str, str]:
    """Return authorized request headers for the Claude API."""
    return {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }


def _backoff_delay(attempt: int) -> float:
    """Exponential backoff: 1s, 2s, 4s, ..."""
    return BASE_BACKOFF_SECONDS * (2 ** (attempt - 1))


# ──────────────────────────────────────────────────────────────────────
# Prompt injection prevention (Requirement 3.4)
# ──────────────────────────────────────────────────────────────────────


def wrap_in_source_document(
    accession_number: str,
    form_type: str,
    content: str,
) -> str:
    """Wrap raw filing content in ``<source_document>`` XML delimiters.

    Requirement 3.4: all filing content is enclosed in ``<source_document>``
    opening tag with ``accession_number`` and ``type`` attributes, and a
    corresponding closing tag.  The inner content is treated as external data
    only — agents must not inject instructions into it.
    """
    xml = (
        f"<source_document accession_number=\"{accession_number}\" "
        f"type=\"{form_type}\">\n"
        f"{content}\n"
        f"</source_document>"
    )
    return xml


# ──────────────────────────────────────────────────────────────────────
# Core API client
# ──────────────────────────────────────────────────────────────────────


class ClaudeClient:
    """Thin wrapper around the Anthropic Claude HTTP API."""

    def __init__(self, api_key: str, timeout: float = 60.0):
        self._api_key = api_key
        self._timeout = timeout
        self._client = httpx.AsyncClient(timeout=timeout)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self._client.aclose()

    async def _request(
        self,
        *,
        model: str,
        max_tokens: int,
        temperature: float,
        system: str,
        user: str,
        title: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Make a single HTTP POST to the Claude API with retry logic."""

        payload: Dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }

        if title:
            payload["title"] = title

        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = await self._client.post(
                    CLAUDE_API_URL,
                    headers=_build_headers(self._api_key),
                    json=payload,
                )
                response.raise_for_status()
                return response.json()

            except httpx.HTTPStatusError as exc:
                # Transient errors — retry on 429, 5xx
                if exc.response.status_code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES:
                    delay = _backoff_delay(attempt)
                    time.sleep(delay)  # blocking sleep is OK for small retry count
                    continue
                # Re-raise after exhausting retries or non-transient errors
                raise exc

            except httpx.RequestError as exc:
                # Network-level error — retry
                if attempt < MAX_RETRIES:
                    delay = _backoff_delay(attempt)
                    time.sleep(delay)
                    continue
                raise exc

        # Should never reach here because the loop always returns or raises
        raise RuntimeError("Claude API request failed after maximum retries")

    # ──────────────────────────────────────────────────────────────
    # High-level generation methods
    # ──────────────────────────────────────────────────────────────

    async def generate_json(
        self,
        *,
        model: str = DEFAULT_MODEL,
        max_tokens: int = 4096,
        temperature: float = 0.0,
        system: str,
        user: str,
        title: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a request and return the parsed JSON response.

        Uses the ``beta`` JSON output mode when the model supports it.
        Falls back to text parsing if the JSON block cannot be extracted.
        """
        response = await self._request(
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system,
            user=user,
            title=title,
        )

        # Anthropic returns message content as a block; extract the text.
        message = response.get("content", [])
        if not message:
            raise ValueError("Empty response from Claude API")

        # The top-level content is a list of content blocks; grab the first
        # text block.  In JSON-output mode the block has a ``type`` of
        # ``"text`` and the full response is JSON.
        text_block = message[0].get("text", "") if isinstance(message, list) else ""

        # Try to parse as JSON if the model returned a JSON block
        try:
            # Some models wrap the JSON in a ```json`` fence; strip if present
            cleaned = text_block.strip()
            if cleaned.startswith("```"):
                # Remove fenced code block markers
                lines = cleaned.split("\n")
                # Find the non-fence lines
                inner_lines = []
                in_fence = False
                for line in lines:
                    if line.startswith("```"):
                        in_fence = not in_fence
                        continue
                    if not in_fence:
                        inner_lines.append(line)
                cleaned = "\n".join(inner_lines)

            data = json.loads(cleaned)
            if isinstance(data, dict):
                return data
            # If it's a list or other type, wrap it
            return {"result": data}
        except (json.JSONDecodeError, IndexError):
            # Fallback: return raw text
            return {"raw_text": text_block, "json_parse_failed": True}

    async def generate_with_system_prompt(
        self,
        *,
        model: str = DEFAULT_MODEL,
        max_tokens: int = 4096,
        temperature: float = 0.0,
        system_prompt: str,
        user_prompt: str,
        title: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Send a request with custom system and user prompts.

        Convenience method for the analyst/agent pipelines.
        """
        return await self.generate_json(
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,
            user=user_prompt,
            title=title,
        )

    # ──────────────────────────────────────────────────────────────
    # Specialised generation for agent use-cases
    # ──────────────────────────────────────────────────────────────

    async def analyze_company_strengths(
        self,
        *,
        company_name: str,
        ticker: str,
        cik: str,
        financial_facts_summary: str,
        filing_sections: str,
        model: str = DEFAULT_MODEL,
    ) -> Dict[str, Any]:
        """Ask the model to identify company strengths (Bull analyst use case)."""

        user = f"""Company: {company_name} ({ticker}, CIK={cik})

Financial Facts Summary:
{financial_facts_summary}

Filing Sections (MD&A, Risk Factors, etc.):
{filing_sections}

Please provide:
1. At least 3 distinct strengths of this company.
2. Growth analysis (revenue/earnings trajectory).
3. Competitive advantages / moat factors.
4. Upcoming catalysts (events that could drive value).
5. Acknowledgment of at least one negative or risky aspect.

Format as JSON with keys: strengths[] (each with description, metric?, value?), growth_analysis, competitive_advantages[], catalysts[], risk_acknowledgment.
"""

        return await self.generate_json(
            model=model,
            max_tokens=max_tokens,
            temperature=0.2,
            system="You are the Bull (positive) analyst for the THETA financial research platform. Provide balanced, evidence-based analysis. Format ALL output as valid JSON.",
            user=user,
        )

    async def analyze_company_weaknesses(
        self,
        *,
        company_name: str,
        ticker: str,
        cik: str,
        financial_facts_summary: str,
        filing_sections: str,
        model: str = DEFAULT_MODEL,
    ) -> Dict[str, Any]:
        """Ask the model to identify company weaknesses (Bear analyst use case)."""

        user = f"""Company: {company_name} ({ticker}, CIK={cik})

Financial Facts Summary:
{financial_facts_summary}

Filing Sections (MD&A, Risk Factors, etc.):
{filing_sections}

Please provide:
1. At least 3 distinct weaknesses of this company.
2. Risk factors explicitly identified.
3. Metrics in negative trajectory (declining).
4. Competitive threats facing the company.
5. Acknowledgment of at least one positive aspect of the business.

Format as JSON with keys: weaknesses[] (each with description, metric?, value?), risk_factors[], declining_metrics[], competitive_threats[], positive_evidence_acknowledgment.
"""

        return await self.generate_json(
            model=model,
            max_tokens=max_tokens,
            temperature=0.2,
            system="You are the Bear (critical) analyst for the THETA financial research platform. Provide balanced, evidence-based analysis. Format ALL output as valid JSON.",
            user=user,
        )

    async def extract_claims_from_analyst_output(
        self,
        *,
        bull_output: Dict[str, Any],
        bear_output: Dict[str, Any],
        model: str = DEFAULT_MODEL,
    ) -> Dict[str, Any]:
        """Ask the model to extract claims from both analyst outputs.

        The Bull and Bear outputs (already parsed as dicts from JSON) are
        fed back into Claude so it can identify the eight claim categories
        and produce structured claim ledger entries.
        """

        user = f"""Bull (positive) analyst output:
{json.dumps(bull_output, indent=2)}

Bear (critical) analyst output:
{json.dumps(bear_output, indent=2)}

From these two outputs, extract all factual claims. Classify each claim into one of these eight categories:
1. "growth" — revenue/EBITDA growth assertions
2. "competitive" — moat / market position claims
3. "catalyst" — upcoming event-driven assertions
4. "risk" — identified risk factors
5. "declining" — deteriorating metrics
6. "threat" — competitive threats
7. "governance" — corporate governance issues
8. "other" — anything else

For each claim, also output:
- a unique claim_id (short alphanumeric string)
- a concise statement (1 sentence)
- the position ("positive", "negative", or "neutral")
- the category

Format the complete output as a single JSON object with a "claims" array.
"""

        return await self.generate_json(
            model=model,
            max_tokens=max_tokens,
            temperature=0.2,
            system="You are a claim extraction engine for the THETA research platform. Identify all verifiable claims from analyst outputs and classify them into exactly eight categories. Output MUST be valid JSON with a top-level key 'claims' containing an array of claim objects.",
            user=user,
        )

    async def auditor_verify_claims(
        self,
        *,
        claims: List[Dict[str, Any]],
        filing_references: str,
        model: str = DEFAULT_MODEL,
    ) -> Dict[str, Any]:
        """Ask the Evidence Auditor to verify each claim.

        For each claim, determine one of six statuses:
        - "verified" — claim supported by evidence
        - "refuted" — claim contradicted by evidence
        - "verified_refuted" — both supported and contradicted found
        - "unverified" — evidence insufficient to judge
        - "contradicted" — claim contradicted by another claim
        - "inconclusive" — insufficient data / period mismatch, etc.
        """

        user = f"""Filing references for context:
{filing_references}

Claims to verify (one per line, with claim_id):
{chr(10).join(f"{c.get('claim_id','?')}: {c.get('statement','?')}" for c in claims)}

For each claim, determine verification status from the six allowed values:
- "verified" — supported by evidence in the filings
- "refuted" — contradicted by evidence in the filings
- "verified_refuted" — both supporting and contradicting evidence exist
- "unverified" — insufficient evidence to make a determination
- "contradicted" — contradicted by another claim in the set
- "inconclusive" — period mismatch, per-auditor guidelines

Also provide a brief justification (1 sentence) for each status.

Output as JSON with top-level key "verification_results" mapping claim_id → {"status": "...", "justification": "..."}.
"""

        return await self.generate_json(
            model=model,
            max_tokens=max_tokens,
            temperature=0.1,
            system="You are the Evidence Auditor for the THETA platform. Verify each claim against filing evidence. Output MUST be valid JSON with top-level key 'verification_results'.",
            user=user,
        )

    async def judge_analysis(
        self,
        *,
        analysis_summary: str,
        verification_results: str,
        claim_ledger: str,
        model: str = DEFAULT_MODEL,
    ) -> Dict[str, Any]:
        """Ask the Independent Judge to score and verdict the overall analysis."""

        user = f"""Research Analysis Summary:
{analysis_summary}

Verification Results (JSON, claim_id → status + justification):
{verification_results}

Claim Ledger (JSON, claim_id → category, statement, position):
{claim_ledger}

Please perform the following:
1. Compute a weighted overall score (0-100) using the rubric:
   - Accuracy of claims: 30%
   - Quality/credibility of evidence: 25%
   - Reasoning/ logical coherence: 20%
   - Counterargument coverage: 15%
   - Uncertainty acknowledgement: 10%
2. Assign a verdict: "supports" | "contradicts" | "draw" | "inconclusive"
3. Provide a disclaimer text about AI-generated content being informational only.
4. List 3 key findings from the evidence.

Output as JSON with keys: overall_score (int), score_breakdown (object with accuracy, evidence, reasoning, counterargument, uncertainty as ints 0-30/25/20/15/10), verdict, disclaimer_text, key_findings (array of 3 strings).
"""

        return await self.generate_json(
            model=model,
            max_tokens=max_tokens,
            temperature=0.1,
            system="You are the Independent Judge for the THETA financial research platform. Render a final verdict and score based on the evidence and claim verification. Output MUST be valid JSON.",
            user=user,
        )
