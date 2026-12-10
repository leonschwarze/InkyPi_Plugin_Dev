"""Zugfahrten aus dem Kalender (tagesdashboard/reise.py, seit 1.79) ohne Rendern.

  python dev/test_reise.py

Prüft: den echten Navigator-Export (ICE 316, Köln Hbf → Bruxelles Midi) Feld für Feld; Termine, die keine
Navigator-Fahrten sind; Umstiege, Mitternacht, Gleisangaben; Wegzeit (Auskunft, Luftlinie, ohne Standort,
Zwischenspeicher); Fensterrechnung (je weiter der Bahnhof, desto früher); Merken und Abfragen der Fahrten;
Einstellungen; den ganzen Weg über bahn.load mit den Mocks (auch: Ausstieg im Ausland meldet keinen Ausfall);
deutsche Namen der Auslandsziele; dass das Log keine Bahnhofsnamen enthält.
"""
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dev"))
sys.path.insert(0, str(ROOT / "tagesdashboard"))

import requests  # noqa: E402

import anfahrt  # noqa: E402
import bahn  # noqa: E402
import mock_bahn  # noqa: E402
import mock_transitous  # noqa: E402
import mock_vrr  # noqa: E402
import reise  # noqa: E402
import status  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
fails = 0
BONN = (50.7374, 7.0982)


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("ok   " if ok else "FEHLER ") + name + ("" if ok else f": {got!r} statt {want!r}"))


def at(day, hh, mm=0):
    return datetime.fromisoformat(f"{day} {hh:02d}:{mm:02d}").replace(tzinfo=TZ)


# Der echte Termin (Titel, Ort, Beschreibung) vom 10.12.2026, Text unverändert
NAVI = ("Köln Hbf ➞ Bruxelles Midi\n11.12.2026\n2. Klasse\n\nICE 316\nNach Bruxelles Midi\n"
        "Ab 9:43 Köln Hbf, Gleis 5 D-G\nAn 11:35 Bruxelles Midi, Gleis 7\n\nDauer: 1h 52min\n\n"
        "Alle Angaben ohne Gewähr. Fahrplanänderungen vorbehalten. Bitte prüfen Sie kurz vor der Reise "
        "den aktuellen Fahrplan im DB Navigator.")


def event(desc=NAVI, start=None, title="Köln Hbf ➞ Bruxelles Midi", loc="Köln Hbf", all_day=False):
    start = start or at("2026-12-11", 9, 43)
    return {"title": title, "location": loc, "description": desc, "start": start,
            "end": start + timedelta(hours=1, minutes=52), "all_day": all_day}


# ---------------------------------------------------------------- Erkennen
t = reise.parse(event())
check("echter Export: Zug", (t["cat"], t["num"], t["label"]), ("ICE", "316", "ICE 316"))
check("echter Export: Bahnhöfe", (t["station"], t["target"]), ("Köln Hbf", "Bruxelles Midi"))
check("echter Export: Abfahrt und Ankunft", (t["dep"], t["arr"]), (at("2026-12-11", 9, 43), at("2026-12-11", 11, 35)))
check("echter Export: Gleise", (t["platform"], t["arr_platform"]), ("5 D-G", "7"))

check("ohne Beschreibung (Nachtzug von Hand eingetragen): keine Fahrt", reise.parse(event(desc="")), None)
check("Beschreibung ohne Zug", reise.parse(event(desc="Treffen am Gleis 5, Ab 9:43 Köln")), None)
check("Zugzeile ohne „Ab“: keine Fahrt", reise.parse(event(desc="ICE 316\nNach Brüssel\nDauer 2h")), None)
check("„Wagen 12“ ist kein Zug", reise.parse(event(desc="Wagen 12\nAb 9:43 Köln Hbf")), None)
check("ganztägiger Termin: keine Fahrt", reise.parse(event(all_day=True)), None)
check("Abfahrtszeit 15 h neben dem Termin: keine Fahrt",
      reise.parse(event(desc=NAVI.replace("Ab 9:43", "Ab 23:50"))), None)
check("Windows-Zeilenenden", reise.parse(event(desc=NAVI.replace("\n", "\r\n")))["label"], "ICE 316")

