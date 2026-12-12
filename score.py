"""
Bewertung der vorgefilterten Artikel durch das Sprachmodell – in Paketen,
damit das Modell Meldungen untereinander vergleichen kann und der Lauf günstig bleibt.
Bewertet wird aus Sicht von Sinnvoll Gastro (prompts/profil.md).
"""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from config import BEREICHE, SCORE_BATCH_SIZE, SCORE_WEIGHTS, THEMEN, THRESHOLD_KEEP, THRESHOLD_WATCH
from llm import complete_json

logger = logging.getLogger(__name__)

Item = dict[str, Any]
PROFILE = (Path(__file__).parent / "prompts" / "profil.md").read_text(encoding="utf-8")

SYSTEM = f"""Du bist Analyst für Digitalisierung und KI in der Hotellerie und Gastronomie.
Du bewertest Meldungen für einen wöchentlichen Radar. Sei streng: Die meisten Meldungen sind
nur mittelmässig relevant. Erfinde keine Fakten; stütze dich nur auf Titel und Beschreibung.

{PROFILE}"""

PROMPT = """Bewerte jede der folgenden Meldungen. Antworte als JSON:
{{"items": [
  {{
    "id": "<id wie geliefert>",
    "relevanz": 1-5,        // Bedeutung für Sinnvoll Gastro (5 = betrifft uns direkt und bald)
    "umsetzbarkeit": 1-5,   // Kann Sinnvoll in 90 Tagen etwas testen, nutzen oder entscheiden?
    "wirkung": 1-5,         // Strategische Wirkung auf Hotellerie/Gastro in 24 Monaten
    "neuigkeit": 1-5,       // Wirklich neu? (1 = bekannt/aufgewärmt)
    "belastbarkeit": 1-5,   // Faktenlage: 5 = Daten/offizielle Ankündigung, 1 = Werbung/Spekulation
    "werbung": true/false,  // reine Produktwerbung oder PR ohne Substanz
    "thema": "{themen}",
    "bereiche": ["…"],      // 1-3 aus: {bereiche}
    "titel_de": "prägnanter deutscher Titel, max. 90 Zeichen",
    "zusammenfassung": "Was ist passiert? 1-2 Sätze, konkret, mit Zahlen falls vorhanden",
    "relevanz_sinnvoll": "Warum zählt das für Sinnvoll Gastro? 1-2 Sätze, konkret auf Betriebe/Systeme/Segmente bezogen",
    "naechster_schritt": "Ein konkreter nächster Schritt mit Verantwortungsbereich, oder 'Beobachten: …'",
    "aufwand": "gering|mittel|hoch",
    "zeithorizont": "jetzt|6-12 Monate|beobachten"
  }}
]}}

Regeln:
- Schreibe Schweizer Hochdeutsch: ä, ö, ü verwenden, kein ß (immer ss).
- Kein Hype, keine Floskeln wie «revolutioniert» oder «Game Changer».
- Ist die Beschreibung leer, bewerte vorsichtig nur anhand des Titels (belastbarkeit max. 3).
- relevanz 4-5 nur, wenn eine Hotel- oder Gastrogruppe wie Sinnvoll konkret handeln oder sich vorbereiten sollte.

MELDUNGEN:
{items}"""

FALLBACK = {
    "relevanz": 1, "umsetzbarkeit": 1, "wirkung": 1, "neuigkeit": 1, "belastbarkeit": 1, "werbung": False,
    "thema": "market", "bereiche": [], "titel_de": "", "zusammenfassung": "", "relevanz_sinnvoll": "",
    "naechster_schritt": "", "aufwand": "mittel", "zeithorizont": "beobachten",
}


def clean_de(text: Any) -> str:
    return str(text or "").replace("ß", "ss").strip()


def _clamp(value: Any) -> int:
    try:
        return max(1, min(5, int(round(float(value)))))
    except (TypeError, ValueError):
        return 1


def total_score(r: dict) -> float:
    return round(sum(_clamp(r.get(k)) * w for k, w in SCORE_WEIGHTS.items()), 2)


def decide(r: dict, score: float) -> str:
    if r.get("werbung"):
        return "reject"
    rel = _clamp(r.get("relevanz"))
    if score >= THRESHOLD_KEEP and rel >= 3:
        return "keep"
    if score >= THRESHOLD_WATCH and rel >= 2:
        return "watch"
    return "reject"


def _batch_payload(batch: list[Item]) -> str:
    rows = []
    for item in batch:
        rows.append({
            "id": item["id"],
            "titel": item["title"],
            "quelle": item.get("publisher") or item["source"],
            "datum": item.get("published_at", "")[:10],
            "beschreibung": item.get("description", "")[:600],
        })
    return json.dumps(rows, ensure_ascii=False, indent=1)


def _score_batch(batch: list[Item]) -> dict[str, dict]:
    prompt = PROMPT.format(
        themen="|".join(THEMEN), bereiche=", ".join(BEREICHE), items=_batch_payload(batch)
    )
    try:
        result = complete_json("score", SYSTEM, prompt, max_tokens=6000)
        return {str(r.get("id")): r for r in result.get("items", []) if isinstance(r, dict)}
    except Exception as exc:  # noqa: BLE001
        logger.error("Bewertung eines Pakets fehlgeschlagen: %s", exc)
        return {}


def score_all(items: list[Item]) -> list[Item]:
    for n, item in enumerate(items):
        item["id"] = f"m{n + 1:02d}"
    batches = [items[i : i + SCORE_BATCH_SIZE] for i in range(0, len(items), SCORE_BATCH_SIZE)]
    logger.info("Bewerte %d Meldungen in %d Paketen …", len(items), len(batches))

    results: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for part in pool.map(_score_batch, batches):
            results.update(part)

    # Pakete, die fehlten, einzeln nachbewerten
    missing = [i for i in items if i["id"] not in results]
    if missing:
        logger.info("Nachbewertung einzeln: %d Meldungen", len(missing))
        for item in missing:
            results.update(_score_batch([item]))

    scored: list[Item] = []
    for item in items:
        r = {**FALLBACK, **results.get(item["id"], {})}
        failed = item["id"] not in results
        score = total_score(r)
        bereiche = [b for b in (r.get("bereiche") or []) if b in BEREICHE][:3]
        thema = r.get("thema") if r.get("thema") in THEMEN else "market"
        scored.append({
            **item,
            **{k: _clamp(r.get(k)) for k in SCORE_WEIGHTS},
            "score": score,
            "decision": "reject" if failed else decide(r, score),
            "scoring_failed": failed,
            "werbung": bool(r.get("werbung")),
            "thema": thema,
            "bereiche": bereiche,
            "titel_de": clean_de(r.get("titel_de")) or item["title"],
            "summary_de": clean_de(r.get("zusammenfassung")),
            "why_sinnvoll_de": clean_de(r.get("relevanz_sinnvoll")),
            "action_de": clean_de(r.get("naechster_schritt")),
            "aufwand": r.get("aufwand") if r.get("aufwand") in ("gering", "mittel", "hoch") else "mittel",
            "zeithorizont": r.get("zeithorizont") if r.get("zeithorizont") in ("jetzt", "6-12 Monate", "beobachten") else "beobachten",
        })
    scored.sort(key=lambda i: -i["score"])
    return scored
