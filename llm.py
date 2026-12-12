"""
Einheitlicher Zugang zu den Sprachmodellen (OpenAI oder Anthropic).

- liefert immer ein Python-Dict (JSON-Antwort)
- wiederholt fehlgeschlagene Aufrufe und weicht auf ein Ersatzmodell aus
- "mock" erzeugt deterministische Antworten für Tests ohne API-Key
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Callable

from config import MODELS, llm_provider

logger = logging.getLogger(__name__)

_MOCK_HANDLER: Callable[[str, str], dict] | None = None
_BROKEN_MODELS: set[str] = set()   # Modelle, die es beim Anbieter nicht gibt -> nicht erneut versuchen


def set_mock_handler(handler: Callable[[str, str], dict]) -> None:
    """Für Tests: Funktion (task, prompt) -> dict."""
    global _MOCK_HANDLER
    _MOCK_HANDLER = handler


def extract_json(text: str) -> Any:
    """Holt das erste JSON-Objekt oder -Array aus einer Modellantwort."""
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start = text.find(open_c)
        end = text.rfind(close_c)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError(f"Keine gültige JSON-Antwort: {text[:200]!r}")


def _call_openai(model: str, system: str, prompt: str, max_tokens: int) -> str:
    from openai import OpenAI

    client = OpenAI(timeout=180)
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "response_format": {"type": "json_object"},
        "max_completion_tokens": max_tokens,
    }
    # Reasoning-Modelle (gpt-5*, o*) brauchen wenig Denkaufwand für diese Aufgabe
    if model.startswith(("gpt-5", "gpt-6", "o3", "o4")):
        kwargs["reasoning_effort"] = "low"
    resp = client.chat.completions.create(**kwargs)
    return resp.choices[0].message.content or ""


def _call_anthropic(model: str, system: str, prompt: str, max_tokens: int) -> str:
    import anthropic

    client = anthropic.Anthropic(timeout=180)
    resp = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system + "\nAntworte ausschliesslich mit gültigem JSON.",
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(block.text for block in resp.content if getattr(block, "type", "") == "text")


def complete_json(task: str, system: str, prompt: str, max_tokens: int = 4000) -> dict:
    """
    task: "score" oder "digest" (bestimmt das Modell).
    Wirft RuntimeError, wenn alle Versuche scheitern.
    """
    provider = llm_provider()
    if provider == "mock":
        if _MOCK_HANDLER is None:
            raise RuntimeError("Mock-Modus ohne Handler")
        return _MOCK_HANDLER(task, prompt)

    models = MODELS[provider]
    attempts = [models[task], models[task], models["fallback"]]
    call = _call_openai if provider == "openai" else _call_anthropic
    last_exc: Exception | None = None

    attempts = [m for m in attempts if m not in _BROKEN_MODELS] or [models["fallback"]]
    for n, model in enumerate(attempts, 1):
        try:
            raw = call(model, system, prompt, max_tokens)
            result = extract_json(raw)
            if isinstance(result, list):
                result = {"items": result}
            if n > 1:
                logger.info("  LLM ok nach %d Versuchen (Modell %s)", n, model)
            return result
        except Exception as exc:  # noqa: BLE001 – jede Störung soll den Lauf nicht abbrechen
            last_exc = exc
            msg = str(exc).lower()
            if "model" in msg and ("not found" in msg or "does not exist" in msg or "invalid model" in msg):
                _BROKEN_MODELS.add(model)
                logger.warning("  Modell %s nicht verfügbar – nutze Ersatzmodell", model)
            logger.warning("  LLM-Versuch %d/%d mit %s fehlgeschlagen: %s", n, len(attempts), model, str(exc)[:300])
            time.sleep(2 * n)
    raise RuntimeError(f"LLM-Aufruf gescheitert: {last_exc}")


def provider_label() -> str:
    provider = llm_provider()
    if provider == "mock":
        return "Testmodus (ohne KI)"
    m = MODELS[provider]
    return f"{provider} · {m['score']} / {m['digest']}"


def has_credentials() -> bool:
    provider = llm_provider()
    if provider == "mock":
        return True
    key = "OPENAI_API_KEY" if provider == "openai" else "ANTHROPIC_API_KEY"
    return bool(os.environ.get(key))
