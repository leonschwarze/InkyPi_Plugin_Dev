"""Plan B und Zugerkennung seit 1.96 ohne Rendern.

  python dev/test_planb_196.py

Prüft: (1) „streckenweit“ erst ab 3 betroffenen Zügen oder 2 betroffenen Linien, mit Gegenproben; (2) der eigene Zug
fährt live pünktlich und die Abfahrt steht bevor: die Lage allein löst kein Plan B mehr aus (mit Gegenproben für jede
Bedingung); (3) die Journalzeile „Plan B: Anlass = …“; (4) die Warnung zum festen Zug höchstens einmal je Stunde und gar
nicht, wenn Kalenderfahrten eingeschaltet sind; (5) ohne festen Zug (nur Kalender) entsteht dasselbe Bild.
"""
import logging
import os
import subprocess
import sys
import tempfile
from datetime import datetime, time, timedelta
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

import bahn  # noqa: E402
import planb  # noqa: E402
import streckenlage as sl  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
PT = datetime(2026, 11, 10, 8, 4, tzinfo=TZ)
fails = 0


def check(name, got, want):
    global fails
    if got != want:
        fails += 1
        print(f"FEHLER {name}: {got!r} != {want!r}")
    else:
        print(f"ok     {name}")


def ob(minute, delay=0, line="RE5", long=False, hour=7):
    ids = {sl._norm(line), "NX" + sl._norm(line)}
    return {"planned": datetime(2026, 11, 10, hour, minute, tzinfo=TZ), "delay": delay, "cancelled": False,
            "line": line, "ids": ids, "long": long, "known": True, "source": "test"}


def verdict(obs):
    return sl.assess(obs, "RE5", PT, None)


# ---- (1) Schwellen für „streckenweit“ ------------------------------------------------
r = verdict([ob(4, 0), ob(19, 0, "RE1"), ob(34, 20, "RE5"), ob(44, 20, "RE5")])
check("2 betroffene Züge derselben Linie: kein streckenweit (vorher ja)", r["verdict"], "linie")
r = verdict([ob(19, 0, "RE1"), ob(34, 20, "RE5"), ob(44, 20, "RE1")])
check("2 betroffene Züge auf 2 Linien: streckenweit", r["verdict"], "streckenweit")
check("   Linien stehen im Ergebnis", r["lines"], ["RE1", "RE5"])
r = verdict([ob(19, 0, "RE1"), ob(24, 20, "RE5"), ob(34, 20, "RE5"), ob(44, 20, "RE5")])
check("3 betroffene Züge einer Linie, Anteil ≥ 50 %: streckenweit", r["verdict"], "streckenweit")
r = verdict([ob(40, 0, "RE1"), ob(45, 0, "RE1"), ob(50, 0, "RE1"), ob(55, 0, "RE1"), ob(58, 0, "RE1"),
             ob(0, 20, "RE5", hour=5), ob(10, 20, "RE5", hour=5), ob(20, 20, "RE5", hour=5)])
check("Gegenprobe: 3 betroffene, aber nur eine Linie und kleiner Anteil: kein streckenweit",
      r["verdict"] != "streckenweit", True)
r = verdict([ob(34, 20, "RE5"), ob(44, 0, "RE5")])
check("1 betroffener von 2: kein streckenweit", r["verdict"] != "streckenweit", True)

# ---- (2) Der eigene Zug fährt pünktlich ----------------------------------------------
LAGE = {"verdict": "streckenweit", "trigger": True, "text": "Strecke: 2 von 3 Zügen +84", "expected": 67, "n": 3,
        "affected": 2, "tag": "Strecke betroffen", "lines": ["IC2", "RE5"]}
CFG = {"station": "Bonn Hbf", "target": "Düsseldorf Hbf", "cat": "RE", "num": "5", "label": "RE 5",
       "dep": time(8, 4), "dep_dt": PT}


def train(**kw):
    t = {"state": "ok", "badge": "pünktlich", "delay": 0, "label": "RE 5", "arrival": {"delay": 0, "name": "Düsseldorf"},
         "alerts": []}
    t.update(kw)
    return t


def card(t, now, lage=LAGE, closure=None):
    return planb.build(t, CFG, now, TZ, None, lage=lage, closure=closure)   # ohne Wohnort: kein Netz


