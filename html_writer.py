"""
Schreibt die Wochenseite (HTML + Markdown), speichert die Daten und baut die Startseite neu.
"""

from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from config import BEREICHE, SITE_SUBTITLE, SITE_TITLE, THEMEN

logger = logging.getLogger(__name__)

ROOT = Path(__file__).parent
DATA = ROOT / "data"
DIGESTS = DATA / "digests"
REVIEWS = ROOT / "weekly-reviews"
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember"]

Item = dict[str, Any]


def e(value: Any) -> str:
    return html.escape(str(value or ""), quote=True)


def safe_url(url: str) -> str:
    return e(url) if re.match(r"^https?://", url or "") else "#"


def de_date(iso: str) -> str:
    try:
        d = datetime.fromisoformat(iso)
        return f"{d.day}. {MONTHS[d.month - 1]} {d.year}"
    except (ValueError, TypeError):
        return ""


def short_date(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d.%m.")
    except (ValueError, TypeError):
        return ""


def page(title: str, body: str, depth: int, description: str = "", script: str = "") -> str:
    up = "../" * depth
    return f"""<!DOCTYPE html>
<html lang="de-CH">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description or SITE_SUBTITLE)}">
<meta name="robots" content="noindex, nofollow">
<link rel="stylesheet" href="{up}assets/radar.css">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%231f2326'/%3E%3Ccircle cx='16' cy='16' r='9' fill='none' stroke='%23c8a96e' stroke-width='2.5'/%3E%3Ccircle cx='16' cy='16' r='3' fill='%23c8a96e'/%3E%3C/svg%3E">
</head>
<body>
<header class="top"><div class="wrap">
  <a class="brand" href="{up}index.html">Hospitality <span>AI</span> Radar</a>
  <nav><a href="{up}index.html">Alle Ausgaben</a><a href="{up}index.html#methode">So funktioniert's</a></nav>
</div></header>
{body}
<footer><div class="wrap">
  <span>{e(SITE_TITLE)} · automatisch erstellt, jeden Montag · Sinnvoll Gastro, Sales &amp; Marketing</span>
  <span>Alle Angaben ohne Gewähr – Originalquellen prüfen</span>
</div></footer>
{script}
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Wochenseite
# ---------------------------------------------------------------------------

def _tags(item: Item) -> str:
    tags = [f'<span class="tag teal">{e(b)}</span>' for b in item.get("bereiche", [])]
    horizon = item.get("zeithorizont", "")
    if horizon == "jetzt":
        tags.append('<span class="tag gold">Jetzt handeln</span>')
    elif horizon:
        tags.append(f'<span class="tag">{e(horizon)}</span>')
    if item.get("aufwand"):
        tags.append(f'<span class="tag">Aufwand {e(item["aufwand"])}</span>')
    pct = int(min(5, item.get("score", 0)) / 5 * 100)
    tags.append(f'<span class="score" title="Gesamtwertung">Wertung {item.get("score", 0):.1f}'
                f'<span class="bar"><i style="width:{pct}%"></i></span></span>')
    return "".join(tags)


def _card(item: Item, rank: int, einordnung: str) -> str:
    publisher = item.get("publisher") or item.get("source")
    also = item.get("also_in") or []
    also_txt = f" · auch bei {e(', '.join(sorted(set(also))[:3]))}" if also else ""
    orig = item["title"] if item["title"].strip().lower() != item["titel_de"].strip().lower() else ""
    data_b = e("|".join(item.get("bereiche", [])))
    return f"""<article class="card{' lead' if rank == 1 else ''}" data-bereiche="{data_b}">
  <div class="head"><span class="rank">{rank:02d}</span><span class="thema">{e(THEMEN.get(item.get('thema'), 'Markt & Branche'))}</span>
    <span>{e(publisher)} · {e(short_date(item.get('published_at', '')))}{also_txt}</span></div>
  <h3><a href="{safe_url(item['url'])}" target="_blank" rel="noopener">{e(item['titel_de'])}</a></h3>
  {f'<div class="orig">{e(orig)}</div>' if orig else ''}
  <p>{e(item.get('summary_de'))}</p>
  {f'<div class="einordnung">{e(einordnung)}</div>' if einordnung else ''}
  {f'<p><span class="label">Für Sinnvoll:</span> {e(item.get("why_sinnvoll_de"))}</p>' if item.get('why_sinnvoll_de') else ''}
  {f'<div class="next"><span>{e(item.get("action_de"))}</span></div>' if item.get('action_de') else ''}
  <div class="foot">{_tags(item)}</div>
</article>"""


def _experiments(digest: dict, by_id: dict[str, Item]) -> str:
    exps = digest.get("experimente") or []
    if not exps:
        return ""
    cards = []
    for x in exps:
        links = ", ".join(
            f'<a href="{safe_url(by_id[q]["url"])}" target="_blank" rel="noopener">{e(by_id[q].get("publisher") or by_id[q]["source"])}</a>'
            for q in x.get("quellen", []) if q in by_id
        )
        cards.append(f"""<div class="exp" data-bereiche="{e(x.get('bereich', ''))}">
  <div class="kicker">{e(x.get('bereich') or 'Experiment')}</div>
  <h3>{e(x.get('titel'))}</h3>
  <p>{e(x.get('beschreibung'))}</p>
  <dl>
    {f'<dt>Aufwand</dt><dd>{e(x.get("aufwand"))}</dd>' if x.get('aufwand') else ''}
    {f'<dt>Erfolg</dt><dd>{e(x.get("messgroesse"))}</dd>' if x.get('messgroesse') else ''}
    {f'<dt>Quelle</dt><dd>{links}</dd>' if links else ''}
  </dl>
</div>""")
    return f"""<section><div class="wrap">
  <div class="sec-h"><h2>Zum Testen in den nächsten 90 Tagen</h2></div>
  <div class="exp-grid">{''.join(cards)}</div>
</div></section>"""


def _notes(digest: dict) -> str:
    boxes = []
    if digest.get("agentic_booking"):
        boxes.append(f'<div class="note"><h3>Agentic Booking &amp; AI-Suche</h3><p>{e(digest["agentic_booking"])}</p></div>')
    if digest.get("recht"):
        boxes.append(f'<div class="note"><h3>Recht &amp; Regulierung</h3><p>{e(digest["recht"])}</p></div>')
    bereiche = digest.get("bereiche") or {}
    out = ""
    if boxes:
        out += f'<section><div class="wrap"><div class="sec-h"><h2>Im Blick</h2></div><div class="notes">{"".join(boxes)}</div></div></section>'
    if bereiche:
        rows = "".join(f'<div data-bereiche="{e(b)}"><strong>{e(b)}</strong>{e(t)}</div>'
                       for b, t in sorted(bereiche.items(), key=lambda kv: BEREICHE.index(kv[0])))
        out += f'<section><div class="wrap"><div class="sec-h"><h2>Für die Bereiche</h2></div><div class="bereiche">{rows}</div></div></section>'
    return out


def _watchlist(digest: dict, by_id: dict[str, Item]) -> str:
    rows = []
    for w in digest.get("watchlist", []):
        item = by_id.get(w["id"])
        if not item:
            continue
        rows.append(f"""<li data-bereiche="{e('|'.join(item.get('bereiche', [])))}">
  <a href="{safe_url(item['url'])}" target="_blank" rel="noopener">{e(item['titel_de'])}</a>
  <span class="src">{e(item.get('publisher') or item['source'])} · {e(short_date(item.get('published_at', '')))}</span>
  <span class="why">{e(w.get('kommentar') or item.get('summary_de'))}</span>
</li>""")
    if not rows:
        return ""
    return f"""<section><div class="wrap">
  <div class="sec-h"><h2>Beobachten</h2><span class="count">{len(rows)}</span></div>
  <ul class="watch">{''.join(rows)}</ul>
</div></section>"""


def _all_items(items: list[Item]) -> str:
    labels = {"keep": "Top", "watch": "Beobachten", "reject": "Aussortiert"}
    rows = "".join(
        f"""<tr><td class="num">{i['score']:.1f}</td><td class="d-{i['decision']}">{labels[i['decision']]}</td>
<td><a href="{safe_url(i['url'])}" target="_blank" rel="noopener">{e(i['titel_de'])}</a></td>
<td>{e(i.get('publisher') or i['source'])}</td></tr>"""
        for i in items
    )
    return f"""<section><div class="wrap">
  <details><summary>Alle {len(items)} bewerteten Meldungen anzeigen</summary>
  <table class="tbl"><thead><tr><th>Wertung</th><th>Entscheid</th><th>Meldung</th><th>Quelle</th></tr></thead><tbody>{rows}</tbody></table>
  </details>
</div></section>"""


def _method(meta: dict) -> str:
    health = meta.get("health", [])
    ok = [h for h in health if h["ok"]]
    bad = [h for h in health if not h["ok"]]
    f = meta.get("funnel", {})
    def src_row(h: dict) -> str:
        state = f" · {h['items']} Artikel" if h["ok"] else " · nicht erreichbar"
        css, dot = ("ok", "●") if h["ok"] else ("err", "○")
        return f'<li><span class="{css}">{dot}</span> {e(h["name"])}{state}</li>'

    src_rows = "".join(src_row(h) for h in sorted(health, key=lambda h: (not h["ok"], h["name"])))
    return f"""<section><div class="wrap method">
  <details><summary>Methode &amp; Quellenstatus ({len(ok)} von {len(health)} Quellen erreichbar)</summary>
  <div style="padding:0 18px 18px">
    <div class="flow"><b>{f.get('raw', 0)} Rohfunde</b>→<b>{f.get('dedup', 0)} nach Bereinigung</b>→<b>{f.get('selected', 0)} vorgefiltert</b>→<b>{f.get('keep', 0)} Top</b>+<b>{f.get('watch', 0)} Beobachten</b></div>
    <p>Wertung = Relevanz für Sinnvoll (35 %), Umsetzbarkeit in 90 Tagen (20 %), Wirkung in 24 Monaten (20 %), Neuigkeit (15 %), Belastbarkeit (10 %). Modell: {e(meta.get('model', ''))}.{' Hinweis: Einordnung diese Woche ohne Zusammenfassungs-Modell erstellt.' if meta.get('fallback') else ''}</p>
    <ul class="src-list">{src_rows}</ul>
    {f'<p style="margin-top:10px">{len(bad)} Quelle(n) nicht erreichbar – Details in data/digests.</p>' if bad else ''}
  </div></details>
</div></section>"""


FILTER_JS = """<script>
(function(){
  var chips=document.querySelectorAll('.chip');
  function apply(b){
    chips.forEach(function(c){c.setAttribute('aria-pressed', c.dataset.b===b?'true':'false');});
    document.querySelectorAll('[data-bereiche]').forEach(function(el){
      var list=(el.dataset.bereiche||'').split('|');
      el.classList.toggle('hidden', b!=='alle' && list.indexOf(b)===-1);
    });
    document.querySelectorAll('section').forEach(function(s){
      var all=s.querySelectorAll('[data-bereiche]'); if(!all.length) return;
      var vis=s.querySelectorAll('[data-bereiche]:not(.hidden)').length;
      s.classList.toggle('hidden', vis===0);
    });
    try{ if(b==='alle'){history.replaceState(null,'',location.pathname);} else {history.replaceState(null,'','#'+encodeURIComponent(b));} }catch(err){}
  }
  chips.forEach(function(c){c.addEventListener('click',function(){apply(c.dataset.b);});});
  var h=decodeURIComponent(location.hash.slice(1)); if(h){apply(h);}
})();
</script>"""


def render_week(digest: dict, items: list[Item], meta: dict) -> str:
    by_id = {i["id"]: i for i in items}
    week_id = meta["week_id"]
    kw = int(week_id.split("KW")[1])
    top_items = [(by_id[t["id"]], t.get("einordnung", "")) for t in digest.get("top", []) if t["id"] in by_id]

    used = {b for i, _ in top_items for b in i.get("bereiche", [])}
    used |= {x.get("bereich") for x in digest.get("experimente", []) if x.get("bereich")}
    used |= {b for w in digest.get("watchlist", []) if w["id"] in by_id for b in by_id[w["id"]].get("bereiche", [])}
    chips = '<button class="chip" data-b="alle" aria-pressed="true">Alle Bereiche</button>' + "".join(
        f'<button class="chip" data-b="{e(b)}" aria-pressed="false">{e(b)}</button>' for b in BEREICHE if b in used
    )

    fazit = "".join(f"<li>{e(k)}</li>" for k in digest.get("kurzfazit", []))
    cards = "".join(_card(item, n, einordnung) for n, (item, einordnung) in enumerate(top_items, 1))
    body = f"""<div class="hero"><div class="wrap">
  <div class="kicker">Ausgabe KW {kw} · {e(de_date(meta['run_date']))}</div>
  <h1>{e(digest.get('headline'))}</h1>
  <div class="meta">{meta['funnel'].get('keep', 0)} Top-Meldungen · {meta['funnel'].get('watch', 0)} zum Beobachten · aus {meta['funnel'].get('raw', 0)} Rohfunden von {sum(1 for h in meta.get('health', []) if h['ok'])} Quellen</div>
  {f'<ul class="fazit">{fazit}</ul>' if fazit else ''}
</div></div>
<div class="filters"><div class="wrap" role="toolbar" aria-label="Nach Bereich filtern">{chips}</div></div>
<section><div class="wrap">
  <div class="sec-h"><h2>Die wichtigsten Meldungen</h2><span class="count">{len(top_items)}</span></div>
  <div class="cards">{cards or '<p class="empty">Diese Woche keine Meldung über der Schwelle.</p>'}</div>
</div></section>
{_experiments(digest, by_id)}
{_notes(digest)}
{_watchlist(digest, by_id)}
{_all_items(items)}
{_method(meta)}"""
    return page(f"KW {kw}: {digest.get('headline', '')} · {SITE_TITLE}", body, depth=1,
                description=" ".join(digest.get("kurzfazit", []))[:300], script=FILTER_JS)


def render_markdown(digest: dict, items: list[Item], meta: dict) -> str:
    """Kurzfassung zum Kopieren in E-Mail, Teams oder Beekeeper."""
    by_id = {i["id"]: i for i in items}
    kw = int(meta["week_id"].split("KW")[1])
    lines = [f"# {SITE_TITLE} · KW {kw}", "", f"**{digest.get('headline', '')}**", ""]
    lines += [f"- {k}" for k in digest.get("kurzfazit", [])]
    lines += ["", "## Die wichtigsten Meldungen", ""]
    for n, t in enumerate(digest.get("top", []), 1):
        i = by_id.get(t["id"])
        if not i:
            continue
        lines += [f"{n}. **[{i['titel_de']}]({i['url']})** ({i.get('publisher') or i['source']})",
                  f"   {i['summary_de']}"]
        if i.get("action_de"):
            lines.append(f"   → {i['action_de']}")
        lines.append("")
    if digest.get("experimente"):
        lines += ["## Zum Testen", ""]
        lines += [f"- **{x['titel']}** ({x.get('bereich', '')}): {x.get('beschreibung', '')}" for x in digest["experimente"]]
        lines.append("")
    for key, label in (("agentic_booking", "Agentic Booking & AI-Suche"), ("recht", "Recht & Regulierung")):
        if digest.get(key):
            lines += [f"## {label}", "", digest[key], ""]
    if digest.get("watchlist"):
        lines += ["## Beobachten", ""]
        lines += [f"- [{by_id[w['id']]['titel_de']}]({by_id[w['id']]['url']}): {w.get('kommentar', '')}"
                  for w in digest["watchlist"] if w["id"] in by_id]
    return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------------------
# Speichern & Startseite
# ---------------------------------------------------------------------------

def write_week(digest: dict, items: list[Item], meta: dict) -> Path:
    week_id = meta["week_id"]
    DATA.mkdir(exist_ok=True)
    DIGESTS.mkdir(parents=True, exist_ok=True)
    REVIEWS.mkdir(exist_ok=True)
    (DATA / f"{week_id}.json").write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    (DIGESTS / f"{week_id}.json").write_text(
        json.dumps({"digest": digest, "meta": meta}, ensure_ascii=False, indent=2), encoding="utf-8")
    out = REVIEWS / f"{week_id}.html"
    out.write_text(render_week(digest, items, meta), encoding="utf-8")
    (REVIEWS / f"{week_id}.md").write_text(render_markdown(digest, items, meta), encoding="utf-8")
    logger.info("Wochenseite: %s", out)
    return out


def _issues() -> list[dict]:
    issues: dict[str, dict] = {}
    for f in sorted(DATA.glob("20*-KW*.json")):
        try:
            items = json.loads(f.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        keep = [i for i in items if i.get("decision") == "keep"]
        issues[f.stem] = {
            "week_id": f.stem,
            "keep": len(keep),
            "watch": sum(1 for i in items if i.get("decision") == "watch"),
            "headline": "",
            "summary": " · ".join((i.get("titel_de") or i.get("title", "")) for i in
                                   sorted(keep, key=lambda x: -x.get("score", 0))[:3]),
            "v2": False,
        }
    for f in sorted(DIGESTS.glob("*.json")) if DIGESTS.exists() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if f.stem in issues:
            issues[f.stem].update(headline=d["digest"].get("headline", ""), v2=True,
                                  kurzfazit=d["digest"].get("kurzfazit", []), digest=d["digest"])
    return [i for i in sorted(issues.values(), key=lambda x: x["week_id"], reverse=True)
            if (REVIEWS / f"{i['week_id']}.html").exists()]


def rebuild_index() -> Path:
    issues = _issues()
    latest_html = ""
    if issues:
        L = issues[0]
        kw = int(L["week_id"].split("KW")[1])
        items_by_id: dict[str, Item] = {}
        if L.get("v2"):
            items_by_id = {i["id"]: i for i in json.loads((DATA / f"{L['week_id']}.json").read_text(encoding="utf-8")) if "id" in i}
        tops = []
        for t in (L.get("digest") or {}).get("top", [])[:4]:
            i = items_by_id.get(t["id"])
            if i:
                tops.append(f'<li><a href="{safe_url(i["url"])}" target="_blank" rel="noopener">{e(i["titel_de"])}</a></li>')
        fazit = "".join(f"<li>{e(k)}</li>" for k in L.get("kurzfazit", []))
        latest_html = f"""<section><div class="wrap"><div class="latest">
  <div class="kicker">Neueste Ausgabe · KW {kw} · {L['week_id'][:4]}</div>
  <h2>{e(L['headline'] or L['summary'])}</h2>
  {f'<ul class="fazit">{fazit}</ul>' if fazit else ''}
  {f'<ul class="toplinks">{"".join(tops)}</ul>' if tops else ''}
  <a class="btn" href="weekly-reviews/{L['week_id']}.html">Ganze Ausgabe lesen →</a>
</div></div></section>"""

    rows = "".join(
        f"""<a class="issue" href="weekly-reviews/{i['week_id']}.html">
  <div class="kw">{int(i['week_id'].split('KW')[1])}<small>KW {i['week_id'][:4]}</small></div>
  <div><div class="t">{e(i['headline'] or 'Ausgabe KW ' + str(int(i['week_id'].split('KW')[1])))}</div>
  <div class="s">{e((i['summary'] or '')[:170])}</div></div>
  <div class="n">{i['keep']} Top · {i['watch']} Beobachten</div>
</a>"""
        for i in issues
    )
    body = f"""<div class="hero"><div class="wrap">
  <div class="kicker">Wöchentlicher Radar · Sinnvoll Gastro</div>
  <h1>KI und Digitalisierung in Hotellerie und Gastronomie</h1>
  <p class="meta" style="font-size:1.05rem;max-width:62ch">Jeden Montag: die wichtigsten Meldungen der Woche, eingeordnet für unsere Betriebe – mit konkreten nächsten Schritten und Ideen zum Testen.</p>
</div></div>
{latest_html}
<section><div class="wrap">
  <div class="sec-h"><h2>Alle Ausgaben</h2><span class="count">{len(issues)}</span></div>
  {rows or '<p class="empty">Noch keine Ausgabe vorhanden.</p>'}
</div></section>
<section id="methode"><div class="wrap">
  <div class="sec-h"><h2>So funktioniert der Radar</h2></div>
  <div class="notes">
    <div class="note"><h3>1 · Sammeln</h3><p>Rund 30 Quellen: Schweizer Branchenmedien (htr, HotellerieSuisse, GastroSuisse), internationale Fachmedien, Anbieter wie Mews und gezielte Suchen zu KI, Agentic Booking und Recht.</p></div>
    <div class="note"><h3>2 · Filtern</h3><p>Duplikate und bereits gemeldete Themen fliegen raus. Ein Vorfilter verlangt Branchen- und Technikbezug, damit allgemeine Tech-News den Radar nicht füllen.</p></div>
    <div class="note"><h3>3 · Bewerten</h3><p>Eine KI bewertet jede Meldung aus Sicht von Sinnvoll Gastro: Relevanz, Umsetzbarkeit in 90 Tagen, Wirkung, Neuigkeit und Belastbarkeit. Das Profil steht in <code>prompts/profil.md</code>.</p></div>
  </div>
</div></section>"""
    out = ROOT / "index.html"
    out.write_text(page(SITE_TITLE, body, depth=0), encoding="utf-8")
    logger.info("Startseite: %s (%d Ausgaben)", out, len(issues))
    return out
