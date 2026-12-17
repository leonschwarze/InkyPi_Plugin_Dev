"""Plan B in zwei Stufen (seit 1.102) ohne Rendern.

  python dev/test_planb_zweistufig.py

Prüft: (1) Vorwarnung früh, volle Karte ab dem Entscheidungszeitpunkt bei ≥ 20 min, „Zug nehmen“ darunter;
(2) der Entscheidungszeitpunkt richtet sich nach „spätestens los“ der Alternative (früher als 30 min vor der Abfahrt, wenn
nötig); (3) harte Auslöser (Ausfall, Teilausfall, Sperrung) zeigen Plan B sofort, gemeldete Streckenstörung und rote Meldung laufen
zweistufig; (4) Trend aus den
Läufen davor (steigt, stabil, sinkt, ohne Vergleichswert); (5) Fehler bei Transitous; (6) die Verlaufsdatei.
"""
import json
import os
import sys
import tempfile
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
fails = 0


def check(name, got, want):
    global fails
    if got != want:
        fails += 1
        print(f"FEHLER {name}: {got!r} != {want!r}")
    else:
        print(f"ok     {name}")


def at(h, m):
    return datetime(2026, 11, 10, h, m, tzinfo=TZ)


def train(delay=0, **kw):
    t = {"state": "ok", "badge": "pünktlich", "delay": delay, "label": "RE 5",
         "arrival": {"name": "Düsseldorf", "planned": "8:58", "delay": delay, "cancelled": False}, "alerts": []}
    t.update(kw)
    return t


class Sess:
    headers = {"User-Agent": "x"}


CFG = {"cat": "RE", "num": "5", "dep": at(8, 4).time(), "target": "Düsseldorf Hbf", "station": "Bonn Hbf",
       "label": "RE 5"}
HOME = (50.7358, 7.0990)
os.environ["DEV_PLANB"] = "beide"   # beste Alternative: ICE, „spätestens los“ 7:52 (Mock)
mock_transitous.install(at(7, 42), anfahrt)


def build(t, now, lage=None, **kw):
    planb._HIST.clear() if kw.pop("fresh", True) else None
    status.reset()
    return planb.build(t, CFG, now, TZ, HOME, Sess(), lage=lage, **kw)


def stage(card):
    return (card or {}).get("note", {}).get("stage") if card and card.get("note") else ("plan" if card else None)


# ---- (1) Stufen --------------------------------------------------------------
check("7:10, +24: Vorwarnung", stage(build(train(24), at(7, 10))), "warn")
check("7:10, +14 (unter der Auslöseschwelle): nichts", build(train(14), at(7, 10)), None)
check("Entscheidung (7:34): +24 bleibt: volle Karte", stage(build(train(24), at(7, 34))), "plan")
check("Entscheidung: +20 ist genau die Garantie: volle Karte", stage(build(train(20), at(7, 34))), "plan")
check("Entscheidung: +19: Zug nehmen", stage(build(train(19), at(7, 34))), "take")
check("Entscheidung: +15: Zug nehmen", stage(build(train(15), at(7, 34))), "take")
check("kurz vor der Abfahrt, +17: Zug nehmen", stage(build(train(17), at(7, 58))), "take")
check("Gegenprobe: vor der Entscheidung (7:33) +24: noch Vorwarnung", stage(build(train(24), at(7, 33))), "warn")

# ---- (2) Entscheidung richtet sich nach „spätestens los“ -----------------------
planned = at(8, 4)
check("ohne Alternative: 30 min vor Abfahrt", planb.decision_time(planned, None), at(7, 34))
check("Alternative erst um 8:10 nötig: bleibt bei 30 min", planb.decision_time(planned, at(8, 10)), at(7, 34))
check("Alternative 7:30 los: 5 min davor (7:25)", planb.decision_time(planned, at(7, 30)), at(7, 25))
card = build(train(24), at(7, 10))
check("Vorwarnung nennt Entscheidung und „spätestens los“ (Mock: los 7:52 → Entscheidung 7:34)",
      ("Entscheidung 7:34" in " ".join(card["note"]["lines"]), "spätestens los 7:52" in " ".join(card["note"]["lines"])),
      (True, True))

# ---- (3) harte Auslöser sofort -------------------------------------------------
check("Ausfall um 7:10: sofort Plan B", stage(build(train(0, state="cancelled"), at(7, 10))), "plan")
check("Teilausfall um 7:10: sofort Plan B", stage(build(train(0, state="partial"), at(7, 10))), "plan")
ROUTE = [{"source": "route", "kind": "acute", "level": "info", "text": "x"}]
RED = [{"source": "train", "kind": "notice", "level": "high", "text": "x"}]
card = build(train(0, alerts=ROUTE), at(7, 10))
check("gemeldete Streckenstörung um 7:10: nur Vorwarnung", (stage(card), "Streckenstörung gemeldet" in card["note"]["lines"][0]),
      ("warn", True))