# Nahverkehr und Gleis ohne Angabe
rb = "Bonn Hbf ➞ Düsseldorf Hbf\n12.12.2026\n\nRE 5\nNach Wesel\nAb 8:04 Bonn Hbf\nAn 9:06 Düsseldorf Hbf"
r = reise.parse(event(desc=rb, start=at("2026-12-11", 8, 4), title="Bonn Hbf ➞ Düsseldorf Hbf", loc="Bonn Hbf"))
check("RE 5 ohne Gleis", (r["label"], r["station"], r["target"], r["platform"], r["dep"].hour), ("RE 5", "Bonn Hbf", "Wesel", "", 8))

# Umstieg: NUR so geprüft, wie der Parser gebaut ist (Aufbau eines echten Umstieg-Exports ist nicht bekannt)
two = ("Köln Hbf ➞ Paris Nord\n\nICE 16\nNach Bruxelles Midi\nAb 9:43 Köln Hbf, Gleis 5\nAn 11:35 Bruxelles Midi\n\n"
       "THA 9455\nNach Paris Nord\nAb 12:25 Bruxelles Midi\nAn 13:47 Paris Nord")
tw = reise.parse(event(desc=two))
check("zwei Abschnitte: der erste zählt", (tw["label"], tw["target"], tw["arr"].hour), ("ICE 16", "Bruxelles Midi", 11))

# Mitternacht: An-Zeit vor der Abfahrt gehört zum Folgetag
night = "Köln Hbf ➞ Wien\n\nNJ 40421\nNach Wien\nAb 22:15 Köln Hbf\nAn 7:30 Wien Hbf"
nt = reise.parse(event(desc=night, start=at("2026-12-11", 22, 15)))
check("Nachtzug: Ankunft am Folgetag", nt["arr"], at("2026-12-12", 7, 30))

# ---------------------------------------------------------------- Wegzeit
NOW = at("2026-12-11", 8, 0)
orig_get = anfahrt._get


def fresh():
    reise._WEG.clear()
    anfahrt._GEO.clear()
    anfahrt._TRANSIT.clear()


fresh()
mock_transitous.install(NOW, anfahrt)
arrive = at("2026-12-11", 9, 38)
mins, guessed = reise.walk_minutes("Köln Hbf", BONN, arrive, TZ, NOW)
check("Weg Bonn → Köln Hbf aus der Auskunft", (mins, guessed), (45, False))
calls = []
mock_transitous.install(NOW, anfahrt, fail=True)  # Auskunft aus – aber der Wert ist gemerkt
mins2, _ = reise.walk_minutes("Köln Hbf", BONN, arrive, TZ, NOW)
check("zweiter Abruf kommt aus dem Zwischenspeicher", mins2, 45)
fresh()
mins3, g3 = reise.walk_minutes("Köln Hbf", BONN, arrive, TZ, NOW)
check("Auskunft aus, Bahnhof unbekannt: fester Wert, geschätzt", (mins3, g3), (reise.FALLBACK_MIN, True))
fresh()
mock_transitous.install(NOW, anfahrt)
orig_transit = anfahrt.transit
anfahrt.transit = lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("simuliert"))
mins4, g4 = reise.walk_minutes("Köln Hbf", BONN, arrive, TZ, NOW)
want = reise.estimate(BONN, (50.9432, 6.9587))
check("Verbindungssuche aus, Ort bekannt: Schätzung aus der Luftlinie", (mins4, g4), (want, True))
check("Schätzung ist plausibel (Bonn–Köln 40–70 min)", 40 <= mins4 <= 70, True)
check("Schätzung: auch am selben Ort 15 min (Haltestelle, Gleis)", reise.estimate((50.7374, 7.0982), (50.7375, 7.0983)), 16)
anfahrt.transit = orig_transit
fresh()
check("ohne Standort: fester Wert", reise.walk_minutes("Köln Hbf", (None, None), arrive, TZ, NOW), (reise.FALLBACK_MIN, True))

# ---------------------------------------------------------------- Fenster
cfg = {"lead": 30, "buffer": 5, "after": 15, "route": True}
trip = reise.parse(event())
check("Fenster: Abfahrt − 45 − 5 − 30 = 8:23, Ende 9:58", reise.window(trip, 45, cfg),
      (at("2026-12-11", 8, 23), at("2026-12-11", 9, 58)))
near = reise.window(trip, 15, cfg)[0]
far = reise.window(trip, 90, cfg)[0]
check("je weiter der Bahnhof, desto früher die Karte", far < near, True)
check("Vorlauf null, Puffer null", reise.window(trip, 20, {"lead": 0, "buffer": 0, "after": 15})[0], at("2026-12-11", 9, 23))

