"""Tempo der Seite „Abfahrt“ (seit 1.71): Haltestellen werden gleichzeitig abgefragt.

  python dev/test_weiter_tempo.py

Simuliert Netzlatenz (je Abruf LATENZ Sekunden) und prüft: (1) die Karten sind identisch mit dem Nacheinander-Ablauf,
(2) die Reihenfolge bleibt, (3) die Wartezeit ist deutlich kürzer, (4) ein Fehler betrifft nur seine Karte."""
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tagesdashboard"))
sys.path.insert(0, str(ROOT / "dev"))

import anfahrt  # noqa: E402
import mock_transitous  # noqa: E402
import weiter  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 10, 15, 7, tzinfo=TZ)
HOME = (50.7374, 7.0982)
LATENZ = 0.4
FAILED = []


def check(condition, name):
    print(("OK     " if condition else "FEHLER ") + name)
    if not condition:
        FAILED.append(name)


mock_transitous.install(NOW, anfahrt)
fake = anfahrt._get


def langsam(session, path, params):
    time.sleep(LATENZ)
    if "Juridicum" in str(params.get("text", "")) and "Fehler" in STATE:
        import requests
        raise requests.ConnectionError("simuliert")
    return fake(session, path, params)


STATE = set()
anfahrt._get = langsam
stops = weiter.parse_stops("Bonn Hbf, Juridicum Bonn, Poppelsdorfer Platz")
cfg = {"places": [], "home": HOME}

anfahrt._GEO.clear()
t = time.monotonic()
alt = [weiter._stop_card(anfahrt._session(None), n, q, HOME, dict(cfg), NOW, TZ) for n, q in stops]  # wie vor 1.71
t_alt = time.monotonic() - t

anfahrt._GEO.clear()
t = time.monotonic()
neu = weiter.stop_cards(stops, HOME, NOW, TZ)
t_neu = time.monotonic() - t
print(f"nacheinander {t_alt:.2f} s, gleichzeitig {t_neu:.2f} s")

check(neu == alt, "Karten identisch mit dem Nacheinander-Ablauf")
check([c["name"] for c in neu] == [n for n, _ in stops], "Reihenfolge der Haltestellen bleibt")
check(t_neu < t_alt * 0.6, "gleichzeitig deutlich schneller (< 60 % der Zeit)")

STATE.add("Fehler")
anfahrt._GEO.clear()
fehl = weiter.stop_cards(stops, HOME, NOW, TZ)
check(bool(fehl[1]["error"]) and not fehl[0]["error"] and not fehl[2]["error"],
      "Fehler betrifft nur die eigene Karte")
check(weiter.stop_cards([], HOME, NOW, TZ) == [] and weiter.stop_cards(stops, None, NOW, TZ) == [], "ohne Haltestellen/Heimat: leer")



# ---------------------------------------------------------------- weiter_image: Haltestellen und Termine gleichzeitig, Log mit Teilzeiten
import logging  # noqa: E402
import os  # noqa: E402

from PIL import Image  # noqa: E402

INKYPI = Path(os.environ.get("INKYPI_DIR", ROOT.parent / "InkyPi")) / "src"
sys.path.insert(0, str(INKYPI))
os.chdir(INKYPI)
link = INKYPI / "plugins" / "tagesdashboard"
if not link.exists():
    link.symlink_to(ROOT / "tagesdashboard")
from plugins.tagesdashboard import tagesdashboard as td  # noqa: E402



class Cfg:
    def get_resolution(self):
        return (800, 480)

    def get_config(self, key, default=None):
        return {"timezone": "Europe/Berlin", "orientation": "horizontal"}.get(key, default)

    def load_env_key(self, key):
        return None


class Fang(logging.Handler):
    def __init__(self):
        super().__init__()
        self.zeilen = []

    def emit(self, record):
        self.zeilen.append(record.getMessage())


fang = Fang()
logging.getLogger("plugins.tagesdashboard.tagesdashboard").addHandler(fang)
logging.getLogger("plugins.tagesdashboard.tagesdashboard").setLevel(logging.INFO)

p = td.Tagesdashboard({"id": "tagesdashboard"})
p.render_image = lambda dims, html, css, params: Image.new("RGB", dims, "white")


def kalender(*a, **k):
    time.sleep(0.4)
    return [], []


def wetter(*a, **k):
    time.sleep(0.4)
    return {"records": []}


def plan(*a, **k):
    time.sleep(0.3)
    return {"legs": []}