check("rote Zugmeldung um 7:10: nur Vorwarnung", stage(build(train(0, alerts=RED), at(7, 10))), "warn")
check("Streckenstörung zur Entscheidung, Zug pünktlich: Zug nehmen", stage(build(train(0, alerts=ROUTE), at(7, 36))), "take")
check("Streckenstörung zur Entscheidung, Zug +24: volle Karte", stage(build(train(24, alerts=ROUTE), at(7, 36))), "plan")
check("Streckenstörung ist nicht hart", planb.is_hard(train(0, alerts=ROUTE)), False)
LAGE = {"verdict": "streckenweit", "trigger": True, "text": "Strecke: 3 von 4 Zügen +30", "expected": 24, "n": 4,
        "affected": 3, "tag": "", "lines": ["RE5"]}
card = build(train(0), at(7, 10), lage=LAGE)
check("Prognose der Lage allein früh: Vorwarnung mit „Strecke wackelt“", (stage(card), "Strecke wackelt" in card["note"]["lines"][0]),
      ("warn", True))
check("… zur Entscheidung mit Prognose +24: volle Karte", stage(build(train(0), at(7, 36), lage=LAGE)), "plan")
check("… mit Prognose +17: Zug nehmen", stage(build(train(0), at(7, 36), lage=dict(LAGE, expected=17))), "take")
check("Sperrung bleibt hart (closure)", planb.is_hard(train(0), {"text": "x"}), True)

# ---- (4) Trend ---------------------------------------------------------------
key = "2026-11-10 08:04 RE5"
planb._HIST.clear()
for minute, v in ((10, 22), (20, 22), (25, 21)):
    planb.remember_value(key, at(7, minute), v)
check("stabil (22 → 21)", planb.trend(key, at(7, 25), 21)[0], "stabil")
check("sinkt (22 → 17)", planb.trend(key, at(7, 25), 17), ("sinkt", 22))
check("steigt (22 → 27)", planb.trend(key, at(7, 25), 27), ("steigt", 22))
planb._HIST.clear()
planb.remember_value(key, at(7, 24), 22)
check("nur ein Wert vor 3 min: kein Trend", planb.trend(key, at(7, 27), 21), (None, None))
# Läufe nacheinander: 7:15 +24, 7:30 +24, 7:36 +17 → Zug nehmen, sinkt
planb._HIST.clear()
build(train(24), at(7, 15), fresh=False)
build(train(24), at(7, 24), fresh=False)
card = build(train(17), at(7, 36), fresh=False)
check("Ablauf: erst +24, dann +17 → Zug nehmen und „sinkt (zuvor +24)“",
      (stage(card), card["note"]["lines"][0].startswith("Verspätung sinkt (zuvor +24)")), ("take", True))
planb._HIST.clear()
build(train(22), at(7, 15), fresh=False)
build(train(22), at(7, 24), fresh=False)
card = build(train(22), at(7, 36), fresh=False)
check("Ablauf: +22 stabil → volle Karte mit „Verspätung stabil“", (stage(card), "Verspätung stabil" in card["why"]), ("plan", True))
planb._HIST.clear()
build(train(20), at(7, 15), fresh=False)
build(train(20), at(7, 24), fresh=False)
card = build(train(27), at(7, 36), fresh=False)
check("Ablauf: steigt → volle Karte", (stage(card), any("steigt" in w for w in card["why"])), ("plan", True))

# ---- (5) Fehler bei Transitous --------------------------------------------------
mock_transitous.install(at(7, 42), anfahrt, fail=True)
anfahrt._GEO.clear()
check("Transitous fällt aus, früh: trotzdem Vorwarnung", stage(build(train(24), at(7, 10))), "warn")
check("Transitous fällt aus, spät, +24: Karte mit Hinweis", (stage(build(train(24), at(7, 40))),
      bool(build(train(24), at(7, 40))["problem"])), ("plan", True))
check("Transitous fällt aus, spät, +17: Zug nehmen", stage(build(train(17), at(7, 40))), "take")
mock_transitous.install(at(7, 42), anfahrt)

# ---- (6) Verlaufsdatei --------------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "v.jsonl")
    build(train(24), at(7, 10), verlauf=path)
    build(train(24), at(7, 36), verlauf=path)
    build(train(0), at(7, 40), verlauf=path)   # ohne Anlass wird trotzdem mitgeschrieben
    rows = [json.loads(l) for l in open(path, encoding="utf-8")]
    check("Verlauf: drei Zeilen", len(rows), 3)
    check("Verlauf: Stufen", [r["stufe"] for r in rows], ["warn", "plan", None])
    check("Verlauf: Felder", sorted(rows[0]), sorted(["t", "zug", "ab", "min_vor", "zustand", "d_start", "d_ziel", "lage",
                                                      "prognose", "n", "betroffen", "wert", "trend", "stufe", "meldungen"]))
    check("Verlauf: keine Bahnhofs- oder Ortsnamen", "Düsseldorf" in open(path, encoding="utf-8").read(), False)
    planb.VERLAUF_MAX = 600
    for i in range(30):
        build(train(24), at(7, 10) + timedelta(seconds=i), verlauf=path)
    check("Verlauf: bleibt unter der Grenze (kürzt alte Zeilen)", os.path.getsize(path) < 1500, True)
    check("Verlauf: kein Pfad, kein Fehler", planb.record_run(None, train(5), CFG, at(8, 4), at(7, 10)), False)

print("ALLES OK" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