# ---------------------------------------------------------------- Merken
fresh()
mock_transitous.install(NOW, anfahrt)
reise.forget()
found = reise.update([event(), event(desc="", title="Nachtzug")], NOW, TZ, BONN, cfg)
check("update: nur die Navigator-Fahrt", [f["label"] for f in found], ["ICE 316"])
check("update: Weg und Fensterbeginn", (found[0]["walk"], found[0]["start"]), (45, at("2026-12-11", 8, 23)))
check("active vor dem Fenster", reise.active(at("2026-12-11", 8, 22)), None)
check("active am Fensterbeginn", (reise.active(at("2026-12-11", 8, 23)) or {}).get("label"), "ICE 316")
check("active zur Abfahrt", (reise.active(at("2026-12-11", 9, 43)) or {}).get("label"), "ICE 316")
check("active noch um 9:58", (reise.active(at("2026-12-11", 9, 58)) or {}).get("label"), "ICE 316")
check("active danach", reise.active(at("2026-12-11", 9, 59)), None)
check("next_start vor dem Fenster", reise.next_start(at("2026-12-11", 7, 0)), at("2026-12-11", 8, 23))
check("next_start im Fenster: keins mehr", reise.next_start(at("2026-12-11", 9, 0)), None)

late = at("2026-12-11", 10, 30)
check("update: abgefahrene Fahrt fällt weg", reise.update([event()], late, TZ, BONN, cfg), [])
far_day = event(start=at("2026-12-14", 9, 43))
check("update: Fahrt in vier Tagen noch nicht", reise.update([far_day], NOW, TZ, BONN, cfg), [])
tomorrow = event(start=at("2026-12-12", 9, 43))
check("update: Fahrt morgen wird gemerkt", len(reise.update([tomorrow], NOW, TZ, BONN, cfg)), 1)
reise.forget()
check("forget", (reise.active(at("2026-12-11", 9, 0)), reise.next_start(NOW)), (None, None))

# zwei Fahrten: die mit der früheren Abfahrt gewinnt
second = event(desc=rb.replace("Ab 8:04", "Ab 9:50"), start=at("2026-12-11", 9, 50), title="x", loc="Bonn Hbf")
two_found = reise.update([second, event()], NOW, TZ, BONN, cfg)
check("zwei Fahrten: nach Abfahrt sortiert", [f["label"] for f in two_found], ["ICE 316", "RE 5"])
check("zwei Fahrten: die frühere ist aktiv", reise.active(at("2026-12-11", 9, 40))["label"], "ICE 316")

# ---------------------------------------------------------------- Einstellungen
def opts(**kw):
    values = {"reiseEnabled": "true", "reiseLead": "30", "reiseBuffer": "5", "trainRoute": "true"}
    values.update(kw)
    return (lambda k: values.get(k, "")), (lambda k: str(values.get(k, "")).lower() == "true")


check("Einstellungen: Standard", reise.read_config(*opts()), {"lead": 30, "buffer": 5, "after": 15, "route": True})
check("Einstellungen: aus", reise.read_config(*opts(reiseEnabled="false")), None)
check("Einstellungen: eigene Werte", reise.read_config(*opts(reiseLead="45", reiseBuffer="10")),
      {"lead": 45, "buffer": 10, "after": 15, "route": True})
check("Einstellungen: Unsinn fällt auf den Standard zurück", reise.read_config(*opts(reiseLead="abc", reiseBuffer="-3")),
      {"lead": 30, "buffer": 5, "after": 15, "route": True})
check("Einstellungen: Obergrenze", reise.read_config(*opts(reiseLead="9999", reiseBuffer="9999"))["lead"], 240)

# ---------------------------------------------------------------- ganzer Weg über bahn.load
bc = reise.bahn_config(trip, {"route": False})
check("bahn_config: Felder", (bc["station"], bc["cat"], bc["num"], bc["label"], bc["target"], bc["soft_target"]),
      ("Köln Hbf", "ICE", "316", "ICE 316", "Bruxelles Midi", True))
check("bahn_config: Datum steckt in dep_dt", bc["dep_dt"], at("2026-12-11", 9, 43))

orig = requests.Session.get
now = at("2026-12-11", 8, 40)


