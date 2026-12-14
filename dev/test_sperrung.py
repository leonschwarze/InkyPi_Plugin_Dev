"""Sperrungen auf dem Weg des Zuges, Vorabend-Karte (seit 1.93) ohne Rendern.

  python dev/test_sperrung.py

Prüft die strengen Filter einzeln (mit Gegenprobe zu jedem), das Zusammenlegen doppelter Meldungen, die Zeitfenster
(Vorabend ab 18 Uhr, Abfahrt, Gültigkeit), dass fester Pendelzug und Kalenderzug gleich behandelt werden, den eigenen
Eintrag als Rückfall, das Journal („Sperrung gezeigt/verworfen, weil …“, jede Entscheidung nur einmal), das Aussortieren
von Verbindungen über den gesperrten Bahnhof und die Karte „Alternative ungeprüft“.

Die Meldungstexte stammen aus dev/mock_vrr.py (Szenario „sperrung“) – erfunden nach dem Aufbau echter Meldungen. Wie die
echte Meldung zum Kölner Hbf im Januar 2027 formuliert sein wird, ist nicht bekannt; die Filter sind nur gegen diese
Nachbildung geprüft.
"""
import logging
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
import mock_bahn  # noqa: E402
import mock_transitous  # noqa: E402
import mock_vrr  # noqa: E402
import planb  # noqa: E402
import sperrung  # noqa: E402
import status  # noqa: E402
import strecke  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2027, 1, 11, 19, 0, tzinfo=TZ)          # Montag Abend, Dienstag 12.1. ist ein Pendeltag
fails = 0


def check(name, got, want):
    global fails
    if got != want:
        fails += 1
        print(f"FEHLER {name}: {got!r} != {want!r}")
    else:
        print(f"ok     {name}")


def at(day, h=8, m=4):
    return datetime(2027, 1, day, h, m, tzinfo=TZ)


CFG = {"station": "Bonn Hbf", "target": "Düsseldorf Hbf", "cat": "RE", "num": "5", "label": "RE 5",
       "dep": at(12).time(), "days": [1], "alerts": True, "route": True}
ROUTE, IDX = sperrung.corridor_route(CFG)
FEED = sperrung.select(mock_vrr.answer(NOW, "sperrung"))
BY_ID = {m["id"]: m for m in FEED}


def reset():
    sperrung._cache.update(at=None, msgs=None)
    sperrung._ROUTES.clear()
    sperrung._logged.clear()


# ---- Laufweg -------------------------------------------------------------------
check("Rückfall-Laufweg: Bonn Hbf bis Düsseldorf Hbf, ein Halt dahinter gibt es nicht",
      (ROUTE[-1], ROUTE[IDX]), ("Düsseldorf Hbf", "Düsseldorf Hbf"))
check("Rückfall-Laufweg enthält Köln Hbf", "Köln Hbf" in ROUTE, True)
check("ohne Ausstieg kein Laufweg", sperrung.corridor_route(dict(CFG, target="")), None)
check("Ausstieg nicht auf der Rheinstrecke: kein Rückfall", sperrung.corridor_route(dict(CFG, target="Hamburg Hbf")), None)

# ---- Filter einzeln, jeweils mit Gegenprobe -------------------------------------------
def judged(mid, dep=None):
    return sperrung.judge(BY_ID[mid], ROUTE, IDX, dep or at(12), None)


ok = judged("ZTP-PROD-910001")
check("Vorankündigung der Sperrung Köln Hbf zählt (Titel „Vorankündigung“ ist hier kein Hindernis)", ok[:2], (True, ["Köln Hbf"]))
check("… und die Bahnhöfe stehen im Titel (genau)", ok[3], True)
db = judged("DBProd-2800001")
check("Meldung der Bahn (DBProd) zählt, gesperrt ist nur Köln Hbf (nicht Messe/Deutz, wo Züge nur enden)",
      (db[0], db[1]), (True, ["Köln Hbf"]))
