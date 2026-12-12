"""
Wochenausgabe erstellen: Das stärkere Modell liest die bewerteten Meldungen und
schreibt Kurzfazit, Einordnung, Experimente und Hinweise je Bereich.
Meldungen werden über ihre id referenziert, damit Links und Quellen nie verloren gehen.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from config import BEREICHE, MAX_EXPERIMENTS, MAX_TOP_STORIES, MAX_WATCHLIST
from llm import complete_json
from score import SYSTEM, clean_de

logger = logging.getLogger(__name__)

Item = dict[str, Any]

PROMPT = """Erstelle aus den bewerteten Meldungen die Wochenausgabe des Radars für Sinnvoll Gastro.
Nutze nur diese Meldungen. Keine neuen Fakten. Schweizer Hochdeutsch, kein ß.

Antworte als JSON:
{{
  "headline": "Die Geschichte der Woche in einem Satz (max. 110 Zeichen)",
  "kurzfazit": ["3 Punkte, je 1 Satz: Was muss die Geschäftsleitung diese Woche wissen?"],
  "top": [{{"id": "…", "einordnung": "1-2 Sätze: Warum gerade jetzt wichtig, ggf. Bezug zu anderen Meldungen"}}],
  "experimente": [{{
      "titel": "kurzer Name", "beschreibung": "Was genau testen, in welchem Betrieb/Kanal, 2 Sätze",
      "bereich": "einer aus: {bereiche}", "aufwand": "gering|mittel|hoch",
      "messgroesse": "woran Erfolg messen", "quellen": ["id", "…"]
  }}],
  "agentic_booking": "2-4 Sätze zu AI-Agenten, AI-Suche, MCP und Buchen über Assistenten – oder leer, wenn nichts dabei ist",
  "recht": "1-3 Sätze zu EU AI Act, nDSG, DSGVO oder anderen Regeln – oder leer",
  "bereiche": {{"<Bereich>": "1 Satz: das Wichtigste der Woche für diesen Bereich"}},
  "watchlist": [{{"id": "…", "kommentar": "1 Satz: Was müsste passieren, damit es relevant wird?"}}]
}}

Regeln:
- top: {max_top} oder weniger, nur Meldungen mit decision=keep, die wichtigste zuerst.
- experimente: höchstens {max_exp}, konkret und in 90 Tagen machbar; lieber weniger als beliebige.
- bereiche: nur Bereiche mit echtem Inhalt.
- watchlist: höchstens {max_watch}, aus decision=watch.

MELDUNGEN:
{items}"""


def _payload(items: list[Item]) -> str:
    rows = [
        {
            "id": i["id"], "decision": i["decision"], "score": i["score"], "thema": i["thema"],
            "bereiche": i["bereiche"], "titel": i["titel_de"], "quelle": i.get("publisher") or i["source"],
            "zusammenfassung": i["summary_de"], "relevanz_sinnvoll": i["why_sinnvoll_de"],
            "naechster_schritt": i["action_de"], "aufwand": i["aufwand"],
        }
        for i in items
    ]
    return json.dumps(rows, ensure_ascii=False, indent=1)


def fallback_digest(items: list[Item]) -> dict:
    """Ausgabe ohne zweites Modell – aus den Einzelbewertungen zusammengesetzt."""
    keep = [i for i in items if i["decision"] == "keep"][:MAX_TOP_STORIES]
    watch = [i for i in items if i["decision"] == "watch"][:MAX_WATCHLIST]
    lead = keep[0]["titel_de"] if keep else "Ruhige Woche"
    return {
        "headline": lead,
        "kurzfazit": [i["summary_de"] for i in keep[:3] if i["summary_de"]],
        "top": [{"id": i["id"], "einordnung": i["why_sinnvoll_de"]} for i in keep],
        "experimente": [],
        "agentic_booking": "",
        "recht": "",
        "bereiche": {},
        "watchlist": [{"id": i["id"], "kommentar": i["action_de"]} for i in watch],
        "fallback": True,
    }


def _sanitize(d: dict, items: list[Item]) -> dict:
    ids = {i["id"]: i for i in items}
    keep_ids = {i["id"] for i in items if i["decision"] == "keep"}
    watch_ids = {i["id"] for i in items if i["decision"] == "watch"}

    top = [t for t in d.get("top", []) if isinstance(t, dict) and t.get("id") in keep_ids][:MAX_TOP_STORIES]
    used = {t["id"] for t in top}
    # Keep-Meldungen, die das Modell übergangen hat, hinten anhängen
    for i in items:
        if i["decision"] == "keep" and i["id"] not in used and len(top) < MAX_TOP_STORIES:
            top.append({"id": i["id"], "einordnung": ""})
    watch = [w for w in d.get("watchlist", []) if isinstance(w, dict) and w.get("id") in watch_ids][:MAX_WATCHLIST]

    exps = []
    for e in d.get("experimente", [])[:MAX_EXPERIMENTS]:
        if isinstance(e, dict) and e.get("titel"):
            e["quellen"] = [q for q in e.get("quellen", []) if q in ids]
            e["bereich"] = e.get("bereich") if e.get("bereich") in BEREICHE else ""
            exps.append({k: clean_de(v) if isinstance(v, str) else v for k, v in e.items()})

    bereiche = {b: clean_de(t) for b, t in (d.get("bereiche") or {}).items() if b in BEREICHE and t}
    return {
        "headline": clean_de(d.get("headline")) or (items[0]["titel_de"] if items else ""),
        "kurzfazit": [clean_de(k) for k in d.get("kurzfazit", []) if k][:4],
        "top": [{"id": t["id"], "einordnung": clean_de(t.get("einordnung"))} for t in top],
        "experimente": exps,
        "agentic_booking": clean_de(d.get("agentic_booking")),
        "recht": clean_de(d.get("recht")),
        "bereiche": bereiche,
        "watchlist": [{"id": w["id"], "kommentar": clean_de(w.get("kommentar"))} for w in watch],
    }


def generate_digest(items: list[Item]) -> dict:
    relevant = [i for i in items if i["decision"] in ("keep", "watch")]
    if not relevant:
        return {**fallback_digest([]), "headline": "Keine relevanten Meldungen diese Woche"}
    prompt = PROMPT.format(
        bereiche=", ".join(BEREICHE), max_top=MAX_TOP_STORIES, max_exp=MAX_EXPERIMENTS,
        max_watch=MAX_WATCHLIST, items=_payload(relevant),
    )
    try:
        raw = complete_json("digest", SYSTEM, prompt, max_tokens=8000)
        return _sanitize(raw, items)
    except Exception as exc:  # noqa: BLE001
        logger.error("Digest fehlgeschlagen, nutze Ersatzfassung: %s", exc)
        return _sanitize(fallback_digest(items), items) | {"fallback": True}
