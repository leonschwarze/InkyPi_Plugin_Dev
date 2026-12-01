"""Ortsprofil: was sich aus dem Wetter-Ort ableiten lässt (und was nicht).

Grundregel in drei Stufen, überall gleich:
  1. Einstellung des Nutzers (ausdrücklich eingetragen)
  2. aus den Koordinaten bzw. dem Bundesland abgeleitet (nur, wo es belegbar ist)
  3. sonst ``None`` → die Funktion ist aus. Nie stillschweigend die Werte von Bonn.

Das „Bonn-Paket“ (Silhouette im Nachtbild, Weihnachtsbild, Ostereier) gehört nur zu Orten in der Nähe von Bonn
(``BONN_KM``). Es hat keinen Schalter; die Ostereier sind geheim und stehen nur im Entwicklerhandbuch.
"""
import math
from datetime import date, timedelta

BONN = (50.7374, 7.0982)   # Stadtmitte; Wetter-Orte Bonner Stadtteile und Nachbargemeinden liegen darum herum
BONN_KM = 15               # Bonn-Paket (Silhouette, Festtagsbilder) bis hierher: Stadtbezirke und Nachbarorte, nicht Köln (24 km)
EGG_KM = 40                # Ostereier (Karneval, Beethoven, Grundgesetz): wer in Köln/Siegburg wohnt, kennt sie auch

# ISO-3166-2-Teil nach „DE-“ → Kürzel; Nominatim liefert addressdetails.ISO3166-2-lvl4 = „DE-NW“
STATES = {
    "BW": "Baden-Württemberg", "BY": "Bayern", "BE": "Berlin", "BB": "Brandenburg", "HB": "Bremen",
    "HH": "Hamburg", "HE": "Hessen", "MV": "Mecklenburg-Vorpommern", "NI": "Niedersachsen",
    "NW": "Nordrhein-Westfalen", "RP": "Rheinland-Pfalz", "SL": "Saarland", "SN": "Sachsen",
    "ST": "Sachsen-Anhalt", "SH": "Schleswig-Holstein", "TH": "Thüringen",
}
_BY_NAME = {v.lower(): k for k, v in STATES.items()}


