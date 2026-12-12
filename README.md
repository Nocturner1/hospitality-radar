# Hospitality AI Radar

Wöchentlicher Radar zu KI und Digitalisierung in Hotellerie und Gastronomie, abgestimmt auf **Sinnvoll Gastro**.
Läuft jeden Montag automatisch über GitHub Actions und veröffentlicht auf GitHub Pages:
`index.html` (Startseite) und `weekly-reviews/JJJJ-KWnn.html` (Ausgabe).

## Was jede Ausgabe enthält
- **Headline und Kurzfazit**: was die Geschäftsleitung diese Woche wissen muss
- **Die wichtigsten Meldungen** mit Zusammenfassung, Bedeutung für Sinnvoll, nächstem Schritt, Bereich, Aufwand und Zeithorizont
- **Zum Testen in 90 Tagen**: höchstens drei konkrete Experimente mit Erfolgsmessung
- **Im Blick**: Agentic Booking & AI-Suche, Recht & Regulierung (EU AI Act, nDSG)
- **Für die Bereiche**: ein Satz pro Bereich; oben auf der Seite lässt sich nach Bereich filtern (Link teilbar, z. B. `…/2026-KW51.html#Marketing`)
- **Beobachten**, alle bewerteten Meldungen, Methode und Quellenstatus
- Eine Markdown-Fassung (`weekly-reviews/JJJJ-KWnn.md`) zum Kopieren in E-Mail, Teams oder Beekeeper

## Ablauf
1. **Sammeln** – rund 30 Quellen (`config.py`): Schweizer Branchenmedien, internationale Fachmedien, Anbieter, gezielte Google-News-Suchen. Jede Quelle kann Ersatz-URLs haben.
2. **Bereinigen** – Duplikate (auch quellenübergreifend) und Themen der letzten 4 Ausgaben entfernen.
3. **Vorfiltern** – Stichwort-Punkte; Branchen- *und* Technikbezug nötig, max. Artikel pro Quelle. Allgemeine Tech-News (Android, Cloud-Datenbanken …) fallen raus, bevor gekürzt wird.
4. **Bewerten** – ein Sprachmodell bewertet in Paketen aus Sicht von Sinnvoll (`prompts/profil.md`): Relevanz 35 %, Umsetzbarkeit 20 %, Wirkung 20 %, Neuigkeit 15 %, Belastbarkeit 10 %. Werbung wird aussortiert.
5. **Ausgabe** – ein stärkeres Modell schreibt Kurzfazit, Einordnung und Experimente. Meldungen werden per ID referenziert, Links gehen nie verloren. Fällt das Modell aus, entsteht eine Ersatzfassung.

## Anpassen ohne Programmieren
- **Wofür bewertet wird**: `prompts/profil.md` (Betriebe, Systeme, Projekte, was zählt und was nicht)
- **Quellen und Stichworte**: `config.py`, Abschnitte `SOURCES` und `KW_…`
- **Modelle** (optional): unter *Settings → Secrets and variables → Actions → Variables*
  `RADAR_LLM_PROVIDER` (`openai` oder `anthropic`), `RADAR_SCORE_MODEL`, `RADAR_DIGEST_MODEL`

## Einrichtung
- Secret `OPENAI_API_KEY` (bestehend) **oder** `ANTHROPIC_API_KEY`
- *Settings → Pages*: Branch `main`, Ordner `/ (root)`
- *Actions → Quellen prüfen → Run workflow* zeigt, welche Quellen erreichbar sind

## Lokal
```bash
pip install -r requirements.txt
cp .env.example .env               # Key eintragen
python main.py --check-sources     # Quellen testen
python main.py --dry-run           # Probelauf, Vorschau in debug/
python main.py                     # richtiger Lauf
python -m pytest -q                # Tests (ohne Internet, ohne Key)
```
