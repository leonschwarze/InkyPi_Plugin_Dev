"""Risikozuschlag je Alternative und Kalibrierlog (seit 1.88) ohne Rendern.

  python dev/test_planb_risiko.py

Prüft: rate_options (eigener Einstieg nutzt die eigene Lage, fremder Einstieg wird bewertet, Bus/unklar/Fehler = kein
Zuschlag), choose (Sortierung nach Ankunft mit Zuschlag, altes Verhalten ohne Risiko), rows_view (Risikozeile,
Etiketten, Spanne), Kalibrierlog und Auswertung.
"""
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

import planb  # noqa: E402
import streckenlage  # noqa: E402
import streckenlage_auswerten as ausw  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 10, 7, 42, tzinfo=TZ)
fails = 0


def check(name, cond):
    global fails
    print(("ok     " if cond else "FEHLER ") + name)
    if not cond:
        fails += 1


def opt(line, board, go_min, arr_min, long=False, rail=True, delay=0):
    go = NOW + timedelta(minutes=go_min)
    return {"go": go, "arr": NOW + timedelta(minutes=arr_min), "eff": NOW + timedelta(minutes=arr_min), "risk": 0,
            "lage": None, "board_rail": rail, "long": long, "line": line, "board_dep": go, "board": board,
            "feeder": "", "feeder_stop": "", "transfers": 0, "board_sched": go, "delay": delay}


class Sess:  # Marker: nur „vorhanden“ zählt
    pass


calls = []


def fake_load(cfg_rate, verdict, expected):
    def load(session, cfg, planned, now, tz, train, cid=None, key=None):
        calls.append(cfg["station"])
        return {"verdict": verdict, "expected": expected}
    return load


cfg = {"station": "Bonn Hbf", "target": "Düsseldorf Hbf", "cat": "RE", "num": "5"}
own = {"verdict": "streckenweit", "expected": 16}
orig = streckenlage.load

# 1) Eigener Einstieg: Lage des Pendelzugs, kein Zusatzlauf; fremder Einstieg: eigener Lauf, ruhig -> kein Zuschlag
calls.clear()
streckenlage.load = fake_load(cfg, "ruhig", 0)
o = [opt("RB 48", "Bonn Hbf", 27, 80), opt("ICE 521", "Siegburg/Bonn", 10, 85, long=True)]
planb.rate_options(o, cfg, own, NOW, TZ, Sess())
check("eigener Einstieg bekommt den Zuschlag der eigenen Lage", o[0]["risk"] == 16 and o[0]["lage"] == "streckenweit")
check("fremder Einstieg wird einzeln bewertet (ein Zusatzlauf)", calls == ["Siegburg/Bonn"])
check("ruhiger fremder Einstieg: kein Zuschlag", o[1]["risk"] == 0 and o[1]["lage"] == "ruhig")
check("Ankunft mit Zuschlag", o[0]["eff"] - o[0]["arr"] == timedelta(minutes=16) and o[1]["eff"] == o[1]["arr"])

# 2) Meldet die Verbindung schon Verspätung, zählt nur der Rest
streckenlage.load = fake_load(cfg, "streckenweit", 20)
o = [opt("ICE 521", "Siegburg/Bonn", 10, 85, long=True, delay=12)]
planb.rate_options(o, cfg, own, NOW, TZ, Sess())
check("bereits gemeldete Verspätung wird abgezogen (20 − 12)", o[0]["risk"] == 8)

# 3) Fehler, unklar, Bus, keine Sitzung
streckenlage.load = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
o = [opt("ICE 521", "Siegburg/Bonn", 10, 85, long=True)]
planb.rate_options(o, cfg, own, NOW, TZ, Sess())
check("Fehler in der Lage: kein Zuschlag, keine Ausnahme", o[0]["risk"] == 0 and o[0]["lage"] is None)
streckenlage.load = fake_load(cfg, "unklar", 30)
o = [opt("ICE 521", "Siegburg/Bonn", 10, 85, long=True)]
planb.rate_options(o, cfg, own, NOW, TZ, Sess())
check("Urteil „unklar“: kein Zuschlag", o[0]["risk"] == 0)
streckenlage.load = fake_load(cfg, "streckenweit", 30)
o = [opt("Bus 62", "Rosental", 5, 90, rail=False)]
planb.rate_options(o, cfg, own, NOW, TZ, Sess())
check("Bus am Einstieg wird nicht bewertet", o[0]["risk"] == 0)
o = [opt("ICE 521", "Siegburg/Bonn", 10, 85, long=True)]
planb.rate_options(o, cfg, own, NOW, TZ, None)
check("ohne Sitzung kein Zusatzlauf", o[0]["risk"] == 0)

# 4) Höchstens RATE_STATIONS Zusatzläufe
calls.clear()
streckenlage.load = fake_load(cfg, "ruhig", 0)
o = [opt(f"RB {i}", f"Halt {i}", 10 + i, 80 + i) for i in range(5)]
planb.rate_options(o, cfg, own, NOW, TZ, Sess())
check("höchstens RATE_STATIONS Zusatzläufe", len(calls) == planb.RATE_STATIONS)
streckenlage.load = orig