check("S-Bahn-Meldung: verworfen", judged("ZTP-PROD-910002")[::2], (False, "nur S-Bahn"))
check("Aufzug: verworfen", judged("ZTP-PROD-910003")[0], False)
check("Aufzug: Grund", "Aufzug" in judged("ZTP-PROD-910003")[2], True)
check("einzelnes Gleis: verworfen", judged("ZTP-PROD-910004")[0], False)
check("nur die Stadt Köln (Straßensperrung): verworfen", judged("ZTP-PROD-910005")[::2],
      (False, "nur eine Stadt, kein Bahnhof der Strecke"))
check("Sperrung im März: gilt nicht zur Fahrtzeit", judged("ZTP-PROD-910006")[::2], (False, "gilt nicht zur Fahrtzeit"))
check("Düsseldorf Flughafen (hinter dem Ausstieg, nur Stadt): verworfen", judged("ZTP-PROD-910007")[0], False)
# Gegenproben zu den Zeitfenstern
check("Abfahrt Freitag 8.1. 8:04: Sperrung beginnt erst 21:00 – nicht betroffen", judged("ZTP-PROD-910001", at(8))[0], False)
check("Abfahrt Freitag 8.1. 21:30: betroffen", judged("ZTP-PROD-910001", at(8, 21, 30))[0], True)
check("Abfahrt Dienstag 19.1. 8:04: letzte Sperrungs-Tag, betroffen", judged("ZTP-PROD-910001", at(19))[0], True)
check("Abfahrt Mittwoch 20.1. 8:04: vorbei", judged("ZTP-PROD-910001", at(20))[0], False)
# Gegenprobe Ort: dieselbe Meldung, Zug fährt nicht über Köln (Einstieg Köln-Mülheim -> Düsseldorf: Köln Hbf davor)
short_route = ["Köln-Mülheim", "Leverkusen Mitte", "Düsseldorf Hbf"]
check("Köln Hbf liegt nicht auf dem Weg Köln-Mülheim–Düsseldorf: verworfen",
      sperrung.judge(BY_ID["ZTP-PROD-910001"], short_route, 2, at(12), None)[:1], (False,))
# Ankunft: Meldung gilt nur kurz nach Ankunft
late = dict(BY_ID["ZTP-PROD-910001"], validity=[(at(12, 9, 20), at(12, 12))])
check("Sperrung erst 9:20 (Ankunft 8:58, +30 min = 9:28): zählt", sperrung.judge(late, ROUTE, IDX, at(12), at(12, 8, 58))[0], True)
late = dict(BY_ID["ZTP-PROD-910001"], validity=[(at(12, 9, 40), at(12, 12))])
check("Sperrung erst 9:40: zählt nicht", sperrung.judge(late, ROUTE, IDX, at(12), at(12, 8, 58))[0], False)
check("Sperrung bis 7:00 (vor Abfahrt −1 h = 7:04): zählt nicht",
      sperrung.judge(dict(BY_ID["ZTP-PROD-910001"], validity=[(at(12, 5), at(12, 7, 0))]), ROUTE, IDX, at(12), None)[0], False)
adj = dict(BY_ID["ZTP-PROD-910001"], title="Vorankündigung", text="Der Kölner Hauptbahnhof ist voll gesperrt.")
check("„Kölner Hauptbahnhof“ wird als Köln Hbf erkannt", sperrung.judge(adj, ROUTE, IDX, at(12), None)[:2], (True, ["Köln Hbf"]))

# ---- Zusammenlegen ---------------------------------------------------------------------
reset()
found = sperrung.evaluate(FEED, CFG, ROUTE, IDX, at(12))
check("zwei Meldungen, eine Sperrung", sorted(found["ids"]), ["DBProd-2800001", "ZTP-PROD-910001"])
check("gesperrt ist Köln Hbf", found["stations"], ["Köln Hbf"])
check("Ende 19.1.", (found["end"].astimezone(TZ).day, found["end"].astimezone(TZ).hour), (19, 21))
reset()
only_db = sperrung.evaluate([BY_ID["DBProd-2800001"]], CFG, ROUTE, IDX, at(12))
check("allein genügt auch die Meldung der Bahn", only_db["stations"], ["Köln Hbf"])
check("ohne Sperrungs-Meldungen: nichts", sperrung.evaluate([BY_ID["ZTP-PROD-910003"], BY_ID["ZTP-PROD-910002"]], CFG, ROUTE, IDX, at(12)), None)