p.load_calendar, p.load_weather = kalender, wetter
td.anfahrt.plan = plan
td.anfahrt.read_config = lambda opt, flag, lat, lon: {"home": (lat, lon)}   # Anfahrt „eingerichtet“
settings = {"latitude": "50.7374", "longitude": "7.0982", "einkSnap": "false", "weiterStops": "Bonn Hbf, Juridicum Bonn, Poppelsdorfer Platz"}
# Das Plugin lädt sein eigenes anfahrt-Modul (plugins.tagesdashboard.anfahrt): die Attrappe muss dort sitzen
mock_transitous.install(NOW, td.anfahrt)
echt = td.anfahrt._get


def langsam_plugin(session, path, params):
    time.sleep(LATENZ)
    return echt(session, path, params)


td.anfahrt._get = langsam_plugin
td.kartenausschnitt.build = lambda *a, **k: None   # nie echte OSM-Kacheln laden
td.anfahrt._GEO.clear()
t = time.monotonic()
bild = p.weiter_image(settings, Cfg(), NOW, (800, 480), TZ, lambda k: settings.get(k) == "true")
dauer = time.monotonic() - t
print(f"weiter_image mit Haltestellen + Termine: {dauer:.2f} s")
check(bild is not None and bild.size == (800, 480), "Bild wird gezeichnet")
# Je Haltestelle: Suche + Verbindungen = 2 × 0,4 s (alle drei gleichzeitig ≈ 0,8 s); Termine: Kalender/Wetter 0,4 s + Anfahrt 0,3 s = 0,7 s.
# Nacheinander wären es ≈ 6 × 0,4 + 0,7 = 3,1 s, gleichzeitig ≈ max(0,8; 0,7) + Zeichnen.
check(dauer < 1.6, "Haltestellen und Termine laufen gleichzeitig (< 1,6 s, nacheinander wären es > 2,3 s)")
zeile = next((z for z in fang.zeilen if z.startswith("Weiter: Zeiten")), "")
print(zeile)
check(all(k in zeile for k in ("Haltestellen", "Termine", "Kalender", "Wetter", "Anfahrt")), "Log nennt die Teilzeiten")


# ---------------------------------------------------------------- Kalender-Zwischenspeicher (seit 1.76)
aufrufe = []
echt_kalender = p.load_calendar


def zaehlend(*a, **k):
    aufrufe.append(1)
    return [{"titel": "Termin"}], ["Kalender A"]


p.load_calendar = zaehlend
td._WEITER_KALENDER.clear()
heute = NOW.date()
args = (settings, Cfg(), TZ, heute, lambda k: False)
e1, c1 = p.load_calendar_zwischen(*args)
e2, c2 = p.load_calendar_zwischen(*args)
check(len(aufrufe) == 1 and e1 == e2 and c1 == c2, "zweiter Aufruf kommt aus dem Zwischenspeicher (ein Abruf bei der Nextcloud)")
check(e2 is not td._WEITER_KALENDER["e"]["events"], "Kopie der Liste (der Speicher wird nicht verändert)")
td._WEITER_KALENDER["e"]["t"] -= td.KALENDER_CACHE_SEKUNDEN + 1
p.load_calendar_zwischen(*args)
check(len(aufrufe) == 2, "nach fünf Minuten wird neu geholt")
p.load_calendar_zwischen(dict(settings, calendars="Privat"), Cfg(), TZ, heute, lambda k: False)
check(len(aufrufe) == 3, "andere Kalenderauswahl holt sofort neu")
p.load_calendar_zwischen(settings, Cfg(), TZ, heute.replace(day=11), lambda k: False)
check(len(aufrufe) == 4, "neuer Tag holt sofort neu")


def kaputt(*a, **k):
    raise RuntimeError("Anmeldung fehlgeschlagen")


td._WEITER_KALENDER.clear()
p.load_calendar = kaputt
try:
    p.load_calendar_zwischen(*args)
    check(False, "Fehler wird weitergereicht")
except RuntimeError:
    check("e" not in td._WEITER_KALENDER, "Fehler wird nicht gemerkt, der Fehler selbst bleibt sichtbar")

# im ganzen Ablauf: zweiter Druck auf Taste C ist schneller
p.load_calendar = kalender
td._WEITER_KALENDER.clear()
t = time.monotonic()
p.weiter_image(settings, Cfg(), NOW, (800, 480), TZ, lambda k: settings.get(k) == "true")
erst = time.monotonic() - t
t = time.monotonic()
p.weiter_image(settings, Cfg(), NOW, (800, 480), TZ, lambda k: settings.get(k) == "true")
zweit = time.monotonic() - t
print(f"erster Druck {erst:.2f} s, zweiter Druck {zweit:.2f} s")
check(any("aus dem Zwischenspeicher" in z for z in fang.zeilen), "Log nennt den Zwischenspeicher")

print("\nAlles in Ordnung." if not FAILED else f"\n{len(FAILED)} Fehler.")
sys.exit(1 if FAILED else 0)
