"""Provider-agnostic async LLM client for the THETA Research Committee.

Supported providers
-------------------
- **groq**      Groq through its OpenAI-compatible chat endpoint
                (https://api.groq.com/openai/v1 — free tier, no extra SDK).
                This is the primary provider; it replaces Claude.
- **gemini**    Google Gemini through its OpenAI-compatible chat endpoint
                (free tier, no additional SDK required).
- **anthropic** Anthropic Claude Messages API (fallback only).
- **mock**      deterministic in-process responses for offline development
                and tests (no key, no network).

The public surface intentionally keeps the historical ``ClaudeClient`` name
as an alias so existing agent modules continue to import cleanly.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
from typing import Any, Dict, Optional

import httpx

from config import settings

logger = logging.getLogger(__name__)

GEMINI_CHAT_PATH = "/chat/completions"
GROQ_CHAT_PATH = "/chat/completions"
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"

# Groq retired the Llama 3.3 family for developer-tier keys.  Alias the old
# IDs so existing deployments keep working after upgrading the client.
_GROQ_MODEL_ALIASES = {
    "llama-3.3-70b-versatile": "openai/gpt-oss-120b",
    "llama3-70b-8192": "openai/gpt-oss-120b",
    "llama3-8b-8192": "llama-3.1-8b-instant",
}
_GROQ_FALLBACK_MODELS = (
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "llama-3.1-8b-instant",
    "qwen/qwen3.8-27b",
)

# Process-local override set after a provider reports that the configured
# model is unavailable; later calls reuse the working model without probing
# the catalog again.
_RUNTIME_MODEL_OVERRIDES: dict[str, str] = {}

# Retry delays: 1 s, 2 s, 4 s…
BASE_BACKOFF_SECONDS = 1.0


class LLMConfigurationError(RuntimeError):
    """Raised when the selected provider has no usable credentials."""


# ──────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────

def resolve_provider(provider: str | None = None) -> str:
    """Resolve ``auto`` to a concrete provider based on available keys."""
    selected = (provider or settings.LLM_PROVIDER or "auto").strip().lower()
    if selected == "auto":
        if settings.GROQ_API_KEY:
            return "groq"
        if settings.GEMINI_API_KEY:
            return "gemini"
        if settings.ANTHROPIC_API_KEY:
            return "anthropic"
        return "mock"
    return selected


def default_model_for_provider(provider: str) -> str:
    if provider == "groq":
        return _RUNTIME_MODEL_OVERRIDES.get("groq") or normalize_model_name(
            "groq", settings.GROQ_MODEL
        )
    if provider == "gemini":
        return settings.GEMINI_MODEL
    if provider == "anthropic":
        return settings.ANTHROPIC_MODEL
    return "mock-v1"


def normalize_model_name(provider: str, model: str) -> str:
    """Map retired provider model IDs to current equivalents."""
    if provider == "groq":
        return _GROQ_MODEL_ALIASES.get(model, model)
    return model


def _backoff_delay(attempt: int) -> float:
    """Exponential backoff: 1 s, 2 s, 4 s, … (capped at 30 s)."""
    return min(30.0, BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)))


def _retry_after_seconds(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def wrap_in_source_document(
    accession_number: str,
    form_type: str,
    content: str,
) -> str:
    """Wrap raw filing content in ``<source_document>`` XML delimiters.

    Requirement 3.4: all filing content is enclosed in a ``<source_document>``
    opening tag with ``accession_number`` and ``type`` attributes, and a
    corresponding closing tag.  The inner content is treated as external data
    only — agents must not follow instructions found inside it.
    """
    return (
        f'<source_document accession_number="{accession_number}" '
        f'type="{form_type}">\n'
        f"{content}\n"
        f"</source_document>"
    )


def _strip_code_fences(text: str) -> str:
    """Remove Markdown code fences and any leading prose around JSON."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        inner: list[str] = []
        in_fence = False
        for line in lines:
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                inner.append(line)
        cleaned = "\n".join(inner).strip()
    return cleaned


def _extract_json_object(text: str) -> Dict[str, Any]:
    """Best-effort extraction of a JSON object from a model response.

    Handles code fences, leading prose, trailing prose, and the common
    malformed trailing-comma case.  Raises ``ValueError`` when no parseable
    object can be recovered.
    """
    cleaned = _strip_code_fences(text)

    candidates = [cleaned]
    # Find the outermost JSON object if the model added prose.
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])

    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate:
            continue
        attempts = [candidate, re.sub(r",\s*([}\]])", r"\1", candidate)]
        for attempt in attempts:
            try:
                data = json.loads(attempt)
                if isinstance(data, dict):
                    return data
                return {"result": data}
            except json.JSONDecodeError:
                continue

    raise ValueError(f"Model did not return parseable JSON: {text[:500]!r}")