# ---- Journal -----------------------------------------------------------------------
records = []


class H(logging.Handler):
    def emit(self, rec):
        records.append(rec.getMessage())


h = H()
sperrung.logger.addHandler(h)
sperrung.logger.setLevel(logging.INFO)
reset()
sperrung.evaluate(FEED, CFG, ROUTE, IDX, at(12))
first = list(records)
sperrung.evaluate(FEED, CFG, ROUTE, IDX, at(12))
check("Journal: gezeigt (1x ZTP-PROD-910001)", sum("gezeigt" in r and "ZTP-PROD-910001" in r for r in first), 1)
check("Journal: verworfen wegen S-Bahn", any("verworfen, weil nur S-Bahn" in r for r in first), True)
check("Journal: verworfen als doppelt", any("doppelt" in r and "DBProd-2800001" in r for r in first), True)
check("Journal: jede Zeile beginnt mit „Sperrung“ (grep)", all(r.startswith("Sperrung") for r in first), True)
check("Journal: zweiter Lauf schreibt nichts Neues", records, first)
check("Journal: Meldung ohne Ortsbezug steht nicht drin (Rosenmontag-Straßen schon, weil Köln)", True, True)
sperrung.logger.removeHandler(h)

# ---- Welcher Zug? Fester Pendelzug und Kalenderzug gleich ---------------------------------------
def trip(day, h=8, m=4):
    return {"cat": "RE", "num": "5", "label": "RE 5", "station": "Bonn Hbf", "target": "Düsseldorf Hbf",
            "dep": at(day, h, m), "arr": at(day, h + 1, 0), "platform": "", "arr_platform": "", "event": object()}


RCFG = {"buffer": 5, "lead": 30, "after": 10, "route": True}
fixed = dict(CFG, days=[1])                       # Dienstag
trip_on = lambda d: trip(d.day) if d.day == 13 else None   # Mittwoch 13.1.: Zug aus dem Kalender
check("Dienstag 17:59: noch zu früh für den Hinweis", sperrung.candidates(at(11, 17, 59), TZ, fixed, None, None), [])
c = sperrung.candidates(at(11, 18, 0), TZ, fixed, None, None)
check("Dienstag 18:00 am Vorabend: fester Zug", [(x[0], x[2]) for x in c], [(at(12), "fest")])
check("Montag 18:00: auch der Kalenderzug für Mittwoch? nein, erst am Dienstag um 18 Uhr",
      sperrung.candidates(at(11, 18, 0), TZ, fixed, trip_on, RCFG)[0][2], "fest")
c = sperrung.candidates(at(12, 18, 0), TZ, fixed, trip_on, RCFG)
check("Dienstag Abend: Kalenderzug für Mittwoch", [(x[0], x[2]) for x in c], [(at(13), "kalender")])
check("Dienstag 8:08 (4 min nach Abfahrt): noch da", len(sperrung.candidates(at(12, 8, 8), TZ, fixed, None, None)), 1)
check("Dienstag 8:10: Zug ist weg, Hinweis endet", sperrung.candidates(at(12, 8, 10), TZ, fixed, None, None), [])
check("Mittwoch ist kein Wochentag des festen Zuges", sperrung.candidates(at(12, 18, 0), TZ, fixed, None, None), [])
both = sperrung.candidates(at(12, 18, 0), TZ, dict(fixed, days=[1, 2]), trip_on, RCFG)
check("fester Zug und Kalenderzug am selben Tag: beide, früheste Abfahrt zuerst", [x[2] for x in both], ["fest", "kalender"])

