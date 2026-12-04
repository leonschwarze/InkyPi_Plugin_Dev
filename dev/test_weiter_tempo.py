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

print("\nAlles in Ordnung." if not FAILED else f"\n{len(FAILED)} Fehler.")
sys.exit(1 if FAILED else 0)
