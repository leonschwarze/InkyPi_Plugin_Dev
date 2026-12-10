"""Chip der Kalenderfahrt im Nachtbild und in der Wochenvorschau (seit 1.81, Terminzeile ausblenden seit 1.82) ohne Rendern.

  python dev/test_reise_chip.py

Prüft reise.first_on (nur der Tag zählt, bei mehreren die erste Fahrt, keine Navigator-Termine -> None) und
ansichten.train_line (fester Zug, Kalenderfahrt, beide: die frühere gewinnt, keiner) sowie ansichten.night und
ansichten.week mit trip_on – und dass alles ohne trip_on wie vor 1.81 bleibt.
"""
import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tagesdashboard"))

import ansichten  # noqa: E402
import reise  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
fails = []


def check(name, ok, info=""):
    print(("ok   " if ok else "FEHLER ") + name + ("" if ok else f"  {info}"))
    if not ok:
        fails.append(name)


def navi(day, h, m, cat="ICE", num="316", station="Köln Hbf"):
    text = (f"{station} ➞ Brüssel\n{cat} {num}\nNach Bruxelles Midi\nAb {h}:{m:02d} {station}, Gleis 5\n"
            f"An {h + 2}:{m:02d} Bruxelles Midi, Gleis 7\n")
    start = datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)
    return {"summary": "Reise", "start": start, "all_day": False, "description": text}


D = date(2026, 12, 11)
frueh, spaet = navi(D, 7, 5, "RE", "5", "Bonn Hbf"), navi(D, 9, 43)
andere = navi(date(2026, 12, 12), 8, 0, "ICE", "100")
von_hand = {"summary": "Nachtzug nach Wien", "start": datetime(2026, 12, 11, 22, 15, tzinfo=TZ),
            "all_day": False, "description": ""}

# --- first_on
check("erste Fahrt des Tages", reise.first_on([spaet, frueh, andere], D)["label"] == "RE 5")
check("andere Tage zählen nicht", reise.first_on([andere], D) is None)
check("Termin ohne Navigator-Text -> keine Fahrt", reise.first_on([von_hand], D) is None)
check("keine Termine -> None", reise.first_on([], D) is None and reise.first_on(None, D) is None)

# --- train_line
fest = {"label": "RE 5", "station": "Bonn Hbf", "days": [0, 1, 2, 3, 4], "dep": time(8, 4)}
trip_on = lambda d: reise.first_on([spaet, andere], d)  # noqa: E731
check("nur Kalenderfahrt", ansichten.train_line(None, trip_on, D) == ("ICE 316 9:43", "ab Köln Hbf"))
check("nur fester Zug", ansichten.train_line(fest, None, D) == ("RE 5 8:04", "ab Bonn Hbf"))
check("beide: die frühere gewinnt (fest 8:04 vor 9:43)", ansichten.train_line(fest, trip_on, D)[0] == "RE 5 8:04")
fest_spaet = dict(fest, dep=time(10, 30), label="RE 9")
check("beide: Kalenderfahrt früher", ansichten.train_line(fest_spaet, trip_on, D)[0] == "ICE 316 9:43")
check("Wochenende ohne festen Zug und ohne Fahrt", ansichten.train_line(fest, trip_on, date(2026, 12, 13)) == (None, ""))
check("ohne beides", ansichten.train_line(None, None, D) == (None, ""))
check("Minute zweistellig", ansichten.train_line(None, lambda d: reise.parse(navi(D, 9, 5)), D)[0] == "ICE 316 9:05")