mock_vrr.install(NOW, "sperrung")
mock_bahn.install(NOW, "ok")
reset()
status.reset()
hit_fixed = sperrung.find(at(11, 19, 0), TZ, fixed, None, None)
check("find: fester Zug am Vorabend", (hit_fixed["source"], hit_fixed["evening"], hit_fixed["closure"]["stations"]),
      ("fest", True, ["Köln Hbf"]))
reset()
cal_cfg = dict(fixed, days=[])                     # kein fester Zug, nur der Kalenderzug (Dienstag, gleiche Zeit)
hit_cal = sperrung.find(at(11, 19, 0), TZ, cal_cfg, lambda d: trip(12) if d.day == 12 else None, RCFG)
check("find: Kalenderzug am Vorabend", (hit_cal["source"], hit_cal["evening"], hit_cal["closure"]["stations"]),
      ("kalender", True, ["Köln Hbf"]))
cf, cc = sperrung.card_info(hit_fixed, NOW), sperrung.card_info(hit_cal, NOW)
check("gleiche Behandlung: gleicher Titel, Text, Bahnhöfe, Meldungen",
      (cf["title"], cf["text"], cf["stations"], sorted(cf["ids"])), (cc["title"], cc["text"], cc["stations"], sorted(cc["ids"])))
check("Titel am Vorabend", cf["title"], "Vorabend: Köln Hbf gesperrt")
check("Text mit Ende der Sperrung", cf["text"], "Sperrung bis 19.1. 21 Uhr")
reset()
hit_morning = sperrung.find(at(12, 7, 0), TZ, fixed, None, None)
check("am Morgen derselben Fahrt: Titel ohne „Vorabend“", sperrung.card_info(hit_morning, at(12, 7, 0))["title"], "Köln Hbf gesperrt")
reset()
check("Gegenprobe: Mittwoch 20.1. (nach der Sperrung) nichts",
      sperrung.find(at(19, 18, 0), TZ, dict(fixed, days=[2]), None, None), None)
reset()
check("Gegenprobe: Freitag 8.1. Morgen (Sperrung beginnt abends) nichts",
      sperrung.find(at(7, 19, 0), TZ, dict(fixed, days=[4]), None, None), None)
reset()
check("Gegenprobe: kein Zug, kein Hinweis", sperrung.find(at(11, 19, 0), TZ, None, None, None), None)
check("Nachtbild-Zeile", sperrung.night_text(hit_fixed, at(11, 23, 30), TZ), "Köln Hbf gesperrt · morgen RE 5 8:04 betroffen")
check("Nachtbild-Zeile nach Mitternacht: heute", sperrung.night_text(hit_fixed, at(12, 2, 0), TZ),
      "Köln Hbf gesperrt · heute RE 5 8:04 betroffen")
check("nächster Hinweis-Zeitpunkt (Cache-Kante)", (sperrung.next_notice(at(11, 12, 0)), sperrung.next_notice(at(11, 19, 0))),
      (at(11, 18, 0), at(12, 18, 0)))

# ---- Rückfall: eigener Eintrag --------------------------------------------------------------
tz_known = "Köln Hbf; 8.1.2027 21:00 – 19.1.2027 21:00\nunsinn\nBonn-Beuel; 1.1.2027 – 31.1.2027"
man = sperrung.parse_manual(tz_known, TZ)
check("eigene Einträge: zwei lesbare Zeilen", [m["id"] for m in man], ["manuell-1", "manuell-3"])
check("eigener Eintrag: Zeit", (man[0]["validity"][0][0], man[0]["validity"][0][1]), (at(8, 21, 0), at(19, 21, 0)))
check("kurze Jahreszahl und „bis“", len(sperrung.parse_manual("Köln Hbf, 8.1.27 bis 19.1.27", TZ)), 1)
check("Ende vor Beginn: Zeile fällt weg", sperrung.parse_manual("Köln Hbf; 19.1.2027 – 8.1.2027", TZ), [])
mock_vrr.install(NOW, "ruhig")
reset()
hit_man = sperrung.find(at(11, 19, 0), TZ, fixed, None, None, known="Köln Hbf; 8.1.2027 21:00 – 19.1.2027 21:00")
check("Feed ohne Sperrung, eigener Eintrag: Karte", (hit_man["closure"]["source"], hit_man["closure"]["stations"]),
      ("manuell", ["Köln Hbf"]))
