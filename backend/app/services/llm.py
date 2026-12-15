"""Thin Gemini client used for AI search. Optional: without GEMINI_API_KEY
every function returns None and CineDNA falls back to its rule-based search."""
from __future__ import annotations

import json
import logging
import os
from typing import Any

import httpx

log = logging.getLogger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODELS = ("gemini-2.5-flash", "gemini-flash-latest")


def llm_enabled() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def _models() -> tuple[str, ...]:
    configured = os.getenv("GEMINI_MODEL", "").strip()
    return (configured, *DEFAULT_MODELS) if configured else DEFAULT_MODELS


def generate_json(prompt: str, schema: dict, *, timeout: float = 15.0, temperature: float = 0.2) -> Any | None:
    """Ask Gemini for JSON matching ``schema``. Returns None on any failure."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
            "responseSchema": schema,
            # Search needs fast answers, not long hidden reasoning.
            "thinkingConfig": {"thinkingBudget": 0},
        },
    }
    for model in _models():
        try:
            response = httpx.post(
                GEMINI_URL.format(model=model),
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json=body,
                timeout=timeout,
            )
            if response.status_code in (400, 404) and "thinking" in response.text.lower():
                body["generationConfig"].pop("thinkingConfig", None)
                response = httpx.post(
                    GEMINI_URL.format(model=model),
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                    json=body,
                    timeout=timeout,
                )
            if response.status_code == 404:
                continue  # model name retired; try the next one
            response.raise_for_status()
            payload = response.json()
            text = payload["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as error:
            log.warning("Gemini call failed on %s: %s", model, error)
            return None
    return None
