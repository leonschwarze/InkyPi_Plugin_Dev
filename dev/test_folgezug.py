"""Folgezüge in der Zugkarte (seit 1.101): ohne Rendern, gegen dev/mock_bahn.py (DEV_FOLGE)."""
import os, sys, logging
from datetime import datetime, time
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.setdefault("INKYPI_DIR", os.path.join(HERE, "..", "..", "InkyPi"))
sys.path.insert(0, os.path.join(os.environ["INKYPI_DIR"], "src"))
import requests, mock_bahn  # noqa: E402
from plugins.tagesdashboard import bahn  # noqa: E402

logging.disable(logging.CRITICAL)
tz = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 10, 7, 42, tzinfo=tz)
CFG = {"station": "Bonn Hbf", "cat": "RE", "num": "5", "label": "RE 5", "dep": time(8, 4), "start": time(7, 0),
       "end": time(9, 0), "days": [1], "target": "Düsseldorf Hbf", "alerts": True}
FAIL = []


def check(name, ok):
    print(("ok    " if ok else "FEHLER"), name)
    if not ok:
        FAIL.append(name)


def run(mode, cfg=CFG, now=NOW, scenario="ok"):
    if mode:
        os.environ["DEV_FOLGE"] = mode
    else:
        os.environ.pop("DEV_FOLGE", None)
    previous = requests.Session.get
    mock_bahn.install(now, scenario)
    try:
        return bahn.load(cfg, now, tz).get("followers")
    finally:
        requests.Session.get = previous


f = run("ok")
check("zwei pünktliche Folgezüge (8:34, 9:04)", f == [{"time": "8:34", "delay": 0, "cancelled": False},
                                                     {"time": "9:04", "delay": 0, "cancelled": False}])
check("nur Richtung Düsseldorf: RE 5 der Gegenrichtung (8:57) und RE 1 (8:34) fehlen",
      all(x["time"] in ("8:34", "9:04") for x in f) and len(f) == 2)
check("ohne weitere Züge (kein DEV_FOLGE) bleibt die Liste leer", run(None) == [])
f = run("spaet")
check("Verspätungen werden übernommen (+3, +9)", [x["delay"] for x in f] == [3, 9])
f = run("ausfall")
check("ausgefallener Folgezug ist markiert", f[0]["cancelled"] is True and f[1]["cancelled"] is False)
cfg = dict(CFG, target="")
check("ohne Ausstieg gilt das gleiche Endziel", [x["time"] for x in run("ok", cfg)] == ["8:34", "9:04"])
cfg = dict(CFG, target="Koblenz Hbf")
check("Ausstieg Koblenz: nur der Zug in diese Richtung (8:57), nicht die nach Düsseldorf",
      [x["time"] for x in run("ok", cfg)] == ["8:57"])
late = datetime(2026, 11, 10, 8, 40, tzinfo=tz)
check("schon abgefahrene Folgezüge entfallen", [x["time"] for x in run("ok", CFG, late)] == ["9:04", "9:34"])
check("bei Ausfall der Bahn-API: leere Liste, kein Fehler", not run("ok", CFG, NOW, "down"))

# Fehler im Abruf darf nichts werfen
srcs = bahn.sources()
class Kaputt:
    def get(self, *a, **k):
        raise requests.ConnectionError("weg")
check("Abruffehler: leere Liste", bahn.followers(Kaputt(), srcs, CFG, "8000044",
      datetime(2026, 11, 10, 8, 4, tzinfo=tz), NOW, tz) == [])

print("\nAlles in Ordnung." if not FAIL else f"\n{len(FAIL)} Fehler.")
sys.exit(1 if FAIL else 0)