# --- night / week
now = datetime(2026, 12, 10, 23, 40, tzinfo=TZ)
noch_ohne = lambda *a, **k: (None, None)  # noqa: E731
n = ansichten.night(now, [], [], None, None, None, None, None, trip_on=trip_on)
check("night: Chip und Bahnhof", (n["train"], n["train_from"]) == ("ICE 316 9:43", "ab Köln Hbf"))
n0 = ansichten.night(now, [], [], None, None, None, None, None)
check("night ohne trip_on wie vor 1.81", (n0["train"], n0["train_from"]) == (None, ""))
n1 = ansichten.night(now, [], [], None, None, None, fest, None)
check("night nur fester Zug unverändert", (n1["train"], n1["train_from"]) == ("RE 5 8:04", "ab Bonn Hbf"))

sonntag = datetime(2026, 12, 6, 19, 30, tzinfo=TZ)
trip_woche = lambda d: reise.first_on([spaet], d)  # noqa: E731
wk = ansichten.week(sonntag, [], lambda d: [], None, None, None, None, trip_on=trip_woche)
chips = {r["date"]: r["train"] for r in wk["rows"]}
check("week: Chip nur am Fahrtag (Fr 11.12.)", chips == {"7.12.": None, "8.12.": None, "9.12.": None, "10.12.": None,
                                                         "11.12.": "ICE 316 9:43", "12.12.": None, "13.12.": None}, chips)
wk0 = ansichten.week(sonntag, [], lambda d: [], None, None, None, None)
check("week ohne trip_on: kein Chip", all(r["train"] is None for r in wk0["rows"]))

# --- Terminzeile ausblenden (seit 1.82)
def item(ev, title=None):
    return {"title": title or ev["summary"], "all_day": False, "time": "9:43", "source": ev, "sort": (1, ev["start"])}


anderer = {"summary": "Sitzung", "start": datetime(2026, 12, 11, 10, 0, tzinfo=TZ), "all_day": False, "description": ""}
items = [item(spaet), item(anderer)]
n2 = ansichten.night(datetime(2026, 12, 10, 23, 40, tzinfo=TZ), [], items, None, None, None, None, None,
                     trip_on=lambda d: reise.first_on([spaet, anderer], d))
check("night: Terminzeile der Fahrt weg, andere bleibt", [e["title"] for e in n2["events"]] == ["Sitzung"])
n3 = ansichten.night(datetime(2026, 12, 10, 23, 40, tzinfo=TZ), [], items, None, None, None, None, None)
check("night ohne trip_on: beide Zeilen", len(n3["events"]) == 2)
n4 = ansichten.night(datetime(2026, 12, 10, 23, 40, tzinfo=TZ), [], items, None, None, None, fest, None,
                     trip_on=lambda d: reise.first_on([spaet, anderer], d))
check("night: fester Zug gewinnt -> Terminzeile bleibt", len(n4["events"]) == 2 and n4["train"] == "RE 5 8:04")
wk2 = ansichten.week(sonntag, [], lambda d: items if d == D else [], None, None, None, None,
                     trip_on=lambda d: reise.first_on([spaet, anderer], d))
fr = [r for r in wk2["rows"] if r["date"] == "11.12."][0]
check("week: Chip da, Terminzeile der Fahrt weg", fr["train"] == "ICE 316 9:43" and [i["title"] for i in fr["items"]] == ["Sitzung"])
spaetabend = {"summary": "Reise", "start": datetime(2026, 12, 11, 19, 30, tzinfo=TZ), "all_day": False,
              "end": datetime(2026, 12, 11, 23, 50, tzinfo=TZ),
              "description": "ICE 7\nNach Wien\nAb 19:30 Köln Hbf, Gleis 3\nAn 23:50 Wien Hbf\n"}
wk3 = ansichten.week(sonntag, [], lambda d: [item(spaetabend)] if d == D else [], None, None, None, None,
                     trip_on=lambda d: reise.first_on([spaetabend], d), evening=(time(18), time(23)))
check("week: Abendfahrt zählt für „freie Abende“ weiter als Termin", "Fr" not in wk3["free"], wk3.get("free"))

print()
print("Alles in Ordnung." if not fails else f"{len(fails)} Fehler: {fails}")
sys.exit(1 if fails else 0)
