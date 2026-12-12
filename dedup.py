"""
Bereinigung:
  1. Tracking-Parameter aus URLs entfernen
  2. URL-Duplikate entfernen
  3. Fast gleiche Titel zusammenführen (auch über Quellen hinweg)
  4. Meldungen entfernen, die in den letzten Ausgaben schon erschienen sind
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from config import HISTORY_WEEKS

RawItem = dict[str, Any]

TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|ref$|source$|medium$|campaign$|cmpid|_hs)")
_WORD = re.compile(r"[a-zäöüàéèç0-9]+")
STOP = {
    "the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "with", "at", "by", "from", "is", "are",
    "der", "die", "das", "und", "oder", "ein", "eine", "für", "mit", "von", "im", "in", "auf", "zu", "den", "des",
}


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(k.lower())]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower().removeprefix("www."), path, urlencode(query), ""))


def title_tokens(title: str) -> set[str]:
    return {w for w in _WORD.findall(title.lower()) if w not in STOP and len(w) > 2}


def similar(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def load_history(data_dir: Path, current_week: str, weeks: int = HISTORY_WEEKS) -> tuple[set[str], list[set[str]]]:
    """URLs und Titel der letzten veröffentlichten Meldungen (keep/watch)."""
    urls: set[str] = set()
    titles: list[set[str]] = []
    files = sorted(p for p in data_dir.glob("20*-KW*.json") if p.stem < current_week)[-weeks:]
    for f in files:
        try:
            for item in json.loads(f.read_text(encoding="utf-8")):
                if item.get("decision") in ("keep", "watch"):
                    urls.add(normalize_url(item.get("url", "")))
                    titles.append(title_tokens(item.get("title", "")))
        except (json.JSONDecodeError, OSError):
            continue
    return urls, titles


def deduplicate(items: list[RawItem], history: tuple[set[str], list[set[str]]] | None = None) -> tuple[list[RawItem], dict]:
    stats = {"input": len(items), "url_dup": 0, "title_dup": 0, "history": 0}
    hist_urls, hist_titles = history or (set(), [])

    # Höher gewichtete Quellen zuerst, damit bei Duplikaten die bessere Quelle bleibt
    items = sorted(items, key=lambda i: -float(i.get("weight", 1.0)))

    seen_urls: set[str] = set()
    kept: list[RawItem] = []
    kept_tokens: list[set[str]] = []
    for item in items:
        norm = normalize_url(item["url"])
        if norm in seen_urls:
            stats["url_dup"] += 1
            continue
        tokens = title_tokens(item["title"])
        if norm in hist_urls or any(similar(tokens, t) >= 0.8 for t in hist_titles if len(t) >= 4):
            stats["history"] += 1
            continue
        dup_of = next((k for k, t in zip(kept, kept_tokens) if len(tokens) >= 4 and similar(tokens, t) >= 0.75), None)
        if dup_of is not None:
            stats["title_dup"] += 1
            dup_of.setdefault("also_in", []).append(item.get("publisher") or item["source"])
            continue
        seen_urls.add(norm)
        kept.append(item)
        kept_tokens.append(tokens)
    stats["output"] = len(kept)
    return kept, stats
