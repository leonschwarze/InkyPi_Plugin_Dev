"""Urlaubsbild wartet auf die Abfahrt des Kalenderzuges (seit 1.108), ohne Rendern.

  python dev/test_urlaub_zug.py
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tagesdashboard"))
import reise  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("ok   " if ok else "FEHLER ") + name + ("" if ok else f": {got!r} statt {want!r}"))


def at(day, hh, mm=0):
    return datetime.fromisoformat(f"{day} {hh:02d}:{mm:02d}").replace(tzinfo=TZ)


NAVI = ("Köln Hbf ➞ Brüssel\n11.12.2026\n\nICE 316\nNach Bruxelles Midi\nAb 9:43 Köln Hbf, Gleis 5\n"
        "An 11:35 Bruxelles Midi, Gleis 7\n")


def ev(day, hh, mm, desc=NAVI):
    s = at(day, hh, mm)
    return {"title": "Zug", "location": "", "description": desc, "start": s, "end": s + timedelta(hours=2),
            "all_day": False}


tag = at("2026-12-11", 0).date()
SPAET = NAVI.replace("11.12.2026", "11.12.2026").replace("Ab 9:43", "Ab 14:05").replace("ICE 316", "ICE 514")
events = [ev("2026-12-11", 9, 43), ev("2026-12-11", 14, 5, SPAET), ev("2026-12-12", 8, 0), ev("2026-12-11", 12, 0, desc="")]
check("vor der Abfahrt: beide Züge des Tages", reise.departures_after(events, tag, at("2026-12-11", 8, 0)),
      [at("2026-12-11", 9, 43), at("2026-12-11", 14, 5)])
check("nach der ersten Abfahrt: nur noch der zweite", reise.departures_after(events, tag, at("2026-12-11", 9, 44)),
      [at("2026-12-11", 14, 5)])
check("genau zur Abfahrt: abgefahren", reise.departures_after(events, tag, at("2026-12-11", 14, 5)), [])
check("nach dem letzten Zug: leer, Urlaubsbild darf kommen", reise.departures_after(events, tag, at("2026-12-11", 20)), [])
check("ohne Termine", reise.departures_after([], tag, at("2026-12-11", 8)), [])
print("ALLES OK" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
