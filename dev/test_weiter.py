"""Seite „Abfahrt“ (intern „weiter“, Taste C kurz, seit 1.64): tagesdashboard/weiter.py.

  python dev/test_weiter.py

Prüft: Haltestellen lesen, Verbindungen ZU den Haltestellen (Mock-Transitous), Einstiegshaltestelle nur bei Wechsel,
Fehler betrifft nur die eigene Karte, Aufbruchzeiten der Termine, Rangfolge der Seiten in hilfsbild.
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tagesdashboard"))
sys.path.insert(0, str(ROOT / "dev"))

import anfahrt  # noqa: E402
import hilfsbild  # noqa: E402
import mock_transitous  # noqa: E402
import weiter  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 10, 15, 7, tzinfo=TZ)
HOME = (50.7374, 7.0982)
FAILED = []


def check(condition, name):
    print(("OK     " if condition else "FEHLER ") + name)
    if not condition:
        FAILED.append(name)


check(weiter.parse_stops("") == [], "leer: keine Ziele")
check(weiter.parse_stops("Bonn Hbf, Juridicum Bonn, Poppelsdorfer Platz") == [("Bonn Hbf", "Bonn Hbf"), ("Juridicum Bonn", "Juridicum Bonn"), ("Poppelsdorfer Platz", "Poppelsdorfer Platz")], "drei Ziele durch Komma")
check(len(weiter.parse_stops("A, B, C, D, E")) == weiter.MAX_STOPS, "höchstens drei Ziele")
check(weiter.parse_stops("Uni = Regina-Pacis-Weg 3")[0] == ("Uni", "Regina-Pacis-Weg 3"), "„Name = Suchtext“")
check(weiter.parse_stops("Bonn Hbf\nJuridicum Bonn")[1][0] == "Juridicum Bonn", "Zeilenumbruch trennt auch")

orig = anfahrt._get
mock_transitous.install(NOW, anfahrt)
cards = weiter.stop_cards(weiter.parse_stops(weiter.DEFAULT_STOPS), HOME, NOW, TZ)
check([c["name"] for c in cards] == ["Bonn Hbf", "Juridicum Bonn", "Poppelsdorfer Platz"], "eine Karte je Ziel, in der Reihenfolge der Einstellung")
check(weiter.PER_STOP == 2 and all(len(c["deps"]) == weiter.PER_STOP and not c["error"] for c in cards), "je zwei Verbindungen (seit 1.66, wegen des Kartenausschnitts)")
d = cards[0]["deps"][0]
check(d["dep"] == "15:16" and d["los"] == "15:11" and d["arr"] == "15:30" and d["chip"] == "62" and d["kind"] == "bus",
      "Abfahrt an der Haltestelle (15:16), Aufbruch von zu Hause (15:11), Ankunft, Linie")
check(d["walk_min"] == 5 and d["veh"] == "bus" and cards[0]["deps"][1]["veh"] == "tram", "Fußweg in Minuten, Fahrzeug Bus/Tram für das Symbol")
d2 = cards[0]["deps"][1]
check(d2["delay"] == 3 and d2["dep"] == "15:32" and d2["los"] == "15:27", "Verspätung zeigt sich als +3; Abfahrt und Aufbruch folgen der echten Zeit")
check(cards[0]["deps"][0]["delay"] == 0, "pünktlich: keine Verspätungsanzeige")
ms = weiter.map_stops(cards)
check([m["name"] for m in ms] == ["Hbf", "Rosental"] and all(m["walk_min"] == 5 and m["lat"] for m in ms), "Kartenpunkte: jede Einstiegshaltestelle einmal, mit Fußweg")
check([m["letter"] for m in ms] == ["A", "B"] and cards[0]["deps"][0]["letter"] == "A" and cards[1]["deps"][0]["letter"] == "B", "Haltestellen bekommen Buchstaben, die Verbindungen tragen denselben")
gl = [{"deps": [{"stop": "Stadthaus", "pos": (50.73, 7.10), "walk_min": 10}, {"stop": "Stadthaus", "pos": (50.7312, 7.1051), "walk_min": 10}, {"stop": "Stadthaus", "pos": (50.73, 7.10), "walk_min": 10}]}]
mg = weiter.map_stops(gl)
check([m["letter"] for m in mg] == ["A", "B"] and [d["letter"] for d in gl[0]["deps"]] == ["A", "B", "A"], "gleicher Name, andere Lage: zwei Haltestellen A und B; gleiche Lage: derselbe Buchstabe")
many = [{"deps": [{"stop": f"S{i}", "pos": (50.7 + i / 100, 7.1), "walk_min": 3} for i in range(6)]}]
mm = weiter.map_stops(many)
check(len(mm) == 4 and [d["letter"] for d in many[0]["deps"]][4:] == [None, None], "mehr als vier Haltestellen: der Rest bleibt ohne Buchstaben")
check(weiter.map_stops([{"deps": [{"stop": "X", "pos": None, "walk_min": 3}]}]) == [], "Haltestelle ohne Koordinaten: kein Kartenpunkt")
check(cards[0]["deps"][1]["kind"] == "bahn", "Straßenbahn heißt Bahn (rot)")
check(cards[2]["deps"][1]["chg"] == 1, "Umstiege werden gezählt")
check(cards[1]["deps"][0]["stop"] == "Rosental" and cards[1]["deps"][0]["show_stop"] and not cards[1]["deps"][1]["show_stop"], "Einstiegshaltestelle: kurzer Name, nur beim ersten oder bei Wechsel")
check(all(c["deps"][0]["dep"] < c["deps"][0]["arr"] for c in cards), "Ankunft nach Abfahrt")

mock_transitous.install(NOW, anfahrt, fail=True)
cards = weiter.stop_cards(weiter.parse_stops("Bonn Hbf, Juridicum Bonn"), HOME, NOW, TZ)
check(len(cards) == 2 and all(c["error"] and not c["deps"] for c in cards), "Netzfehler: Karten mit „nicht abrufbar“, kein Absturz")
check(weiter.stop_cards([], HOME, NOW, TZ) == [] and weiter.stop_cards([("X", "X")], None, NOW, TZ) == [], "ohne Ziele oder Zuhause: keine Karten")
mock_transitous.install(NOW, anfahrt)
cards = weiter.stop_cards([("Nirgendwo", "Nirgendwo")], HOME, NOW, TZ)
check(cards[0]["error"] == "nicht gefunden", "unbekanntes Ziel: „nicht gefunden“")

def leg(title, loc, start, depart, how, word="Los"):
    return {"ev": {"title": title, "location": loc, "start": start}, "depart": depart, "arrive": start - timedelta(minutes=5),
            "how": how, "approx": False, "word": word}

legs = [leg("Ausschuss", "Stadthaus, Bonn", NOW.replace(hour=18), NOW.replace(hour=17, minute=36), "Rad"),
        leg("Zahnarzt", "Poppelsdorfer Allee 12, Bonn", NOW.replace(hour=16, minute=30), NOW.replace(hour=16, minute=2), "Bus 603"),
        leg("Alt", "Irgendwo", NOW - timedelta(hours=3), NOW - timedelta(hours=4), "Rad"),
        leg("Jour fixe", "Landtag", NOW + timedelta(days=1, hours=-6), NOW + timedelta(days=1, hours=-7), "RE 5")]
st = weiter.steps(legs, NOW, TZ)
check([s["title"] for s in st] == ["Zahnarzt", "Ausschuss", "Jour fixe"], "nach Aufbruchzeit sortiert, Vergangenes fehlt")
check(st[0]["go"] == "16:02" and st[0]["place"] == "Poppelsdorfer Allee 12" and st[0]["kind"] == "bus", "Aufbruchzeit, Ort ohne Ortsteil, Verkehrsmittel")
check(st[1]["kind"] == "rad" and st[2]["when"].startswith("morgen"), "Rad schwarz, morgen benannt")
check(weiter.steps(None, NOW, TZ) == [], "ohne Wege: leer")

check(hilfsbild.WEITER_SEKUNDEN == 180 and ("weiter_bis", "weiter") in hilfsbild.SEITEN, "Seite „weiter“ ist in hilfsbild eingetragen")
import json, tempfile, os
f = os.path.join(tempfile.mkdtemp(), "z.json")
json.dump({"weiter_bis": NOW.timestamp() + 100, "ruhig_bis": NOW.timestamp() + 1000}, open(f, "w"))
check(hilfsbild.pruefen(f, NOW, False)[0] == "weiter", "Rangfolge: Abfahrt geht dem ruhigen Bild vor")
json.dump({"weiter_bis": NOW.timestamp() - 5}, open(f, "w"))
check(hilfsbild.pruefen(f, NOW, False)[0] is None, "abgelaufen: normales Bild")
anfahrt._get = orig

print()
print("ALLES OK" if not FAILED else f"{len(FAILED)} Fehler")
sys.exit(1 if FAILED else 0)