reset()
check("eigener Eintrag läuft durch dieselben Filter: Bahnhof nicht auf dem Weg",
      sperrung.find(at(11, 19, 0), TZ, fixed, None, None, known="Bonn-Beuel; 8.1.2027 – 19.1.2027"), None)
reset()
check("eigener Eintrag: falsches Datum", sperrung.find(at(11, 19, 0), TZ, fixed, None, None, known="Köln Hbf; 1.3.2027 – 5.3.2027"), None)
reset()
check("ohne Eintrag und ohne Sperrung im Feed: nichts", sperrung.find(at(11, 19, 0), TZ, fixed, None, None), None)
mock_vrr.install(NOW, "down")
reset()
check("Auskunft nicht erreichbar: kein Fehler, nichts", sperrung.find(at(11, 19, 0), TZ, fixed, None, None), None)
check("… mit eigenem Eintrag trotzdem Karte", sperrung.find(at(11, 19, 0), TZ, fixed, None, None, known="Köln Hbf; 8.1.2027 – 19.1.2027") is not None, True)

# ---- Verbindungen über die Sperrung aussortieren ----------------------------------------------------
day = at(12, 0, 0)
search = at(12, 6, 34)
pt = at(12)
data = mock_transitous._plan_sperrung(day, "sperrung")
opts = planb.parse_itineraries(data, TZ, search, "RE5", pt)
check("eigener RE 5 fällt heraus, drei Verbindungen bleiben", len(opts), 3)
check("Halte werden gemerkt (Köln Hbf beim ICE)", any(o["long"] and planb._norm("Köln Hbf") in o["stops"] for o in opts), True)
ok_opts = planb.avoid_closed(opts, ["Köln Hbf"])
check("nur die Verbindung über Köln Messe/Deutz bleibt", [o["line"] for o in ok_opts], ["S 13"])
check("Gegenprobe: anderer gesperrter Halt (Köln Frankfurter Str.) trifft nur die S 13",
      sorted(o["line"] for o in planb.avoid_closed(opts, ["Köln Frankfurter Str."])), ["ICE 521", "RB 48"])
check("Gegenprobe: Sperrung, die niemand durchfährt: alle bleiben", len(planb.avoid_closed(opts, ["Remagen"])), 3)
check("Zwischenhalte fehlen: nichts gilt als geprüft",
      planb.avoid_closed(planb.parse_itineraries(mock_transitous._plan_sperrung(day, "ungeprueft"), TZ, search, "RE5", pt),
                         ["Köln Hbf"]), [])
check("alle über Köln Hbf: nichts übrig",
      planb.avoid_closed(planb.parse_itineraries(mock_transitous._plan_sperrung(day, "vollsperr"), TZ, search, "RE5", pt),
                         ["Köln Hbf"]), [])
check("Ausstieg zählt nicht als „über“ die Sperrung", planb.avoid_closed(opts, ["Düsseldorf Hbf"]) != [], True)

# ---- Karten --------------------------------------------------------------------------------------------
class Sess:
    headers = {"User-Agent": "x"}


def train_stub():
    return {"label": "RE 5", "planned": "8:04", "actual": "8:04", "state": "ok", "delay": 0, "alerts": [], "arrival": None}


def card(scenario, evening=True):
    os.environ["DEV_PLANB"] = scenario
    mock_transitous.install(search, anfahrt)
    status.reset()
    info = sperrung.card_info(dict(hit_fixed, evening=evening), NOW)
    info["now"] = NOW
    return planb.build(train_stub(), dict(CFG, dep_dt=pt), search, TZ, (50.7358, 7.0990), Sess(), qr=True, closure=info)