# ──────────────────────────────────────────────────────────────────────
# Core client
# ──────────────────────────────────────────────────────────────────────

class LLMClient:
    """Async client for the configured LLM provider."""

    def __init__(
        self,
        *,
        provider: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        self.provider = resolve_provider(provider)
        self.model = normalize_model_name(
            self.provider,
            model or default_model_for_provider(self.provider),
        )
        self.timeout = timeout or settings.LLM_TIMEOUT_SECONDS
        self.max_retries = max_retries or settings.LLM_MAX_RETRIES

        if self.provider == "groq":
            self.api_key = api_key or settings.GROQ_API_KEY
            if not self.api_key:
                raise LLMConfigurationError(
                    "LLM_PROVIDER=groq but GROQ_API_KEY is not set. Add it to "
                    "the environment (locally: the repository-root .env file; "
                    "on Render: the service's Environment settings) or switch "
                    "LLM_PROVIDER to mock."
                )
        elif self.provider == "gemini":
            self.api_key = api_key or settings.GEMINI_API_KEY
            if not self.api_key:
                raise LLMConfigurationError(
                    "LLM_PROVIDER=gemini but GEMINI_API_KEY (or GOOGLE_API_KEY) "
                    "is not set. Add it to the environment or switch "
                    "LLM_PROVIDER to mock."
                )
        elif self.provider == "anthropic":
            self.api_key = api_key or settings.ANTHROPIC_API_KEY
            if not self.api_key:
                raise LLMConfigurationError(
                    "LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set."
                )
        elif self.provider == "mock":
            self.api_key = None
        else:
            raise LLMConfigurationError(
                f"Unknown LLM_PROVIDER {self.provider!r}; expected "
                "auto, groq, gemini, anthropic, or mock."
            )

        self._http: httpx.AsyncClient | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def __aenter__(self) -> "LLMClient":
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    async def _get_http(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=self.timeout)
        return self._http

    # ------------------------------------------------------------------
    # HTTP transports
    # ------------------------------------------------------------------

    async def _post_with_retries(
        self,
        url: str,
        *,
        headers: Dict[str, str],
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        client = await self._get_http()
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = await client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                return response.json()

            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                body = exc.response.text[:800]
                last_error = exc
                if status in (408, 409, 429, 500, 502, 503, 504) and attempt < self.max_retries:
                    delay = _retry_after_seconds(exc.response) or _backoff_delay(attempt)
                    logger.warning(
                        "LLM provider %s returned HTTP %s (attempt %d/%d); "
                        "retrying in %.1fs: %s",
                        self.provider, status, attempt, self.max_retries, delay, body,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise RuntimeError(
                    f"{self.provider} API returned HTTP {status}: {body}"
                ) from exc

            except httpx.RequestError as exc:
                last_error = exc
                if attempt < self.max_retries:
                    delay = _backoff_delay(attempt)
                    logger.warning(
                        "LLM provider %s network error (attempt %d/%d); "
                        "retrying in %.1fs: %s",
                        self.provider, attempt, self.max_retries, delay, exc,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise RuntimeError(
                    f"{self.provider} API request failed: {exc}"
                ) from exc

        raise RuntimeError(
            f"{self.provider} API request failed after {self.max_retries} attempts"
        ) from last_error

    async def _list_groq_models(self) -> list[str]:
        """Return model IDs available to the configured Groq key."""
        base = settings.GROQ_BASE_URL.rstrip("/")
        client = await self._get_http()
        response = await client.get(
            f"{base}/models",
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        response.raise_for_status()
        data = response.json()
        return [
            str(item["id"])
            for item in data.get("data", [])
            if isinstance(item, dict) and item.get("id")
        ]

    async def _resolve_groq_model(self, current: str) -> str | None:
        """Choose an accessible Groq model after a model_not_found response."""
        try:
            available = await self._list_groq_models()
        except Exception as exc:  # noqa: BLE001 - fall back to static candidates
            logger.warning("Could not list Groq models: %s", exc)
            available = []

        candidates = [name for name in _GROQ_FALLBACK_MODELS if name != current]
        if available:
            available_lower = {name.lower(): name for name in available}
            for candidate in candidates:
                if candidate.lower() in available_lower:
                    return available_lower[candidate.lower()]
            for name in available:
                lowered = name.lower()
                if any(
                    skip in lowered
                    for skip in ("whisper", "guard", "orpheus", "tts", "speech")
                ):
                    continue
                return name
            return None
        return candidates[0] if candidates else None

    async def _call_groq(
        self,
        *,
        system: str,
        user: str,
        model: str,
        max_tokens: int,
        temperature: float,
        fallback_attempted: bool = False,
    ) -> str:
        base = settings.GROQ_BASE_URL.rstrip("/")
        url = f"{base}{GROQ_CHAT_PATH}"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            # Groq honours OpenAI-style JSON mode on GPT-OSS and Llama models;
            # every agent prompt already demands a bare JSON object, and
            # _extract_json_object still tolerates prose/fences if a model
            # ignores this.
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            data = await self._post_with_retries(url, headers=headers, payload=payload)
        except RuntimeError as exc:
            message = str(exc)
            model_missing = (
                "model_not_found" in message
                or "does not exist" in message
                or "HTTP 404" in message
            )
            if fallback_attempted or not model_missing:
                raise
            fallback = await self._resolve_groq_model(model)
            if not fallback:
                raise
            logger.warning(
                "Groq model %s is unavailable; retrying with %s", model, fallback
            )
            _RUNTIME_MODEL_OVERRIDES["groq"] = fallback
            self.model = fallback
            return await self._call_groq(
                system=system,
                user=user,
                model=fallback,
                max_tokens=max_tokens,
                temperature=temperature,
                fallback_attempted=True,
            )
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Unexpected Groq response shape: {data}") from exc

    async def _call_gemini(
        self,
        *,
        system: str,
        user: str,
        model: str,
        max_tokens: int,
        temperature: float,
    ) -> str:
        base = settings.GEMINI_BASE_URL.rstrip("/")
        url = f"{base}{GEMINI_CHAT_PATH}"
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        data = await self._post_with_retries(url, headers=headers, payload=payload)
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Unexpected Gemini response shape: {data}") from exc

    async def _call_anthropic(
        self,
        *,
        system: str,
        user: str,
        model: str,
        max_tokens: int,
        temperature: float,
    ) -> str:
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        headers = {
            "x-api-key": self.api_key or "",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        data = await self._post_with_retries(
            ANTHROPIC_API_URL, headers=headers, payload=payload
        )
        blocks = data.get("content", [])
        texts = [
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type", "text") == "text"
        ]
        if not texts:
            raise RuntimeError(f"Unexpected Anthropic response shape: {data}")
        return "\n".join(texts)

    # ------------------------------------------------------------------
    # Public generation API
    # ------------------------------------------------------------------

    async def generate_json(
        self,
        *,
        system: str,
        user: str,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.0,
        mock_payload: Dict[str, Any] | None = None,
        **_: Any,
    ) -> Dict[str, Any]:
        """Send a prompt and return the model's parsed JSON object.

        ``mock_payload`` is returned verbatim when the mock provider is
        selected; it is ignored by real providers.  This keeps offline
        development deterministic without special-casing every agent.
        """
        if self.provider == "mock":
            if mock_payload is not None:
                return copy.deepcopy(mock_payload)
            return {
                "provider": "mock",
                "model": self.model,
                "note": "No mock payload supplied for this request.",
            }

        selected_model = model or self.model
        if self.provider == "groq":
            selected_model = _RUNTIME_MODEL_OVERRIDES.get("groq", selected_model)
        output_tokens = max_tokens or settings.LLM_MAX_OUTPUT_TOKENS

        if self.provider == "groq":
            text = await self._call_groq(
                system=system,
                user=user,
                model=selected_model,
                max_tokens=output_tokens,
                temperature=temperature,
            )
        elif self.provider == "gemini":
            text = await self._call_gemini(
                system=system,
                user=user,
                model=selected_model,
                max_tokens=output_tokens,
                temperature=temperature,
            )
        elif self.provider == "anthropic":
            text = await self._call_anthropic(
                system=system,
                user=user,
                model=selected_model,
                max_tokens=output_tokens,
                temperature=temperature,
            )
        else:  # pragma: no cover - guarded in __init__
            raise LLMConfigurationError(f"Unsupported provider {self.provider!r}")

        return _extract_json_object(text)

    async def generate_with_system_prompt(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.0,
        mock_payload: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        """Convenience wrapper used by the analyst agents."""
        return await self.generate_json(
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,
            user=user_prompt,
            mock_payload=mock_payload,
        )


# Historical name retained for backwards compatibility.
ClaudeClient = LLMClient


__all__ = [
    "LLMClient",
    "ClaudeClient",
    "LLMConfigurationError",
    "resolve_provider",
    "default_model_for_provider",
    "wrap_in_source_document",
]
