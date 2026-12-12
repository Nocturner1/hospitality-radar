"""
Konfiguration des Hospitality AI Radar.

Hier wird festgelegt:
  - welche Quellen gelesen werden (inkl. Ersatz-URLs, falls eine Adresse wechselt)
  - welche Suchbegriffe der Vorfilter kennt
  - Schwellwerte, Limits und Modelle

Das Unternehmensprofil, auf das die Bewertung abgestimmt ist, steht in
prompts/profil.md und kann ohne Programmierkenntnisse angepasst werden.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from urllib.parse import quote_plus


# ---------------------------------------------------------------------------
# Quellen
# ---------------------------------------------------------------------------
# kind bestimmt, wie streng der Vorfilter ist:
#   hospitality  = Fachmedien Hotellerie/Gastro/Tourismus  -> braucht Tech-/Digitalbezug
#   swiss        = Schweizer Branchenmedien                -> lockerer Filter, Bonus
#   travel_tech  = Anbieter-Blogs (PMS, Distribution …)    -> braucht Tech-/Digitalbezug
#   ai_platform  = OpenAI, Google AI, MCP …                -> braucht Bezug zu Buchen, Suche, Agenten, Reisen
#   query        = Google-News-Suchabfragen (bereits thematisch eingegrenzt)

@dataclass
class Source:
    name: str
    urls: list[str]
    kind: str
    weight: float = 1.0       # Gewichtung im Vorfilter
    cap: int = 8              # max. Artikel pro Woche aus dieser Quelle, die bewertet werden
    lang: str = "en"


def gnews(query: str, lang: str = "de") -> str:
    """Google-News-RSS für eine Suchabfrage (letzte 7 Tage)."""
    q = quote_plus(f"{query} when:7d")
    if lang == "de":
        return f"https://news.google.com/rss/search?q={q}&hl=de&gl=CH&ceid=CH:de"
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


SOURCES: list[Source] = [
    # --- Schweiz & DACH ------------------------------------------------------
    Source("htr hotelrevue", [gnews("site:htr.ch")], "swiss", 1.4, 8, "de"),
    Source("HotellerieSuisse / GastroSuisse", [gnews("HotellerieSuisse OR GastroSuisse")], "swiss", 1.3, 6, "de"),
    Source("Hotellerie Gastronomie Zeitung", [gnews("site:hotellerie-gastronomie.ch OR site:gastrojournal.ch")], "swiss", 1.2, 6, "de"),
    Source("Travelnews.ch", [gnews("site:travelnews.ch")], "swiss", 1.0, 5, "de"),
    Source("Tourismus Zentralschweiz", [gnews("Luzern OR Zentralschweiz Hotel OR Tourismus OR Gastronomie")], "swiss", 1.1, 5, "de"),
    Source("AHGZ / Tophotel (DE)", [gnews("site:ahgz.de OR site:tophotel.news OR site:hotelier.de")], "hospitality", 1.0, 6, "de"),

    # --- Thematische Suchabfragen (auf Sinnvoll zugeschnitten) ----------------
    Source("Suche: KI in Hotellerie & Gastronomie", [gnews('"künstliche Intelligenz" OR KI Hotel OR Hotellerie OR Gastronomie OR Restaurant')], "query", 1.3, 8, "de"),
    Source("Suche: AI in hotels", [gnews('"AI" hotel OR hotels OR hospitality', "en")], "query", 1.1, 8),
    Source("Suche: Agentic Booking & AI-Suche", [gnews('"AI agent" OR agentic OR "AI Mode" OR ChatGPT hotel booking OR travel booking', "en")], "query", 1.3, 8),
    Source("Suche: MCP & Buchungsschnittstellen", [gnews('"Model Context Protocol" OR MCP travel OR hotel OR booking', "en")], "query", 1.2, 5),
    Source("Suche: EU AI Act & Datenschutz", [gnews('"AI Act" OR nDSG OR Datenschutz Hotel OR Gastronomie OR Tourismus OR KMU')], "query", 1.2, 5, "de"),
    Source("Suche: Restaurant-Tech", [gnews('restaurant technology AI OR automation OR ordering OR reservation', "en")], "query", 1.0, 5),
    Source("Suche: Tools im Einsatz bei Sinnvoll", [gnews('Mews OR "Simple Booking" OR Octorate OR SiteMinder OR Lighthouse OR TrustYou hotel', "en")], "query", 1.2, 6),

    # --- Internationale Fachmedien Hotellerie & Travel -----------------------
    Source("Skift", ["https://skift.com/feed/"], "hospitality", 1.1, 8),
    Source("Hotel Management", ["https://www.hotelmanagement.net/rss.xml"], "hospitality", 1.0, 6),
    Source("Hotel Dive", ["https://www.hoteldive.com/feeds/news/", "https://www.hoteldive.com/feeds/news.rss"], "hospitality", 1.0, 6),
    Source("PhocusWire", ["https://www.phocuswire.com/rss", "https://www.phocuswire.com/RSS/All-News", gnews("site:phocuswire.com", "en")], "hospitality", 1.2, 8),
    Source("Hospitality Net", ["https://www.hospitalitynet.org/news/global.xml", "https://www.hospitalitynet.org/rss/all.xml", gnews("site:hospitalitynet.org", "en")], "hospitality", 1.0, 6),
    Source("Hotel Tech Report", ["https://hoteltechreport.com/news/rss", gnews("site:hoteltechreport.com", "en")], "travel_tech", 1.0, 4),
    Source("Web in Travel", ["https://www.webintravel.com/feed/"], "travel_tech", 0.9, 4),

    # --- Anbieter (Systeme, die Sinnvoll nutzt oder prüft) ---------------------
    Source("Mews", ["https://www.mews.com/en/blog/rss", gnews("Mews PMS OR \"Mews Systems\"", "en")], "travel_tech", 1.1, 3),
    Source("SiteMinder", ["https://www.siteminder.com/r/feed/"], "travel_tech", 0.8, 3),
    Source("Lighthouse", ["https://www.mylighthouse.com/resources/blog/rss.xml", gnews("Lighthouse hotel data OR \"Lighthouse Intelligence\"", "en")], "travel_tech", 0.8, 3),

    # --- AI-Plattformen (nur mit Bezug zu Suche, Buchen, Agenten, Reisen) -------
    Source("OpenAI News", ["https://openai.com/news/rss.xml", "https://openai.com/blog/rss.xml"], "ai_platform", 1.0, 4),
    Source("Google Search & Maps", ["https://blog.google/products/search/rss/", "https://blog.google/products/maps/rss/"], "ai_platform", 1.0, 4),
    Source("Google AI", ["https://blog.google/technology/ai/rss/"], "ai_platform", 0.9, 3),
    Source("Anthropic", [gnews("Anthropic Claude", "en")], "ai_platform", 0.9, 3),
    Source("MCP Releases", ["https://github.com/modelcontextprotocol/modelcontextprotocol/releases.atom",
                            "https://github.com/modelcontextprotocol/specification/releases.atom"], "ai_platform", 0.8, 2),
]


# ---------------------------------------------------------------------------
# Vorfilter: Begriffe (Kleinschreibung, Teilwort-Treffer)
# ---------------------------------------------------------------------------
KW_HOSPITALITY = [
    "hotel", "hotell", "hospitality", "gastro", "restaurant", "gastgewerbe", "beherberg",
    "tourism", "touris", "travel", "reise", "ferien", "destination", "guest", "gäste", "gast ",
    "booking", "buchung", "reservation", "reservier", "pms", "revenue", "distribution", "ota",
    "booking.com", "expedia", "airbnb", "trivago", "mice", "seminar", "bankett", "event location",
    "eventlocation", "wedding", "hochzeit", "f&b", "food & beverage", "küche", "kitchen",
    "wein", "wine", "resort", "lodging", "accommodation", "unterkunft", "übernachtung",
    "front office", "rezeption", "housekeeping", "concierge", "loyalty", "direct booking",
    "direktbuchung", "channel manager", "rate parity", "room rate", "zimmerpreis", "occupancy", "auslastung", "adr", "revpar",
]
KW_TECH = [
    " ai ", " ai-", "ai ", "a.i.", " ki ", " ki-", "ki ", "künstliche intelligenz", "artificial intelligence",
    "llm", "genai", "generative", "agent", "agentic", "chatgpt", "openai", "claude", "anthropic",
    "gemini", "copilot", "mcp", "model context protocol", "automation", "automatisier", "chatbot",
    "voice", "sprachassistent", "machine learning", "algorith", "digital", "software", "app ",
    "api", "integration", "plattform", "platform", "cloud", "data", "daten", "analytics",
    "personalis", "personaliz", "robot", "self-service", "self check", "kiosk", "tech",
    "search", "suche", "ai mode", "ai overviews", "perplexity",
]
KW_AGENTIC = [  # Kontexte, in denen AI-Plattform-News für Hotels zählen
    "booking", "buchung", "reservation", "reservier", "travel", "reise", "trip", "hotel", "restaurant",
    "maps", "local business", "lokale", "search", "suche", "ai mode", "ai overviews", "shopping",
    "checkout", "payment", "commerce", "merchant", "business profile", "unternehmensprofil",
]
KW_SWISS = [
    "schweiz", "swiss", "suisse", "svizzera", "luzern", "lucerne", "zentralschweiz", "zürich",
    "zurich", "bern", "weggis", "vierwaldstättersee", "entlebuch", "emmen", "obwalden", "nidwalden",
    "schwyz", "zug", "ndsg", "edöb", "hotelleriesuisse", "gastrosuisse", "schweiz tourismus",
    "myswitzerland", "seco",
]
KW_VENDORS = [
    "mews", "simple booking", "simplebooking", "octorate", "siteminder", "lighthouse", "trustyou",
    "e-guma", "eguma", "beekeeper", "lumapps", "giggle", "dig.id", "elberly", "gastfreund",
    "pixier", "lightspeed", "sunday", "zenchef", "thefork", "opentable", "google hotel",
    "google maps", "tripadvisor",
]
KW_REGULATION = [
    "ai act", "ki-verordnung", "ndsg", "datenschutz", "dsgvo", "gdpr", "privacy",
    "regulation", "regulierung", "verordnung", "gesetz", "compliance", "urteil", "edöb",
]
# Themen ohne Nutzen für den Radar (starker Abzug)
KW_NEGATIVE = [
    "pixel", "android", "chromebook", "fitbit", "nest ", "youtube", "gmail", "wear os",
    "gaming", "game ", "fortnite", "playstation", "xbox", "nfl", "nba", "fussball", "football",
    "soccer", "crypto", "bitcoin", "stock price", "aktienkurs", "earnings call", "quarterly results",
    "cruise ship", "kreuzfahrt", "airline strike", "streik", "unfall", "crash", "murder", "mord",
    "obituary", "celebrity", "promi", "horoscope", "wallpaper", "webinar recording", "podcast episode",
    "sponsored", "advertorial", "anzeige", "press kit", "giveaway",
]

# ---------------------------------------------------------------------------
# Pipeline-Limits
# ---------------------------------------------------------------------------
LOOKBACK_DAYS = 8            # 8 statt 7, damit nichts zwischen zwei Läufen verloren geht
HISTORY_WEEKS = 4            # Meldungen der letzten N Ausgaben nicht wiederholen
PREFILTER_MIN = 1.5          # Mindestpunkte im Vorfilter
MAX_SCORE_ITEMS = 60         # so viele Artikel werden pro Woche vom LLM bewertet
SCORE_BATCH_SIZE = 8         # Artikel pro LLM-Aufruf
MAX_TOP_STORIES = 7
MAX_WATCHLIST = 6
MAX_EXPERIMENTS = 3

# ---------------------------------------------------------------------------
# Bewertung
# ---------------------------------------------------------------------------
SCORE_WEIGHTS = {
    "relevanz": 0.35,          # Bedeutung für Sinnvoll Gastro
    "umsetzbarkeit": 0.20,     # in 90 Tagen test- oder nutzbar
    "wirkung": 0.20,           # strategische Wirkung in 24 Monaten
    "neuigkeit": 0.15,
    "belastbarkeit": 0.10,     # Faktenlage: Studie/Ankündigung > Meinung > Werbung
}
THRESHOLD_KEEP = 3.4
THRESHOLD_WATCH = 2.6

BEREICHE = [
    "Marketing", "Sales & MICE", "Revenue & Distribution", "Gästekommunikation",
    "Betrieb & F&B", "HR & Schulung", "IT & Daten", "Recht & Compliance", "Strategie",
]
THEMEN = {
    "agentic_booking": "Agentic Booking & AI-Suche",
    "distribution": "Distribution & Revenue",
    "guest_experience": "Gästekommunikation & Service",
    "marketing": "Marketing & Sichtbarkeit",
    "operations": "Betrieb & Automatisierung",
    "fnb": "Gastronomie & F&B",
    "people": "Mitarbeitende & Schulung",
    "regulation": "Recht & Regulierung",
    "ai_platforms": "AI-Plattformen & Tools",
    "market": "Markt & Branche",
}

# ---------------------------------------------------------------------------
# Modelle
# ---------------------------------------------------------------------------
# Anbieter: "openai" (Standard, nutzt OPENAI_API_KEY) oder "anthropic" (ANTHROPIC_API_KEY).
# Ist RADAR_LLM_PROVIDER nicht gesetzt, wird Anthropic genommen, falls nur dieser Key existiert.
def llm_provider() -> str:
    explicit = os.environ.get("RADAR_LLM_PROVIDER", "").strip().lower()
    if explicit in {"openai", "anthropic", "mock"}:
        return explicit
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return "openai"


MODELS = {
    "openai": {
        "score": os.environ.get("RADAR_SCORE_MODEL", "gpt-5-mini"),
        "digest": os.environ.get("RADAR_DIGEST_MODEL", "gpt-5"),
        "fallback": "gpt-4o-mini",
    },
    "anthropic": {
        "score": os.environ.get("RADAR_SCORE_MODEL", "claude-haiku-5-5"),
        "digest": os.environ.get("RADAR_DIGEST_MODEL", "claude-sonnet-5-5"),
        "fallback": "claude-haiku-5-5",
    },
}

SITE_TITLE = "Hospitality AI Radar"
SITE_SUBTITLE = "KI, Buchungstechnologie und Digitalisierung – kuratiert für Sinnvoll Gastro"
