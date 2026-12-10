"""Regionalzüge aus dem Kalender und Plan B an der Kalenderfahrt (seit 1.85).

  python dev/test_reise_regional.py

Format „Zug: RB48 / Abfahrt: Bonn Hbf um 11.12.2026, 08:54 / Ankunft: Köln Hbf um …“ (Muster-Termin): Parser mit
Varianten und Randfällen, Chip im Nachtbild, dann der ganze Weg mit den Mocks: bahn.load findet die Linie RB 48
(Linienfeld l=48), Ausstieg Köln Hbf mit Ankunftszeile, Plan B löst bei Verspätung/Ausfall aus und zeigt Verbindungen
nach Köln.
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tagesdashboard"))
sys.path.insert(0, str(ROOT / "dev"))

import requests  # noqa: E402

import ansichten  # noqa: E402
import anfahrt  # noqa: E402
import bahn  # noqa: E402
import mock_bahn  # noqa: E402
import mock_transitous  # noqa: E402
import mock_vrr  # noqa: E402
import planb  # noqa: E402
import reise  # noqa: E402
import status  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("ok   " if ok else "FEHLER ") + name + ("" if ok else f": {got!r} statt {want!r}"))


def at(day, hh, mm=0):
    return datetime.fromisoformat(f"{day} {hh:02d}:{mm:02d}").replace(tzinfo=TZ)


MUSTER = ("Geplant: 11.12.2026, 08:54 bis 09:22, MEZ\nOrt: Bonn Hbf\nZug: RB48\n"
          "Abfahrt: Bonn Hbf um 11.12.2026, 08:54\nAnkunft: Köln Hbf um 11.12.2026, 09:22")


def event(desc=MUSTER, start=None, title="RB48 nach Köln", loc="Bonn Hbf", all_day=False):
    start = start or at("2026-12-11", 8, 54)
    return {"title": title, "location": loc, "description": desc, "start": start,
            "end": start + timedelta(minutes=28), "all_day": all_day}


# ---------------------------------------------------------------- Parser
t = reise.parse(event())
check("Muster: Zug, Bahnhof, Ziel", (t["cat"], t["num"], t["label"], t["station"], t["target"]),
      ("RB", "48", "RB 48", "Bonn Hbf", "Köln Hbf"))
check("Muster: Abfahrt und Ankunft", (t["dep"], t["arr"]), (at("2026-12-11", 8, 54), at("2026-12-11", 9, 22)))
check("Leerzeichen in der Zugnummer", reise.parse(event(desc=MUSTER.replace("RB48", "RB 48")))["label"], "RB 48")
check("RE 5 und S-Bahn", [reise.parse(event(desc=MUSTER.replace("RB48", z)))["label"] for z in ("RE 5", "S 23", "RE5")],
      ["RE 5", "S 23", "RE 5"])
check("Gleis hinter der Zeit", reise.parse(event(desc=MUSTER.replace("08:54\nAnkunft", "08:54, Gleis 2\nAnkunft")))["platform"], "2")
check("ohne Ankunft: Ziel leer, keine Ankunft",
      (lambda x: (x["target"], x["arr"]))(reise.parse(event(desc=MUSTER.split("\nAnkunft")[0]))), ("", None))
check("ohne Abfahrt: keine Fahrt", reise.parse(event(desc="Zug: RB48\nAnkunft: Köln Hbf um 11.12.2026, 09:22")), None)
check("ohne Zugzeile: keine Fahrt", reise.parse(event(desc="Abfahrt: Bonn Hbf um 11.12.2026, 08:54")), None)
check("Datum steht in der Zeile: auch bei Termin am Vortag (< 12 h) richtig",
      reise.parse(event(start=at("2026-12-11", 0, 30), desc=MUSTER.replace("08:54", "00:40").replace("09:22", "01:10")))["dep"],
      at("2026-12-11", 0, 40))
check("Abfahrt weit weg vom Termin: keine Fahrt", reise.parse(event(start=at("2026-12-12", 8, 54))), None)
check("unmögliches Datum: keine Fahrt", reise.parse(event(desc=MUSTER.replace("11.12.2026, 08:54", "31.02.2026, 08:54"))), None)
check("Ankunft nach Mitternacht", reise.parse(event(desc=MUSTER.replace("08:54", "23:50").replace("09:22", "00:20"),
                                                      start=at("2026-12-11", 23, 50)))["arr"], at("2026-12-12", 0, 20))
zwei = MUSTER + "\nZug: RE 5\nAbfahrt: Köln Hbf um 11.12.2026, 09:40\nAnkunft: Düsseldorf Hbf um 11.12.2026, 10:05"
t2 = reise.parse(event(desc=zwei))
check("Umstieg: nur der erste Zug", (t2["label"], t2["target"], t2["arr"]), ("RB 48", "Köln Hbf", at("2026-12-11", 9, 22)))
check("ganztägig: keine Fahrt", reise.parse(event(all_day=True)), None)
check("Fließtext mit „Zug:“ ohne Nummer: keine Fahrt",
      reise.parse(event(desc="Zug: pünktlich\nAbfahrt: Bonn Hbf um 11.12.2026, 08:54")), None)
check("Navigator-Export unverändert erkannt",
      reise.parse(event(desc="ICE 316\nNach Bruxelles Midi\nAb 9:43 Köln Hbf, Gleis 5 D-G\nAn 11:35 Bruxelles Midi",
                        start=at("2026-12-11", 9, 43)))["label"], "ICE 316")

# ---------------------------------------------------------------- Chip im Nachtbild
D = datetime(2026, 12, 11).date()
trip_on = lambda d: reise.first_on([event()], d)  # noqa: E731
check("Chip", ansichten.train_line(None, trip_on, D), ("RB 48 8:54", "ab Bonn Hbf"))

# ---------------------------------------------------------------- ganzer Weg mit den Mocks
os.environ["DEV_PROTO"] = "reise,reise-rb48"
cfg = reise.bahn_config(t, {"route": False})
check("bahn_config: Ausstieg Köln Hbf", (cfg["station"], cfg["target"], cfg["label"]), ("Bonn Hbf", "Köln Hbf", "RB 48"))
orig = requests.Session.get
now = at("2026-12-11", 8, 35)
HOME = (50.7323, 7.0970)


def run(scenario):
    requests.Session.get = orig
    mock_bahn.install(now, scenario)
    mock_vrr.install(now, "ruhig")
    status.begin()
    out = bahn.load(cfg, now, TZ)
    failed = [(s, d) for s, k, d in status._events if k == "fail"]
    return out, failed


out, failed = run("ok")
check("load ok: Zug gefunden, Gleis, Ziel", (out["state"], out["planned"], out["platform"]), ("ok", "8:54", "2"))
check("load ok: Ankunftszeile Köln 9:22", (out["arrival"] or {}).get("planned"), "9:22")
check("load ok: keine Quellenausfälle", failed, [])
check("Plan B ohne Anlass: keine Karte", planb.build(out, cfg, now, TZ, HOME), None)

out, failed = run("spaet")
check("load spaet: +25, Ankunft 9:47", (out["state"], out["delay"], (out["arrival"] or {}).get("actual")), ("late", 25, "9:47"))
mock_transitous.install(now, anfahrt)
os.environ["DEV_PLANB"] = "beide"
card = planb.build(out, cfg, now, TZ, HOME)
check("Plan B löst aus", bool(card and card["why"]), True)
check("Plan B: Garantie greift (≥ 20 min)", card["guarantee"], True)
check("Plan B: Verbindungen nach Köln, davon ein ICE",
      (len(card["rows"]) >= 1, any("ICE" in str(r) for r in card["rows"])), (True, True))
check("Plan B: kein Fehlertext", card["problem"], "")

out, failed = run("ausfall")
card = planb.build(out, cfg, now, TZ, HOME)
check("Ausfall: Plan B mit Verbindungen", (out["state"], bool(card), bool(card and card["rows"])), ("cancelled", True, True))

os.environ["DEV_PLANB"] = "nichts"
out, failed = run("spaet")
card = planb.build(out, cfg, now, TZ, HOME)
check("Plan B ohne Alternative: eigene Fahrt zählt nicht, Hinweis statt Verbindungen",
      (bool(card), not card["rows"] or all("RB" not in str(r) for r in card["rows"])), (True, True))

requests.Session.get = orig
print("\nalles ok" if not fails else f"\n{fails} Fehler")
sys.exit(1 if fails else 0)
