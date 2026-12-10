"""Plan B für den Pendelzug (seit 1.83) ohne Rendern.

  python dev/test_planb.py

Prüft: Auslöser und Schwellen (15 min), Vorgänger aus der IRIS-Tafel, Auswahl der Verbindungen (ICE hervorgehoben,
schnellste nur, wenn ≥ 3 min früher), Ausschluss des eigenen Zuges, Zubringer, Vergleich mit der planmäßigen Ankunft,
Garantie ab 20 min, Fehlerfall (kein Netzfehler bis ins Bild) und Gegenprobe: ohne Anlass keine Karte.
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parent.parent
DEV = REPO / "dev"
inkypi_src = Path(os.environ.get("INKYPI_DIR", REPO.parent / "InkyPi")).resolve() / "src"
sys.path.insert(0, str(DEV))
from render import link_plugins  # noqa: E402

link_plugins(inkypi_src)
sys.path.insert(0, str(inkypi_src))
sys.path.insert(0, str(REPO / "tagesdashboard"))

import anfahrt  # noqa: E402
import mock_transitous  # noqa: E402
import planb  # noqa: E402
import status  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 10, 7, 42, tzinfo=TZ)
fails = 0


def check(name, got, want):
    global fails
    if got != want:
        fails += 1
        print(f"FEHLER {name}: {got!r} != {want!r}")
    else:
        print(f"ok     {name}")


def train(**kw):
    base = {"label": "RE 5", "state": "late", "delay": 0, "alerts": [], "arrival": {"name": "Düsseldorf", "planned": "8:58",
            "actual": "8:58", "delay": 0, "cancelled": False}}
    base.update(kw)
    return base


# ---- Auslöser ----------------------------------------------------------------
check("pünktlich: kein Plan B", planb.reasons(train(state="ok")), [])
check("+14 am Start: noch nicht", planb.reasons(train(delay=14)), [])
check("+15 am Start: ja", planb.reasons(train(delay=15)), ["RE 5 +15"])
check("+15 erst am Ausstieg: ja", planb.reasons(train(arrival={"name": "Düsseldorf", "planned": "8:58", "actual": "9:13", "delay": 15,
                                                            "cancelled": False})), ["an Düsseldorf +15"])
check("Ausfall", planb.reasons(train(state="cancelled")), ["RE 5 fällt aus"])
check("Teilausfall", planb.reasons(train(state="partial")), ["RE 5: Teilausfall"])
check("abgefahren: nichts mehr zu retten", planb.reasons(train(state="gone", delay=30)), [])
check("Streckenstörung vorab", planb.reasons(train(alerts=[{"source": "route", "kind": "acute", "level": "info", "text": "x"}])),
      ["Streckenstörung"])
check("Baustelle auf der Strecke löst nicht aus",
      planb.reasons(train(alerts=[{"source": "route", "kind": "build", "level": "info", "text": "x"}])), [])
check("rote Meldung am Zug", planb.reasons(train(alerts=[{"source": "train", "kind": "notice", "level": "high", "text": "x"}])),
      ["Störung gemeldet"])
check("Vorgänger +14 nicht", planb.reasons(train(state="ok"), 14), [])
check("Vorgänger +15", planb.reasons(train(state="ok"), 15), ["Vorgänger +15"])
check("Garantie: +19 nein", planb.expected_delay(train(delay=19, arrival={"delay": 19})), 19)
check("Ausfall zählt für die Garantie", planb.expected_delay(train(state="cancelled")) >= planb.GUARANTEE_MIN, True)

# ---- Vorgänger aus IRIS --------------------------------------------------------
plan = b"""<timetable><s id="-1-2607-1"><dp pt="2611100734" ppth="Koeln Hbf|Duesseldorf Hbf"/></s>
<s id="-2-2607-1"><dp pt="2611100804" ppth="Koeln Hbf|Duesseldorf Hbf"/></s>
<s id="-3-2607-1"><dp pt="2611100740" ppth="Remagen|Koblenz Hbf"/></s></timetable>""".replace(b"Koeln", "Köln".encode()).replace(
    b"Duesseldorf", "Düsseldorf".encode())
chg = b"""<timetable><s id="-1-2607-1"><dp ct="2611100753"/></s><s id="-2-2607-1"><dp ct="2611100830"/></s>
<s id="-3-2607-1"><dp ct="2611100800"/></s></timetable>"""
pt = datetime(2026, 11, 10, 8, 4, tzinfo=TZ)
check("Vorgänger: +19 in Richtung Ziel, der eigene Zug und die Gegenrichtung zählen nicht",
      planb.preceding_from_iris([plan], chg, pt, "Düsseldorf Hbf", TZ), 19)
check("Vorgänger ohne Änderungen", planb.preceding_from_iris([plan], None, pt, "Düsseldorf Hbf", TZ), 0)

# ---- Verbindungen --------------------------------------------------------------
data = mock_transitous._plan_dus(NOW, "beide")
opts = planb.parse_itineraries(data, TZ, NOW, "RE5", pt)
check("eigener Zug und gestrichene Fahrt fallen heraus (3 von 5 bleiben)", len(opts), 3)
check("nach Ankunft sortiert", [o["arr"].strftime("%H:%M") for o in opts], ["09:03", "09:07", "09:29"])
ice = next(o for o in opts if o["long"])
check("ICE: Einstieg Siegburg/Bonn, Zubringer Bahn 66", (ice["board"], ice["line"], ice["feeder"]),
      ("Siegburg/Bonn", "ICE 521", "Bahn 66"))
fast = opts[0]
check("schnellste Verbindung: Einstieg ist der Zug, Bus 62 ist Zubringer", (fast["line"], fast["feeder"]), ("RB 48", "Bus 62"))
rows = planb.choose(opts)
check("ICE zuerst, schnellste dazu (4 min früher)", [r["kind"] for r in rows], ["ice", "fast"])
check("schnellste nur 2 min früher: nur der ICE",
      [r["kind"] for r in planb.choose([dict(opts[0], arr=ice["arr"] - timedelta(minutes=2)), ice])], ["ice"])
check("ohne ICE nur die schnellste", [r["kind"] for r in planb.choose([o for o in opts if not o["long"]])], ["fast"])
check("keine Verbindung", planb.choose([]), [])
view = planb.rows_view(rows, datetime(2026, 11, 10, 8, 58, tzinfo=TZ), NOW)
check("Abstand zur planmäßigen Ankunft 8:58", [r["diff_text"] for r in view], ["+9", "+5"])
check("früher als planmäßig = negativ", planb.rows_view(rows, datetime(2026, 11, 10, 9, 10, tzinfo=TZ), NOW)[0]["diff_text"], "-3")
check("Zeiten der Zeile", (view[0]["go"], view[0]["dep"], view[0]["arr"], view[0]["how"]), ("7:52", "8:21", "9:07", "Bahn 66 ab Rosental"))
check("Wartezeit bis „los“", view[0]["wait"], 10)
check("nur Verbindungen ab jetzt", planb.parse_itineraries(data, TZ, NOW + timedelta(minutes=30), "RE5", pt)[0]["arr"].hour, 9)
check("… 7:52 ist dann vorbei", all(o["go"] >= NOW + timedelta(minutes=29) for o in
                                    planb.parse_itineraries(data, TZ, NOW + timedelta(minutes=30), "RE5", pt)), True)

# ---- build mit Mock ------------------------------------------------------------
class Sess:  # Transitous nur über anfahrt._get (Mock)
    headers = {"User-Agent": "x"}


os.environ["DEV_PLANB"] = "beide"
mock_transitous.install(NOW, anfahrt)
cfg = {"cat": "RE", "num": "5", "dep": NOW.replace(hour=8, minute=4).time(), "target": "Düsseldorf Hbf", "station": "Bonn Hbf"}
status.reset()
card = planb.build(train(delay=22, arrival={"name": "Düsseldorf", "planned": "8:58", "actual": "9:20", "delay": 22,
                                            "cancelled": False}), cfg, NOW, TZ, (50.7358, 7.0990), Sess())
check("Karte: Gründe", card["why"], ["RE 5 +22"])
check("Karte: Garantie greift bei +22", card["guarantee"], True)
check("Karte: zwei Zeilen", [r["kind"] for r in card["rows"]], ["ice", "fast"])
check("Karte: Abstand", card["rows"][0]["diff_text"], "+9")
check("Gegenprobe: ohne Anlass keine Karte", planb.build(train(state="ok"), cfg, NOW, TZ, (50.7358, 7.0990), Sess()), None)
check("Garantie erst ab 20 (+17: nein)", planb.build(train(delay=17, arrival={"name": "D", "planned": "8:58", "actual": "9:15",
                                                                              "delay": 17, "cancelled": False}), cfg, NOW, TZ,
                                                     (50.7358, 7.0990), Sess())["guarantee"], False)
mock_transitous.install(NOW, anfahrt, fail=True)
anfahrt._GEO.clear()
card = planb.build(train(delay=22), cfg, NOW, TZ, (50.7358, 7.0990), Sess())
check("Fehlerfall: Karte mit Hinweis statt Absturz", (card["rows"], bool(card["problem"])), ([], True))
check("Ohne Wohnort: Hinweis", bool(planb.build(train(delay=22), cfg, NOW, TZ, (None, None), Sess())["problem"]), True)

print("ALLES OK" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
