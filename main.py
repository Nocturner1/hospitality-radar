"""
Hospitality AI Radar – Hauptablauf

  1. Quellen laden (parallel, mit Ersatz-URLs und Quellenstatus)
  2. Bereinigen: Duplikate und bereits gemeldete Themen entfernen
  3. Vorfilter: nur Meldungen mit Branchen- und Technikbezug
  4. Bewerten aus Sicht von Sinnvoll Gastro (Sprachmodell, in Paketen)
  5. Wochenausgabe erstellen (stärkeres Modell)
  6. Wochenseite, Markdown, Daten und Startseite schreiben

Aufruf:
  python main.py                 # normaler Lauf
  python main.py --dry-run       # nichts ins Repo schreiben, Ergebnis in debug/
  python main.py --week 2026-KW51
  python main.py --offline tests/fixtures/sample_items.json   # ohne Internet (Tests)
  RADAR_LLM_PROVIDER=mock python main.py --offline …          # ohne KI (Tests)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

from config import SOURCES  # noqa: E402
from dedup import deduplicate, load_history  # noqa: E402
from digest import generate_digest  # noqa: E402
from fetch import fetch_all  # noqa: E402
from llm import has_credentials, provider_label  # noqa: E402
from prefilter import select_for_scoring  # noqa: E402
from score import score_all  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("radar")


def week_id_now() -> str:
    y, w, _ = datetime.now(timezone.utc).isocalendar()
    return f"{y}-KW{w:02d}"


def debug_dump(name: str, data) -> None:
    out = ROOT / "debug" / name
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def run(week_id: str, dry_run: bool = False, offline: str | None = None) -> int:
    logger.info("Hospitality AI Radar · %s · %s", week_id, provider_label())
    if not has_credentials():
        logger.error("Kein API-Key: OPENAI_API_KEY oder ANTHROPIC_API_KEY setzen.")
        return 1

    # 1. Laden
    if offline:
        raw = json.loads(Path(offline).read_text(encoding="utf-8"))
        health = [{"name": n, "kind": "offline", "ok": True, "url": "", "items": c, "error": ""}
                  for n, c in sorted({i["source"]: sum(1 for j in raw if j["source"] == i["source"]) for i in raw}.items())]
    else:
        raw, health = fetch_all(SOURCES)
    debug_dump(f"{week_id}_1_raw.json", raw)
    if not raw:
        logger.error("Keine Artikel geladen – Abbruch. Quellenstatus prüfen.")
        debug_dump(f"{week_id}_health.json", health)
        return 1

    # 2. Bereinigen
    clean, dstats = deduplicate(raw, load_history(ROOT / "data", week_id))
    logger.info("Bereinigung: %s", dstats)

    # 3. Vorfilter
    selected, pstats = select_for_scoring(clean)
    logger.info("Vorfilter: %d ausgewählt, %d ausgeschlossen, %d zu schwach, %d über Quellen-Limit",
                pstats["selected"], pstats["excluded"], pstats["below_min"], pstats["capped"])
    debug_dump(f"{week_id}_2_selected.json", selected)
    if not selected:
        logger.warning("Nach dem Vorfilter bleibt nichts übrig.")

    # 4. Bewerten
    items = score_all(selected) if selected else []
    failed = sum(1 for i in items if i.get("scoring_failed"))
    if items and failed == len(items):
        logger.error("Alle Bewertungen fehlgeschlagen (API-Key, Guthaben oder Modellname prüfen). Nichts veröffentlicht.")
        return 1
    debug_dump(f"{week_id}_3_scored.json", items)
    counts = {d: sum(1 for i in items if i["decision"] == d) for d in ("keep", "watch", "reject")}
    logger.info("Ergebnis: %s (fehlgeschlagen: %d)", counts, failed)

    # 5. Ausgabe
    digest = generate_digest(items)
    debug_dump(f"{week_id}_4_digest.json", digest)

    meta = {
        "week_id": week_id,
        "run_date": datetime.now(timezone.utc).date().isoformat(),
        "model": provider_label(),
        "fallback": bool(digest.pop("fallback", False)),
        "funnel": {"raw": len(raw), "dedup": len(clean), "selected": len(selected), **counts},
        "dedup": dstats,
        "prefilter": {k: v for k, v in pstats.items() if k != "per_source"},
        "health": health,
    }
    if dry_run:
        logger.info("[Probelauf] Nichts geschrieben. Vorschau in debug/.")
        from html_writer import render_week
        (ROOT / "debug" / f"{week_id}.html").write_text(render_week(digest, items, meta), encoding="utf-8")
        return 0

    # 6. Schreiben
    from html_writer import rebuild_index, write_week
    write_week(digest, items, meta)
    rebuild_index()
    logger.info("Fertig: %s", week_id)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Hospitality AI Radar")
    ap.add_argument("--dry-run", action="store_true", help="nichts ins Repo schreiben")
    ap.add_argument("--week", default=None, help="z. B. 2026-KW51 (Standard: aktuelle Woche)")
    ap.add_argument("--offline", default=None, help="Artikel aus JSON-Datei statt aus dem Internet")
    ap.add_argument("--rebuild-index", action="store_true", help="nur die Startseite neu bauen")
    ap.add_argument("--check-sources", action="store_true", help="nur prüfen, welche Quellen erreichbar sind")
    args = ap.parse_args()

    if args.check_sources:
        _, health = fetch_all(SOURCES)
        bad = [h for h in health if not h["ok"]]
        print(f"\n{len(health) - len(bad)} von {len(health)} Quellen erreichbar")
        for h in sorted(health, key=lambda h: (h["ok"], h["name"])):
            print(f"  {'OK    ' if h['ok'] else 'FEHLER'} {h['name']:<40} {h['items']:>3}  {h['url'] or h['error']}")
        sys.exit(0)

    if args.rebuild_index:
        from html_writer import rebuild_index
        rebuild_index()
        sys.exit(0)
    week = args.week or week_id_now()
    if "-KW" not in week:  # Kurzform «KW51» akzeptieren
        week = f"{datetime.now(timezone.utc).year}-{week.upper()}"
    sys.exit(run(week, dry_run=args.dry_run, offline=args.offline))
