"""
Feeds abrufen (parallel), Artikel der letzten Tage sammeln und für jede Quelle
festhalten, ob sie funktioniert hat (Quellenstatus).
"""

from __future__ import annotations

import html
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

import feedparser
import requests
from dateutil import parser as dateparser

from config import LOOKBACK_DAYS, Source

logger = logging.getLogger(__name__)

RawItem = dict[str, Any]

HEADERS = {
    # Viele Verlage blockieren unbekannte Bots; ein normaler Browser-Kopf plus Kontakt-Hinweis.
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 HospitalityRadar/2.0"
    ),
    "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5",
    "Accept-Language": "de-CH,de;q=0.9,en;q=0.8",
}

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clean_text(raw: str, limit: int = 700) -> str:
    text = html.unescape(_TAG_RE.sub(" ", raw or ""))
    text = _WS_RE.sub(" ", text).strip()
    return text[:limit]


def parse_date(entry: Any) -> datetime | None:
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        t = entry.get(attr)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass
    for attr in ("published", "updated", "created"):
        raw = entry.get(attr)
        if raw:
            try:
                dt = dateparser.parse(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except (ValueError, OverflowError):
                pass
    return None


def is_google_news(url: str) -> bool:
    return "news.google.com/rss" in url


def split_google_title(title: str, publisher: str) -> str:
    """Google News hängt « - Verlag» an den Titel an – entfernen."""
    if publisher and title.endswith(f" - {publisher}"):
        return title[: -len(publisher) - 3].strip()
    if " - " in title:
        head, tail = title.rsplit(" - ", 1)
        if len(tail) <= 40:
            return head.strip()
    return title.strip()


def parse_feed(content: bytes, source: Source, feed_url: str, cutoff: datetime) -> list[RawItem]:
    feed = feedparser.parse(content)
    items: list[RawItem] = []
    google = is_google_news(feed_url)
    for entry in feed.entries:
        pub = parse_date(entry)
        if pub and pub < cutoff:
            continue
        if pub is None and google:
            continue  # Google News ohne Datum ist unzuverlässig
        title = clean_text(entry.get("title", ""), 300)
        link = (entry.get("link") or "").strip()
        if not title or not link:
            continue

        publisher = ""
        if google:
            src = entry.get("source") or {}
            publisher = (src.get("title") if isinstance(src, dict) else getattr(src, "title", "")) or ""
            title = split_google_title(title, publisher)
            description = ""  # Google-News-Beschreibung wiederholt nur den Titel
        else:
            description = entry.get("summary", "") or ""
            if not description and entry.get("content"):
                description = entry["content"][0].get("value", "")
            description = clean_text(description)

        items.append(
            {
                "title": title,
                "url": link,
                "source": source.name,
                "publisher": publisher or source.name,
                "kind": source.kind,
                "weight": source.weight,
                "cap": source.cap,
                "lang": source.lang,
                "published_at": pub.isoformat() if pub else "",
                "description": description,
            }
        )
    return items


def fetch_source(source: Source, cutoff: datetime) -> tuple[list[RawItem], dict]:
    """Probiert die URLs der Quelle der Reihe nach; die erste funktionierende gewinnt."""
    status = {"name": source.name, "kind": source.kind, "ok": False, "url": "", "items": 0, "error": ""}
    errors = []
    for url in source.urls:
        for attempt in (1, 2):
            try:
                resp = requests.get(url, headers=HEADERS, timeout=20)
                if resp.status_code in (429, 500, 502, 503, 504) and attempt == 1:
                    time.sleep(3)
                    continue
                resp.raise_for_status()
                items = parse_feed(resp.content, source, url, cutoff)
                parsed = feedparser.parse(resp.content)
                if not parsed.entries:
                    raise ValueError("kein gültiger Feed (0 Einträge)")
                status.update(ok=True, url=url, items=len(items), error="")
                return items, status
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{url.split('?')[0]}: {str(exc)[:120]}")
                break
    status["error"] = " | ".join(errors)[:400]
    return [], status


def fetch_all(sources: list[Source], lookback_days: int = LOOKBACK_DAYS) -> tuple[list[RawItem], list[dict]]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    logger.info("Lade %d Quellen (ab %s) …", len(sources), cutoff.strftime("%d.%m.%Y"))
    all_items: list[RawItem] = []
    health: list[dict] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for items, status in pool.map(lambda s: fetch_source(s, cutoff), sources):
            all_items.extend(items)
            health.append(status)
            mark = "ok " if status["ok"] else "FEHLER"
            logger.info("  %s %-38s %3d  %s", mark, status["name"], status["items"], status["error"][:80])
    ok = sum(1 for h in health if h["ok"])
    logger.info("Quellen ok: %d/%d · Rohfunde: %d", ok, len(health), len(all_items))
    return all_items, health