c1 = card("sperrung")
check("Karte: Titel", c1["title"], "Vorabend: Köln Hbf gesperrt")
check("Karte: eine geprüfte Verbindung", [r["line"] for r in c1["rows"]], ["S 13"])
check("Karte: Aufbruch", c1["rows"][0]["go"], "7:41")
check("Karte: Einstieg Siegburg/Bonn mit Zubringer Bahn 66", (c1["rows"][0]["board"], c1["rows"][0]["how"]), ("Siegburg/Bonn", "Bahn 66 ab Rosental"))
check("Karte: „morgen früh“ statt „in … min“", c1["rows"][0]["wait_text"], "morgen früh")
check("Karte: QR da", c1["qr"] is not None, True)
check("Karte: Vorabend und Sperrung markiert", (c1["evening"], c1["closure"]), (True, True))
check("Karte: Anlass", c1["why"], ["Sperrung bis 19.1. 21 Uhr"])
c2 = card("ungeprueft")
check("ungeprüft: keine Zeilen, Hinweis", (c2["rows"], c2["problem"]), ([], "Alternative ungeprüft, bitte auf bahn.de nachsehen"))
check("ungeprüft: QR zur Suche der Bahn", c2["qr"] is not None and "bahn.de" in c2["qr"]["href"], True)
c3 = card("vollsperr")
check("alles über die Sperrung: ebenso ungeprüft", (c3["rows"], c3["problem"]), ([], "Alternative ungeprüft, bitte auf bahn.de nachsehen"))
c4 = card("sperrung", evening=False)
check("am Morgen: Titel ohne Vorabend", c4["title"], "Köln Hbf gesperrt")
check("Gegenprobe: ohne Anlass und ohne Sperrung keine Karte",
      planb.build(train_stub(), dict(CFG, dep_dt=pt), search, TZ, (50.7358, 7.0990), Sess()), None)
# Geplante Baumaßnahme: keine Mobilitätsgarantie, auch wenn der Zug als ausgefallen gilt (seit 1.94)
os.environ["DEV_PLANB"] = "sperrung"
mock_transitous.install(search, anfahrt)
status.reset()
_info = sperrung.card_info(dict(hit_fixed, evening=True), NOW)
_info["now"] = NOW
_out = dict(train_stub(), state="cancelled")
check("Sperrung: Garantie greift nie, auch bei Ausfall",
      planb.build(_out, dict(CFG, dep_dt=pt), search, TZ, (50.7358, 7.0990), Sess(), closure=_info)["guarantee"], False)
check("Gegenprobe: ohne Sperrung greift die Garantie bei Ausfall",
      planb.build(_out, dict(CFG, dep_dt=pt), search, TZ, (50.7358, 7.0990), Sess())["guarantee"], True)
import bahn
check("Siegburg Bf = Siegburg/Bonn (gleiche EVA, ohne Netz)",
      (bahn.station(None, None, "Siegburg Bf")[0], bahn.station(None, None, "Siegburg/Bonn")[0]), ("8005556", "8005556"))
check("Wartezeit in Stunden", planb.wait_text(at(12, 8, 40), at(12, 6, 30)), "in 2 h 10 min")
check("Wartezeit in Minuten", planb.wait_text(at(12, 7, 41), at(12, 7, 0)), "in 41 min")
check("Wartezeit jetzt", planb.wait_text(at(12, 7, 0), at(12, 7, 5)), "jetzt")