close = PT - timedelta(minutes=12)
check("pünktlich, Abfahrt in 12 min: kein Plan B", card(train(), close), None)
check("pünktlich, Abfahrt in genau 20 min: kein Plan B", card(train(), PT - timedelta(minutes=20)), None)
check("Gegenprobe: Abfahrt in 40 min: Plan B bleibt", card(train(), PT - timedelta(minutes=40)) is not None, True)
check("Gegenprobe: +6 am Start: Plan B", card(train(delay=6, state="late"), close) is not None, True)
check("Gegenprobe: +6 am Ausstieg: Plan B", card(train(arrival={"delay": 6, "name": "D"}), close) is not None, True)
check("Gegenprobe: leicht +3 am Start: kein Plan B", card(train(delay=3, state="slight"), close), None)
check("Gegenprobe: ohne Live-Daten: Plan B", card(train(state="unknown", badge="ohne Live-Daten"), close) is not None, True)
check("Gegenprobe: Zug fällt aus: Plan B", card(train(state="cancelled"), close) is not None, True)
check("Gegenprobe: rote Meldung am Zug: Plan B",
      card(train(alerts=[{"level": "high", "source": "train"}]), close) is not None, True)
check("Gegenprobe: gemeldete Streckenstörung: Plan B",
      card(train(alerts=[{"source": "route", "kind": "acute", "level": "info"}]), close) is not None, True)
check("Gegenprobe: Sperrung (closure): Plan B",
      card(train(), close, closure={"text": "Köln Hbf gesperrt", "title": "X", "stations": ["Köln Hbf"]}) is not None, True)
check("Gegenprobe: ohne Lage und ohne Anlass: nichts", card(train(), close, lage=None), None)

# Einstellungen: eigene Werte, Unsinn fällt auf den Standard zurück, Grenzen
vals = lambda **kw: (lambda k: kw.get(k, ""))  # noqa: E731
check("Einstellung: Standard", planb.read_recover(vals()), (20, 5))
check("Einstellung: eigene Werte", planb.read_recover(vals(planbRecoverMin="30", planbRecoverDelay="8")), (30, 8))
check("Einstellung: Unsinn = Standard", planb.read_recover(vals(planbRecoverMin="abc", planbRecoverDelay="-3")), (20, 5))
check("Einstellung: Obergrenzen", planb.read_recover(vals(planbRecoverMin="9999", planbRecoverDelay="9999")), (120, 30))
check("Einstellung: 0 min = erst zur Abfahrt, Verspätung mindestens 1", planb.read_recover(vals(planbRecoverMin="0", planbRecoverDelay="0")), (0, 1))
check("eigene Werte: 40 min vorher reicht bei 45", card_ok := planb.build(train(), CFG, PT - timedelta(minutes=40), TZ, None,
      lage=LAGE, recover=(45, 5)), None)
check("eigene Werte: Gegenprobe 30 min bei Grenze 15: Plan B", planb.build(train(), CFG, PT - timedelta(minutes=30), TZ, None,
      lage=LAGE, recover=(15, 5)) is not None, True)
check("eigene Werte: +4 bei Grenze 3: Plan B", planb.build(train(delay=4, state="slight"), CFG, close, TZ, None,
      lage=LAGE, recover=(20, 3)) is not None, True)

# ---- (3) Journalzeilen ---------------------------------------------------------------
records = []


class Grab(logging.Handler):
    def emit(self, rec):
        records.append(rec.getMessage())


h = Grab()
planb.logger.addHandler(h)
planb.logger.setLevel(logging.INFO)
card(train(), close)
check("Journal: übergangene Lage", any("übergangen" in m and "RE 5 live pünktlich" in m for m in records), True)
records.clear()
card(train(), PT - timedelta(minutes=40))
line = next((m for m in records if "Anlass =" in m), "")
check("Journal: Anlass, Lage und Linien", all(x in line for x in ("Strecke: 2 von 3 Zügen +84", "streckenweit", "3 Züge",
                                                                 "2 betroffen", "IC2,RE5", "Prognose +67")), True)
records.clear()
card(train(state="cancelled"), PT - timedelta(minutes=40), lage=None)
check("Journal: Ausfall ohne Lage", any("Anlass = RE 5 fällt aus" in m and "Lage - (" in m for m in records), True)
planb.logger.removeHandler(h)