def run(scenario, config=bc, when=now):
    requests.Session.get = orig
    mock_bahn.install(when, scenario)
    mock_vrr.install(when, "ruhig")
    status.begin()
    out = bahn.load(config, when, TZ)
    failed = [(s, d) for s, k, d in status._events if k == "fail"]
    return out, failed


out, failed = run("ok")
check("load ok: Zustand, Abfahrt, Ziel, Gleis", (out["state"], out["planned"], out["dest"], out["platform"]),
      ("ok", "9:43", "Brüssel", "5"))
check("load ok: Ausstieg im Ausland meldet keinen Ausfall der Quelle", failed, [])
check("load ok: keine Ankunftszeile (Auskunft kennt Bruxelles Midi nicht)", out["arrival"], None)
out, failed = run("spaet")
check("load spaet: +10", (out["state"], out["delay"], out["actual"]), ("late", 10, "9:53"))
out, failed = run("gleis")
check("load gleis: Gleiswechsel", (out["platform"], out["platform_changed"], out["planned_platform"]), ("6", True, "5"))
out, failed = run("ausfall")
check("load ausfall", (out["state"], out["badge"]), ("cancelled", "fällt aus"))
out, failed = run("down")
check("load down: keine Daten, Karte bleibt", (out["state"], out["badge"], out["planned"]), ("unknown", "keine Daten", "9:43"))
out, _ = run("ok", when=at("2026-12-11", 9, 50))
check("load nach der Abfahrt: abgefahren", out["state"], "gone")

# Gegenprobe: ohne soft_target zählt der unbekannte Ausstieg wie bei der festen Zugkarte als Ausfall der Quelle
hard = dict(bc, soft_target=False)
_, failed_hard = run("ok", hard)
check("Gegenprobe: ohne soft_target wäre es ein Quellenausfall", bool(failed_hard), True)

# Fahrt von gestern 23:50 über Mitternacht gesucht: Datum kommt aus dep_dt, nicht aus „heute“
nacht = dict(bc, dep_dt=at("2026-12-11", 9, 43))
out, _ = run("ok", nacht, when=at("2026-12-10", 23, 30))
check("Fenster über Mitternacht: Fahrt von morgen wird gefunden",
      (out["state"], out["planned"]), ("unknown", "9:43"))  # Mock kennt nur den Tag von `now`: „nicht im Fahrplan“ ist korrekt
check("… mit Datum in der Notiz", "am 11.12." in out["note"], True)

# ---------------------------------------------------------------- Namen
check("Brüssel", bahn.nice_name("Bruxelles-Midi"), "Brüssel")
check("Brüssel (Kalendername)", bahn.nice_name("Bruxelles Midi"), "Brüssel")
check("Hbf fällt weg", bahn.nice_name("Düsseldorf Hbf"), "Düsseldorf")
check("Paris", bahn.nice_name("Paris-Gare de l'Est"), "Paris")
check("Inland bleibt", bahn.nice_name("Köln Messe/Deutz"), "Köln Messe/Deutz")
check("Wesel bleibt", bahn.nice_name("Wesel"), "Wesel")
check("exonym lässt Inlandsziele samt Hbf unverändert (feste Zugkarte)", bahn.exonym("Koblenz Hbf"), "Koblenz Hbf")
check("exonym: Wien (schon deutsch) bleibt", bahn.exonym("Wien Hbf"), "Wien Hbf")

# ---------------------------------------------------------------- Log
records = []


class Grab(logging.Handler):
    def emit(self, record):
        records.append(record.getMessage())


handler = Grab()
for name in ("reise", "bahn", "anfahrt"):
    logging.getLogger(name).addHandler(handler)
    logging.getLogger(name).setLevel(logging.DEBUG)
fresh()
mock_transitous.install(NOW, anfahrt, fail=True)  # Auskunft aus: sonst schriebe anfahrt den Ort ins Log
reise.update([event()], NOW, TZ, BONN, cfg)
run("ok")
text = " ".join(records)
check("Log nennt die Fahrt (Zug, Zeiten, geschätzter Weg)", "ICE 316" in text and "9:43" in text and "geschätzt" in text, True)
check("Log nennt weder Bahnhöfe noch Titel", any(w in text for w in ("Köln", "Bruxelles", "Brüssel")), False)
requests.Session.get = orig
anfahrt._get = orig_get

print("\nalles ok" if not fails else f"\n{fails} Fehler")
sys.exit(1 if fails else 0)