def km(lat1, lon1, lat2, lon2):
    """Entfernung in km (Haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def from_bonn(lat, lon):
    return km(lat, lon, *BONN)


def is_bonn(lat, lon):
    """Bonn-Paket: Silhouette im Nachtbild, Weihnachtsbild, Bonner Quellen als Standard."""
    return lat is not None and lon is not None and from_bonn(lat, lon) <= BONN_KM


def has_eggs(lat, lon):
    """Ostereier (geheim, keine Einstellung)."""
    return lat is not None and lon is not None and from_bonn(lat, lon) <= EGG_KM


def state_code(value):
    """„DE-NW“, „NW“, „Nordrhein-Westfalen“ → „NW“; unbekannt/leer → None."""
    v = str(value or "").strip()
    if not v:
        return None
    up = v.upper()
    if up.startswith("DE-"):
        up = up[3:]
    if up in STATES:
        return up
    return _BY_NAME.get(v.lower())


def state_for(lat, lon, saved=""):
    """Bundesland: gespeicherter Wert (aus der Ortssuche), sonst NW für Bonn, sonst None."""
    code = state_code(saved)
    if code:
        return code
    return "NW" if is_bonn(lat, lon) else None


# ----------------------------------------------------------------------
# Feiertage
# ----------------------------------------------------------------------
def _easter(year):
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month, day = divmod(h + el - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _buss_und_bettag(year):
    """Mittwoch vor dem 23. November."""
    d = date(year, 11, 22)
    while d.weekday() != 2:
        d -= timedelta(days=1)
    return d


def holidays(year, state=None):
    """Gesetzliche Feiertage {date: Name}. Ohne Bundesland nur die bundesweiten (nie die von NRW raten)."""
    e = _easter(year)
    out = {
        date(year, 1, 1): "Neujahr",
        e - timedelta(days=2): "Karfreitag",
        e + timedelta(days=1): "Ostermontag",
        date(year, 5, 1): "Tag der Arbeit",
        e + timedelta(days=39): "Himmelfahrt",
        e + timedelta(days=50): "Pfingstmontag",
        date(year, 10, 3): "Tag der Einheit",
        date(year, 12, 25): "1. Weihnachtstag",
        date(year, 12, 26): "2. Weihnachtstag",
    }
    s = state_code(state)
    if not s:
        return out
    if s in ("BW", "BY", "ST"):
        out[date(year, 1, 6)] = "Heilige Drei Könige"
    if s in ("BE", "MV"):
        out[date(year, 3, 8)] = "Frauentag"
    if s == "BB":
        out[e] = "Ostersonntag"
        out[e + timedelta(days=49)] = "Pfingstsonntag"
    if s in ("BW", "BY", "HE", "NW", "RP", "SL"):
        out[e + timedelta(days=60)] = "Fronleichnam"
    if s == "SL":
        out[date(year, 8, 15)] = "Mariä Himmelfahrt"
    if s == "TH":
        out[date(year, 9, 20)] = "Weltkindertag"
    if s in ("BB", "MV", "SN", "ST", "TH", "HB", "HH", "NI", "SH"):
        out[date(year, 10, 31)] = "Reformationstag"
    if s in ("BW", "BY", "NW", "RP", "SL"):
        out[date(year, 11, 1)] = "Allerheiligen"
    if s == "SN":
        out[_buss_und_bettag(year)] = "Buß- und Bettag"
    return out


# ----------------------------------------------------------------------
# Polarlicht: ab welchem Kp-Wert lohnt der Blick nach oben?
# ----------------------------------------------------------------------
def kp_min(lat):
    """Faustregel nach geografischer Breite (Bonn 50,7° → 7). Ohne Breite: 7 (Mitteldeutschland)."""
    if lat is None:
        return 7
    if lat >= 54.0:
        return 5
    if lat >= 52.5:
        return 6
    if lat >= 50.0:
        return 7
    return 8


# ----------------------------------------------------------------------
# Schnee-Umland: Orte, an denen früher Schnee liegt (Open-Meteo-Gitter, Lage ungefähr)
# ----------------------------------------------------------------------
BONN_UMLAND = [
    ("Winterberg", 51.1794, 8.4889),   # Kahler Asten, 842 m
    ("Hohe Acht", 50.3858, 7.0111),    # 747 m
    ("Ölberg", 50.6822, 7.2483),       # Großer Ölberg, 460 m
]
# (Name, Breite, Länge, Höhe m)
HEIGHTS = [
    ("Brocken", 51.8005, 10.6156, 1141),
    ("Fichtelberg", 50.4283, 12.9547, 1215),
    ("Feldberg", 47.8742, 8.0042, 1493),
    ("Belchen", 47.8231, 7.8332, 1414),
    ("Hornisgrinde", 48.6050, 8.2036, 1164),
    ("Großer Arber", 49.1127, 13.1362, 1456),
    ("Ochsenkopf", 50.0314, 11.8000, 1024),
    ("Wendelstein", 47.7036, 12.0119, 1838),
    ("Wasserkuppe", 50.4979, 9.9427, 950),
    ("Inselsberg", 50.8478, 10.4672, 916),
    ("Großer Feldberg", 50.2316, 8.4590, 879),
    ("Winterberg", 51.1794, 8.4889, 842),
    ("Taufstein", 50.4944, 9.2292, 773),
    ("Hoher Meißner", 51.2217, 9.8667, 754),
    ("Hohe Acht", 50.3858, 7.0111, 747),
    ("Fuchskaute", 50.6431, 8.0828, 657),
    ("Katzenbuckel", 49.4811, 9.0289, 626),
]
UMLAND_KM = 150  # weiter weg sagt der Schnee dort nichts mehr über den Wetter-Ort


def snow_places(lat, lon):
    """Bis zu drei Umland-Orte, hoch → tief (leer, wenn im Umkreis nichts Höheres liegt).

    Bonn (Bonn-Paket) behält seine drei festen Orte – so bleibt dort alles wie bisher."""
    if lat is None or lon is None:
        return []
    if is_bonn(lat, lon):
        return list(BONN_UMLAND)
    near = [h for h in HEIGHTS if km(lat, lon, h[1], h[2]) <= UMLAND_KM]
    near.sort(key=lambda h: -h[3])
    # nicht drei Nachbargipfel desselben Massivs: mindestens 25 km Abstand
    chosen = []
    for h in near:
        if all(km(h[1], h[2], c[1], c[2]) >= 25 for c in chosen):
            chosen.append(h)
        if len(chosen) == 3:
            break
    return [(h[0], h[1], h[2]) for h in chosen]