# ---- (4) Warnung zum festen Zug --------------------------------------------------------
warns = []


class GrabW(logging.Handler):
    def emit(self, rec):
        if rec.levelno >= logging.WARNING:
            warns.append(rec.getMessage())


hw = GrabW()
bahn.logger.addHandler(hw)
opt = lambda k: ""  # noqa: E731
flag = lambda k: k == "trainEnabled"  # noqa: E731
bahn._warned_at[0] = None
for _ in range(5):
    bahn.read_config(opt, flag)
check("Warnung unvollständig: 5 Runden, eine Zeile", len(warns), 1)
bahn._warned_at[0] -= bahn._WARN_EVERY_S + 1
bahn.read_config(opt, flag)
check("   nach einer Stunde wieder eine", len(warns), 2)
warns.clear()
bahn._warned_at[0] = None
check("mit Kalenderfahrten: gar keine Warnung, Ergebnis None", (bahn.read_config(opt, flag, calendar_only=True), warns),
      (None, []))
check("fester Zug aus: keine Warnung", (bahn.read_config(opt, lambda k: False), warns), (None, []))
bahn.logger.removeHandler(hw)

# ---- (5) Nur Kalenderzüge, fester Zug leer oder aus -----------------------------------------
def render(extra):
    out = tempfile.mkdtemp(prefix="plan196-")
    cmd = [sys.executable, str(DEV / "render.py"), "tagesdashboard", "--time", "2026-12-11 08:40", "--reise", "spaet",
           "--sizes", "800x480", "--out", out] + extra
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    pngs = sorted(Path(out).glob("*.png"))
    return (pngs[0].read_bytes() if pngs else b""), res.stdout + res.stderr


base, _ = render([])
leer, log = render(["--set", "trainStation="])
check("fester Zug ohne Bahnhof, Kalenderzug an: Bild wie mit festem Zug", leer == base and bool(base), True)
check("   keine Warnung „unvollständig“", "unvollständig" in log, False)
aus, log = render(["--set", "trainEnabled=false"])
check("fester Zug aus: Bild wie mit festem Zug", aus == base, True)

# ---- seit 1.99: Fernverkehr heißt nach der Zugnummer, nicht nach der Liniennummer ----
import planb  # noqa: E402
check("ICE mit Linie 40 und Zugnummer: „ICE 822“",
      planb.train_name({"mode": "HIGHSPEED_RAIL", "routeShortName": "40", "tripShortName": "822"}), "ICE 822")
check("IC mit Kategorie im Kurznamen: „IC 2216“",
      planb.train_name({"mode": "LONG_DISTANCE", "routeShortName": "IC 2216", "tripShortName": "2216"}), "IC 2216")
check("Regionalzug bleibt „RE 5“", planb.train_name({"mode": "REGIONAL_RAIL", "routeShortName": "RE5"}), "RE 5")
check("Bus bleibt „Bus 610“", planb.train_name({"mode": "BUS", "routeShortName": "610"}), "Bus 610")
check("Fernzug ohne Zugnummer: wie bisher über die Linie",
      planb.train_name({"mode": "HIGHSPEED_RAIL", "routeShortName": "40"}), "Linie 40")
import streckenlage as sl2  # noqa: E402
tz = ZoneInfo("Europe/Berlin")
e = {"timeSchedule": "2026-12-15T09:21:00+01:00", "time": "2026-12-15T09:33:17+01:00", "timeType": "REAL",
     "journeyId": "x", "journeyInfo": {"destination": {"evaNumber": "8000085"}},
     "transport": {"category": "IC", "journeyDescription": "IC 5107", "journeyNumber": 5107,
                   "line": {"name": "RE1"}, "via": [{"evaNumber": "8000207"}]}}
obs = sl2.observations_openboards([{"departures": [e]}], 8000085, datetime(2026, 12, 15, 9, 33, tzinfo=tz),
                                  datetime(2026, 12, 15, 9, 30, tzinfo=tz), tz)
check("OpenBoards: IC 5107 trägt nicht die Linie „RE1“", [o["line"] for o in obs], ["IC5107"])

print()
print("ALLES OK" if not fails else f"{fails} Prüfung(en) fehlgeschlagen")
sys.exit(1 if fails else 0)
