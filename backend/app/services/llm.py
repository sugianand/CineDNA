"""Thin Gemini client used for AI search. Optional: without GEMINI_API_KEY
every function returns None and CineDNA falls back to its rule-based search."""
from __future__ import annotations

import json
import logging
import os
from time import monotonic
from typing import Any

import httpx

log = logging.getLogger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODELS = ("gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-2.5-flash-lite")


def llm_enabled() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def _models() -> tuple[str, ...]:
    configured = os.getenv("GEMINI_MODEL", "").strip()
    models = (configured, *DEFAULT_MODELS) if configured else DEFAULT_MODELS
    # Production commonly pins one of the defaults explicitly. Keep that
    # model first without retrying the same unavailable endpoint twice before
    # reaching the next fallback.
    return tuple(dict.fromkeys(models))


def generate_json(prompt: str, schema: dict, *, timeout: float = 12.0, temperature: float = 0.2) -> Any | None:
    """Ask Gemini for JSON matching ``schema``. Returns None on any failure."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    deadline = monotonic() + timeout
    for model in _models():
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        generation = {
            "temperature": temperature,
            "responseMimeType": "application/json",
            "responseSchema": schema,
        }
        # Search needs fast answers, not long hidden reasoning.
        if model.startswith("gemini-2"):
            generation["thinkingConfig"] = {"thinkingBudget": 0}
        else:
            generation["thinkingConfig"] = {"thinkingLevel": "minimal"}
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": generation}
        try:
            response = _post(model, key, body, remaining)
            if response.status_code == 400 and "thinking" in response.text.lower():
                remaining = deadline - monotonic()
                if remaining <= 0:
                    break
                generation.pop("thinkingConfig", None)
                response = _post(model, key, body, remaining)
            if response.status_code in (404, 429) or response.status_code >= 500:
                log.warning("Gemini %s unavailable (%s); trying next model", model, response.status_code)
                continue
            response.raise_for_status()
            payload = response.json()
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except httpx.TimeoutException:
            log.warning("Gemini %s timed out; trying next model", model)
            continue
        except (KeyError, IndexError, TypeError, ValueError) as error:
            # A model can occasionally return HTTP 200 with truncated,
            # schema-incomplete, or non-JSON content. Treat that response as
            # model-specific and preserve the configured fallback chain.
            log.warning(
                "Gemini %s returned an unusable response (%s); trying next model",
                model,
                error,
            )
            continue
        except httpx.HTTPError as error:
            log.warning("Gemini call failed on %s: %s", model, error)
            return None
    return None


def _post(model: str, key: str, body: dict, timeout: float) -> httpx.Response:
    return httpx.post(
        GEMINI_URL.format(model=model),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json=body,
        timeout=timeout,
    )
