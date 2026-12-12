"""Tests ohne Internet und ohne API-Key:  python -m pytest -q"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures"
sys.path.insert(0, str(ROOT))

from config import Source  # noqa: E402
from dedup import deduplicate, normalize_url  # noqa: E402
from fetch import parse_feed, split_google_title  # noqa: E402
from llm import extract_json  # noqa: E402
from prefilter import prefilter_score, select_for_scoring  # noqa: E402


def item(title, desc="", kind="hospitality", source="X", weight=1.0):
    return {"title": title, "description": desc, "kind": kind, "source": source, "publisher": source,
            "url": f"https://ex.org/{abs(hash(title))}", "weight": weight, "cap": 8, "published_at": "2026-12-08"}


# --- Vorfilter -------------------------------------------------------------
def test_prefilter_keeps_hotel_ai():
    assert prefilter_score(item("Hotels test AI agents for direct booking", "Chain pilots chatbot"))[0] > 3


def test_prefilter_drops_generic_tech_from_ai_platform():
    assert prefilter_score(item("BigQuery measures is now GA for AI accuracy", "data warehouse", "ai_platform"))[0] < 0
    assert prefilter_score(item("New Pixel features for Android", "phone", "ai_platform"))[0] < 0


def test_prefilter_keeps_search_news_from_ai_platform():
    assert prefilter_score(item("Google Search adds AI Mode for travel planning", "", "ai_platform"))[0] > 0


def test_prefilter_short_words_whole_word_only():
    # «Zugang» darf nicht als Kanton Zug, «Mail» nicht als «ai» zählen
    a = prefilter_score(item("Neuer Zugang zur Mailbox", "", "query"))
    assert a[0] < 0


def test_hospitality_needs_tech():
    assert prefilter_score(item("Hotel opens new spa in Bern", "Wellness"))[0] < 0


def test_source_cap():
    items = [item(f"Hotel AI booking agent pilot number {n}", "AI", source="Skift") for n in range(12)]
    for i in items:
        i["cap"] = 3
    sel, stats = select_for_scoring(items)
    assert len(sel) == 3 and stats["capped"] == 9


# --- Bereinigung ------------------------------------------------------------
def test_normalize_url_strips_tracking():
    assert normalize_url("https://www.Ex.org/a/?utm_source=x&id=7") == "https://ex.org/a?id=7"


def test_dedup_merges_similar_titles_and_history():
    a = item("Marriott launches AI booking assistant in ChatGPT", source="Skift", weight=1.2)
    b = item("Marriott launches AI booking assistant inside ChatGPT app", source="PhocusWire")
    c = item("Hilton tests robots in housekeeping across Europe")
    hist = ({normalize_url(c["url"])}, [])
    out, stats = deduplicate([b, a, c], hist)
    assert len(out) == 1 and out[0]["source"] == "Skift"
    assert out[0]["also_in"] == ["PhocusWire"] and stats["history"] == 1


# --- Feeds ------------------------------------------------------------------
def test_parse_feed_filters_old_and_cleans_html():
    src = Source("Test", ["https://ex.org/feed"], "hospitality")
    cutoff = datetime(2026, 12, 1, tzinfo=timezone.utc)
    items = parse_feed((FIX / "feed.xml").read_bytes(), src, src.urls[0], cutoff)
    assert len(items) == 1
    assert items[0]["description"] == "A chain pilots an AI agent for direct booking."
    assert items[0]["title"] == "Hotels test AI concierge & booking agent"


def test_parse_google_news():
    src = Source("htr", ["https://news.google.com/rss/search?q=x"], "swiss")
    items = parse_feed((FIX / "gnews.xml").read_bytes(), src, src.urls[0], datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert items[0]["title"] == "Luzerner Hotel setzt auf KI-Rezeption"
    assert items[0]["publisher"] == "htr hotelrevue" and items[0]["description"] == ""


def test_split_google_title():
    assert split_google_title("Titel - Skift", "") == "Titel"
    assert split_google_title("A - B - C", "C") == "A - B"


# --- JSON aus Modellantworten ----------------------------------------------
@pytest.mark.parametrize("raw", ['{"a": 1}', '```json\n{"a": 1}\n```', 'Hier: {"a": 1} danke'])
def test_extract_json(raw):
    assert extract_json(raw) == {"a": 1}


# --- Gesamtlauf mit Test-Modell ----------------------------------------------
def mock_llm(task, prompt):
    payload = json.loads(prompt.split("MELDUNGEN:\n", 1)[1])
    if task == "score":
        out = []
        for n, row in enumerate(payload):
            rel = 5 if "AI" in row["titel"] or "Agent" in row["titel"] else 2 + n % 2
            out.append({"id": row["id"], "relevanz": rel, "umsetzbarkeit": 3, "wirkung": 4, "neuigkeit": 3,
                        "belastbarkeit": 4, "werbung": False, "thema": "agentic_booking",
                        "bereiche": ["Revenue & Distribution", "Marketing"], "titel_de": "Test: " + row["titel"][:60],
                        "zusammenfassung": "Testzusammenfassung.", "relevanz_sinnvoll": "Testbegründung.",
                        "naechster_schritt": "Revenue: prüfen.", "aufwand": "gering", "zeithorizont": "jetzt"})
        return {"items": out}
    keep = [r["id"] for r in payload if r["decision"] == "keep"]
    watch = [r["id"] for r in payload if r["decision"] == "watch"]
    return {"headline": "Testausgabe", "kurzfazit": ["Punkt eins.", "Punkt zwei."],
            "top": [{"id": k, "einordnung": "Einordnung."} for k in keep[:3]] + [{"id": "erfunden"}],
            "experimente": [{"titel": "Test", "beschreibung": "B", "bereich": "Marketing", "aufwand": "gering",
                             "messgroesse": "Klicks", "quellen": keep[:1] + ["x"]}],
            "agentic_booking": "AB.", "recht": "", "bereiche": {"Marketing": "M.", "Unbekannt": "x"},
            "watchlist": [{"id": w, "kommentar": "K."} for w in watch[:2]]}


def test_end_to_end(tmp_path, monkeypatch):
    work = tmp_path / "radar"
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(".git", "debug", "weekly-reviews", "data", "__pycache__"))
    (work / "data").mkdir()
    (work / "weekly-reviews").mkdir()
    monkeypatch.setenv("RADAR_LLM_PROVIDER", "mock")
    monkeypatch.chdir(work)
    for mod in [m for m in list(sys.modules) if m in {"config", "llm", "score", "digest", "html_writer", "main", "dedup", "prefilter", "fetch"}]:
        del sys.modules[mod]
    sys.path.insert(0, str(work))
    try:
        import llm
        import main
        llm.set_mock_handler(mock_llm)
        assert main.run("2026-KW51", offline=str(FIX / "sample_items.json")) == 0
    finally:
        sys.path.remove(str(work))
    page = (work / "weekly-reviews" / "2026-KW51.html").read_text(encoding="utf-8")
    assert "Testausgabe" in page and "Zum Testen in den nächsten 90 Tagen" in page
    assert "erfunden" not in page and "Unbekannt" not in page
    assert (work / "weekly-reviews" / "2026-KW51.md").read_text(encoding="utf-8").startswith("# Hospitality AI Radar")
    index = (work / "index.html").read_text(encoding="utf-8")
    assert "weekly-reviews/2026-KW51.html" in index
    saved = json.loads((work / "data" / "2026-KW51.json").read_text(encoding="utf-8"))
    assert all("decision" in i for i in saved)