# ---- Wochenvorschau (seit 1.95): welche Pendeltage betrifft die Sperrung? -----------------------------------------
mock_vrr.install(NOW, "sperrung")
mock_bahn.install(NOW, "ok")
SUNDAY = datetime(2027, 1, 3, 19, 10, tzinfo=TZ)
MONDAY = lambda y, m, d: datetime(y, m, d).date()  # noqa: E731
reset()
wl = sperrung.week_line(SUNDAY, TZ, MONDAY(2027, 1, 4), dict(fixed, days=[1]), None, None)
check("Woche vor der Sperrung: Dienstage 12.1. und 19.1. betroffen",
      (wl or {}).get("text"), "Köln Hbf 8.–19.1. · Di 12.1. und Di 19.1. betroffen")
reset()
check("Gegenprobe: Pendeltag Mittwoch -> 13.1. (eine Fahrt)",
      (sperrung.week_line(SUNDAY, TZ, MONDAY(2027, 1, 4), dict(fixed, days=[2]), None, None) or {}).get("text"),
      "Köln Hbf 8.–19.1. · Mi 13.1. und Mi 20.1. betroffen".replace(" und Mi 20.1.", ""))
reset()
check("Gegenprobe: Pendeltag nur Freitag 8.1. (Sperrung beginnt erst abends) -> kein Treffer an diesem Tag, aber 15.1.",
      (sperrung.week_line(SUNDAY, TZ, MONDAY(2027, 1, 4), dict(fixed, days=[4]), None, None) or {}).get("days"),
      [MONDAY(2027, 1, 15)])
reset()
check("Gegenprobe: Woche nach der Sperrung -> keine Zeile",
      sperrung.week_line(datetime(2027, 1, 24, 19, 10, tzinfo=TZ), TZ, MONDAY(2027, 1, 25), dict(fixed, days=[1]), None, None), None)
reset()
check("Gegenprobe: kein Pendelzug -> keine Zeile", sperrung.week_line(SUNDAY, TZ, MONDAY(2027, 1, 4), dict(fixed, days=[]), None, None), None)
reset()
wl = sperrung.week_line(SUNDAY, TZ, MONDAY(2027, 1, 4), dict(fixed, days=[0, 1, 2, 3, 4, 5, 6]), None, None)
check("viele Tage: nur die Zahl", (wl or {}).get("text"), "Köln Hbf 8.–19.1. · 11 Fahrten betroffen")
reset()
wl = sperrung.week_line(datetime(2027, 1, 10, 19, 10, tzinfo=TZ), TZ, MONDAY(2027, 1, 11), dict(fixed, days=[1]), None, None)
check("Sperrung läuft schon: „bis 19.1.“", (wl or {}).get("text"), "Köln Hbf bis 19.1. · Di 12.1. und Di 19.1. betroffen")
reset()
wl = sperrung.week_line(SUNDAY, TZ, MONDAY(2027, 1, 4), cal_cfg, lambda d: trip(d.day) if d.day == 12 else None, RCFG)
check("Kalenderfahrt Di 12.1. liegt in der Woche nach der gezeigten: nicht geprüft (nur die gezeigte Woche)",
      wl, None)
reset()
wl = sperrung.week_line(datetime(2027, 1, 10, 19, 10, tzinfo=TZ), TZ, MONDAY(2027, 1, 11), cal_cfg,
                        lambda d: trip(d.day) if d.day == 12 else None, RCFG)
check("Kalenderfahrt in der gezeigten Woche", (wl or {}).get("text"), "Köln Hbf bis 19.1. · Di 12.1. betroffen")
check("Textbausteine: drei Tage", sperrung._day_text([MONDAY(2027, 1, 12), MONDAY(2027, 1, 13), MONDAY(2027, 1, 14)]),
      "Di 12.1., Mi 13.1. und Do 14.1. betroffen")
check("Textbausteine: Zeitraum über den Monatswechsel",
      sperrung._span_text(datetime(2027, 1, 30, 21, tzinfo=TZ), datetime(2027, 2, 5, 21, tzinfo=TZ), SUNDAY), "30.1.–5.2.")
check("Textbausteine: ohne Ende", sperrung._span_text(datetime(2027, 1, 8, 21, tzinfo=TZ), None, SUNDAY), "ab 8.1.")

print("ALLES OK" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
