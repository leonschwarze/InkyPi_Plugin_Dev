"""Grußkarten (seit 1.70): eine Karte mit persönlicher Nachricht und passender Katzenpose an einem
gewählten Tag, oben in der Terminspalte (wie die Wahlkampf- und Livestream-Karte).

Eintrag in den Einstellungen (JSON im Feld ``grussCards``, eine Tabelle auf der Einstellungsseite):
  {"day": 10, "month": 11, "year": 2026, "yearly": false, "pose": "schaffst", "text": "Du rockst das!"}
* ``yearly`` true  → jedes Jahr am selben Tag (das Jahr wird ignoriert); 29.2. wird in Nicht-Schaltjahren
  am 28.2. gezeigt, wie bei den Geburtstagen.
* ``yearly`` false → nur an genau diesem Datum, das Jahr ist Pflicht.
* ``pose`` wählt den Anlass und damit Katze und Überschrift (siehe OCCASIONS).
Die Nachricht wird nie abgeschnitten: die Schrift schrumpft im Template (fitGreet) bis auf etwa 1,7u,
reicht das nicht, wächst die Karte und die Terminliste darunter gibt nach. TEXT_MAX begrenzt die Länge,
damit die Karte auch dann kein halbes Display füllt.
Am selben Tag gewinnt der erste passende Eintrag der Liste (eine Karte, damit die Termine Platz behalten).
"""
import json as _json
from datetime import date as _date

try:
    from . import katze
except ImportError:  # pragma: no cover
    from plugins.tagesdashboard import katze

# Reihenfolge = Auswahlliste auf der Einstellungsseite (Posen siehe katze.py)
OCCASIONS = (
    ("glück", "Viel Glück"),
    ("erfolg", "Viel Erfolg"),
    ("schaffst", "Du schaffst das"),
    ("besserung", "Gute Besserung"),
    ("danke", "Danke"),
    ("partyhut", "Alles Gute"),
    ("koffer", "Gute Reise"),
)
LABELS = dict(OCCASIONS)
DEFAULT_POSE = "schaffst"
TEXT_MAX = 160
MAX_CARDS = 30
_DAYS = [31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def _leap(y):
    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)


def parse_cards(text):
    """JSON aus den Einstellungen -> geprüfte Liste. Ungültiges fällt weg (nie ein Fehler im Dashboard)."""
    try:
        raw = _json.loads(text) if str(text or "").strip() else []
    except (ValueError, TypeError):
        return []
    out = []
    for c in raw if isinstance(raw, list) else []:
        if not isinstance(c, dict):
            continue
        msg = " ".join(str(c.get("text") or "").split())[:TEXT_MAX]
        pose = c.get("pose") if c.get("pose") in LABELS else DEFAULT_POSE
        yearly = c.get("yearly") is True or str(c.get("yearly")).lower() == "true"
        try:
            day, month = int(c.get("day")), int(c.get("month"))
            year = int(c["year"]) if c.get("year") not in (None, "") else None
        except (TypeError, ValueError):
            continue
        if not msg or not 1 <= month <= 12 or not 1 <= day <= _DAYS[month - 1]:
            continue
        if yearly:
            year = None
        elif year is None or not 1900 <= year <= 2200 or (month == 2 and day == 29 and not _leap(year)):
            continue
        out.append({"day": day, "month": month, "year": year, "yearly": yearly, "pose": pose, "text": msg})
        if len(out) >= MAX_CARDS:
            break
    return out


def cards_on(d, cards):
    """Alle Einträge, die am Tag d gelten (in Listenreihenfolge)."""
    hits = []
    for c in cards:
        day = 28 if (c["yearly"] and c["month"] == 2 and c["day"] == 29 and not _leap(d.year)) else c["day"]
        if (c["month"], day) == (d.month, d.day) and (c["yearly"] or c["year"] == d.year):
            hits.append(c)
    return hits


def card(d, cards):
    """Karte für das Template am Tag d oder None: Überschrift (Anlass), Nachricht, Katze (SVG)."""
    hits = cards_on(d, cards)
    if not hits:
        return None
    c = hits[0]
    return {"label": LABELS[c["pose"]], "text": c["text"], "cat": katze.pose(c["pose"]), "more": len(hits) - 1}


def read_cards(opt, flag, today):
    """Karte für heute nach den Einstellungen (Schalter grussEnabled, Liste grussCards) oder None."""
    if not flag("grussEnabled"):
        return None
    return card(today if isinstance(today, _date) else today.date(), parse_cards(opt("grussCards")))
