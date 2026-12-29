"""Thin Gemini client used for AI search. Optional: without GEMINI_API_KEY
every function returns None and CineDNA falls back to its rule-based search."""
from __future__ import annotations

import json
import logging
import os
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from time import monotonic
from typing import Any

import httpx

log = logging.getLogger(__name__)

_POOL = ThreadPoolExecutor(max_workers=16, thread_name_prefix="gemini")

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
    """Ask Gemini for JSON matching ``schema``. Returns None on any failure.

    All models share one time budget. A model that fails hands over at once; a
    model still silent halfway through gets a second model racing it, so one
    slow endpoint cannot use up the whole budget on its own.
    """
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        log.info("Gemini fallback: no API key")
        return None
    deadline = monotonic() + timeout
    # A second clock for the waiting, apart from the per-request budget above.
    end = time.monotonic() + timeout
    models = iter(_models())
    pending: dict = {}
    reasons: list[str] = []

    def start() -> None:
        model = next(models, None)
        if model is None:
            return
        remaining = deadline - monotonic()
        if remaining > 0:
            future = _POOL.submit(_attempt, model, key, prompt, schema, temperature, remaining, deadline)
            pending[future] = model

    start()
    hedged = False
    while pending:
        left = end - time.monotonic()
        if left <= 0:
            break
        until_hedge = left - timeout / 2
        can_hedge = not hedged and until_hedge > 0
        done, _ = wait(pending, timeout=until_hedge if can_hedge else left, return_when=FIRST_COMPLETED)
        if not done:
            if not can_hedge:
                break
            hedged = True
            log.info("Gemini slow after %.1fs; also asking the next model", timeout / 2)
            start()
            continue
        for future in done:
            model = pending.pop(future)
            outcome, value = future.result()
            if outcome == "ok":
                return value
            reasons.append(f"{model}: {value}")
            if outcome == "stop":
                log.info("Gemini fallback: %s", "; ".join(reasons))
                return None
        if not pending:
            start()
    reasons += [f"{model}: no answer within {timeout:.0f}s" for model in pending.values()]
    log.info("Gemini fallback: %s", "; ".join(reasons) or "time budget used up")
    return None


def _attempt(
    model: str, key: str, prompt: str, schema: dict,
    temperature: float, remaining: float, deadline: float,
) -> tuple[str, Any]:
    """One model: ("ok", data), ("next", reason) or ("stop", reason)."""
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
                return "next", "no time left to retry"
            generation.pop("thinkingConfig", None)
            response = _post(model, key, body, remaining)
        if response.status_code in (404, 429) or response.status_code >= 500:
            log.warning("Gemini %s unavailable (%s); trying next model", model, response.status_code)
            return "next", f"HTTP {response.status_code}"
        response.raise_for_status()
        payload = response.json()
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
        return "ok", json.loads(text)
    except httpx.TimeoutException:
        log.warning("Gemini %s timed out; trying next model", model)
        return "next", "timed out"
    except (KeyError, IndexError, TypeError, ValueError) as error:
        # A model can occasionally return HTTP 200 with truncated,
        # schema-incomplete, or non-JSON content. Treat that response as
        # model-specific and preserve the configured fallback chain.
        log.warning("Gemini %s returned an unusable response (%s); trying next model", model, error)
        return "next", f"unusable response ({type(error).__name__})"
    except httpx.HTTPError as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        log.warning("Gemini call failed on %s: %s", model, status or type(error).__name__)
        return "stop", f"HTTP {status}" if status else type(error).__name__


def _post(model: str, key: str, body: dict, timeout: float) -> httpx.Response:
    return httpx.post(
        GEMINI_URL.format(model=model),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        json=body,
        timeout=timeout,
    )
