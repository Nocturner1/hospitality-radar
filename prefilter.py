"""
Vorfilter ohne KI: vergibt Punkte nach Stichworten und wählt die Artikel aus,
die das Sprachmodell bewerten soll. So landen keine Android- oder Cloud-Datenbank-
Meldungen mehr im Radar, und Hotel-Quellen werden nicht von Tech-Blogs verdrängt.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from config import (
    KW_AGENTIC,
    KW_HOSPITALITY,
    KW_NEGATIVE,
    KW_REGULATION,
    KW_SWISS,
    KW_TECH,
    KW_VENDORS,
    MAX_SCORE_ITEMS,
    PREFILTER_MIN,
)

Item = dict[str, Any]
_LETTER = "a-zäöüàâéèêçß0-9"


@lru_cache(maxsize=None)
def _pattern(terms: tuple[str, ...]) -> re.Pattern:
    parts = []
    for term in terms:
        t = term.strip().lower()
        if not t:
            continue
        # Kurze Begriffe (ai, ki, ota, zug …) nur als ganzes Wort, längere auch als Wortanfang
        tail = f"(?![{_LETTER}])" if len(t) <= 4 else ""
        parts.append(f"(?<![{_LETTER}]){re.escape(t)}{tail}")
    return re.compile("|".join(parts), re.IGNORECASE)


def hits(text: str, terms: list[str]) -> int:
    return len({m.group(0).lower() for m in _pattern(tuple(terms)).finditer(text)})


def analyse(item: Item) -> dict:
    text = f"{item.get('title', '')} {item.get('title', '')} {item.get('description', '')}"
    return {
        "hosp": hits(text, KW_HOSPITALITY),
        "tech": hits(text, KW_TECH),
        "agentic": hits(text, KW_AGENTIC),
        "swiss": hits(text, KW_SWISS),
        "vendor": hits(text, KW_VENDORS),
        "reg": hits(text, KW_REGULATION),
        "neg": hits(text, KW_NEGATIVE),
    }


def prefilter_score(item: Item) -> tuple[float, str]:
    """Gibt (Punkte, Grund) zurück. Punkte < 0 = ausgeschlossen."""
    a = analyse(item)
    kind = item.get("kind", "hospitality")
    hosp, tech = min(a["hosp"], 4), min(a["tech"], 4)

    # Pflichtbedingungen je Quellentyp
    if kind == "ai_platform":
        t = analyse({"title": item.get("title", ""), "description": ""})
        if not (t["hosp"] or t["agentic"] or t["vendor"] or a["hosp"] >= 2):
            return -1, "AI-Plattform ohne Bezug zu Reisen, Buchen oder Suche"
    if kind in ("hospitality", "travel_tech") and not (tech or a["vendor"] or a["reg"]):
        return -1, "Branchenmeldung ohne Digital-/Tech-Bezug"
    if kind == "query" and not (hosp or a["vendor"] or a["swiss"] or (a["agentic"] and tech)):
        return -1, "Suchtreffer ohne Branchenbezug"
    if a["neg"] >= 2 or (a["neg"] and not hosp):
        return -1, "Ausschlussthema"

    points = (
        1.2 * hosp
        + 1.0 * tech
        + 1.5 * min(a["vendor"], 2)
        + 1.0 * min(a["swiss"], 2)
        + 0.8 * min(a["reg"], 2)
        + (1.0 if hosp and tech else 0)          # Kombination Branche × Technik ist der Kern
        - 1.5 * a["neg"]
    )
    if kind == "swiss":
        points += 1.0
    points *= float(item.get("weight", 1.0))
    if not item.get("description") and kind != "query":
        points -= 0.3
    return round(points, 2), "ok"


def select_for_scoring(items: list[Item], limit: int = MAX_SCORE_ITEMS) -> tuple[list[Item], dict]:
    stats = {"input": len(items), "excluded": 0, "below_min": 0, "capped": 0}
    candidates: list[Item] = []
    for item in items:
        points, reason = prefilter_score(item)
        item["prefilter"] = points
        if points < 0:
            stats["excluded"] += 1
            continue
        if points < PREFILTER_MIN:
            stats["below_min"] += 1
            continue
        candidates.append(item)

    candidates.sort(key=lambda i: -i["prefilter"])
    per_source: dict[str, int] = {}
    selected: list[Item] = []
    for item in candidates:
        src = item["source"]
        if per_source.get(src, 0) >= int(item.get("cap", 8)):
            stats["capped"] += 1
            continue
        per_source[src] = per_source.get(src, 0) + 1
        selected.append(item)
        if len(selected) >= limit:
            break
    stats["selected"] = len(selected)
    stats["per_source"] = per_source
    return selected, stats