# 5) choose: Sortierung nach Ankunft mit Zuschlag
ice = opt("ICE 521", "Siegburg/Bonn", 10, 85, long=True)
rb = opt("RB 48", "Bonn Hbf", 27, 81)
rb.update(risk=16, eff=rb["arr"] + timedelta(minutes=16), lage="streckenweit")
ice.update(lage="ruhig")
rows = planb.choose([rb, ice])
check("ruhiger ICE vor riskanter RB (Ankunft mit Zuschlag 85 < 97)", [r["line"] for r in rows] == ["ICE 521"] or
      rows[0]["line"] == "ICE 521")
check("riskante, nominell schnellste Verbindung bleibt sichtbar", {r["line"] for r in rows} == {"ICE 521", "RB 48"})
ice.update(risk=16, eff=ice["arr"] + timedelta(minutes=16), lage="streckenweit")
rows = planb.choose([rb, ice])
check("beide riskant: früher ankommend zuerst (RB 97 vor ICE 101)", rows[0]["line"] == "RB 48")
a, b = opt("ICE 521", "X", 10, 85, long=True), opt("RB 48", "Y", 27, 80)
rows = planb.choose([b, a])
check("ohne Risiko: altes Verhalten (ICE zuerst, schnellste dazu)", [r["line"] for r in rows] == ["ICE 521", "RB 48"])

# 6) rows_view
ice.update(risk=0, eff=ice["arr"], lage="ruhig")
view = planb.rows_view(planb.choose([rb, ice]), NOW + timedelta(minutes=60), NOW)
byline = {r["line"]: r for r in view}
check("Risikozeile nur bei Risiko", byline["RB 48"]["risk"] == 16 and byline["RB 48"]["risk_arr"] == f"{(rb['eff']):%-H:%M}"
      and byline["ICE 521"]["risk"] == 0)
check("„Strecke frei“ nur bei geprüfter ruhiger Zeile neben einer riskanten", byline["ICE 521"]["calm"] and not byline["RB 48"]["calm"])
check("Spanne: schwarz bis Echtzeit, schraffiert bis Risiko", byline["RB 48"]["bar"]["r"] > 0 and byline["ICE 521"]["bar"]["r"] == 0
      and 0 <= byline["RB 48"]["bar"]["b"] <= 100)
check("ohne irgendein Risiko: weder Spanne noch Etikett",
      all(r["bar"] is None and not r["calm"] and not r["risk"] for r in planb.rows_view(planb.choose([a, b]), None, NOW)))

v2 = planb.rows_view(planb.choose([rb, ice]), None, NOW, own_station="Bonn Hbf")
b2 = {r["line"]: r for r in v2}
check("Hinweis „andere Strecke“ nur bei anderem Einstiegsbahnhof", b2["ICE 521"]["other"] and not b2["RB 48"]["other"])
check("kein Hinweis ohne Risiko im Spiel",
      not any(r["other"] for r in planb.rows_view(planb.choose([a, b]), None, NOW, own_station="Bonn Hbf")))

# 7) Kalibrierlog
with tempfile.TemporaryDirectory() as d:
    pfad = os.path.join(d, "log.json")
    zug = {"state": "late", "delay": 10, "arrival": {"delay": 14}}
    plan = NOW + timedelta(minutes=22)
    lage = {"verdict": "streckenweit", "expected": 16, "n": 5, "affected": 4, "median": 18}
    check("Log: unklar wird nicht geschrieben", not streckenlage.log_record(pfad, cfg, plan, NOW, TZ, {"verdict": "unklar"}, zug))
    check("Log: schreibt einen Eintrag", streckenlage.log_record(pfad, cfg, plan, NOW, TZ, lage, zug))
    streckenlage.log_record(pfad, cfg, plan, NOW + timedelta(minutes=10), TZ, dict(lage, expected=18),
                            dict(zug, arrival={"delay": 20}))
    daten = streckenlage._log_read(pfad)
    e = next(iter(daten.values()))
    check("Log: ein Eintrag je Zug und Tag, erste Prognose bleibt, letzter Stand überschreibt",
          len(daten) == 1 and e["pred_first"] == 16 and e["pred"] == 18 and e["arr"] == 20 and e["runs"] == 2)
    alt = NOW - timedelta(days=streckenlage.LOG_KEEP_DAYS + 5)
    streckenlage.log_record(pfad, cfg, alt + timedelta(minutes=22), alt, TZ, lage, zug)
    streckenlage.log_record(pfad, cfg, plan, NOW, TZ, lage, zug)
    check("Log: Einträge älter als LOG_KEEP_DAYS verschwinden", len(streckenlage._log_read(pfad)) == 1)
    check("Log: kaputte Datei bricht nichts", (open(pfad, "w").write("{kaputt") or True)
          and streckenlage.log_record(pfad, cfg, plan, NOW, TZ, lage, zug))
    zeilen, k = ausw.auswerten({"a": {"pred": 16, "arr": 12, "verdict": "streckenweit", "n": 5},
                                "b": {"pred": 10, "arr": 14, "verdict": "linie", "n": 4},
                                "c": {"pred": 30, "arr": 0, "cancelled": True}})
    check("Auswertung: Bias/MAE ohne Ausfall", k["n"] == 2 and k["bias"] == 0 and k["mae"] == 4)

print("\nALLES OK" if not fails else f"\n{fails} FEHLER")
sys.exit(1 if fails else 0)
