"""Zugbilanz (seit 1.112) ohne Rendern: Aufzeichnen, Überschreiben, Auswertung. python dev/test_zugbilanz.py"""
import json, os, sys, tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tagesdashboard"))
import zugbilanz as z  # noqa: E402

tz = ZoneInfo("Europe/Berlin")
fails = []
def check(name, ok):
    print(("ok   " if ok else "FEHLT"), name)
    if not ok: fails.append(name)

d = tempfile.mkdtemp(); p = os.path.join(d, z.FILE)
cfg = {"cat": "RE", "num": "5"}
def run(day, hm, dep, arr, state="late", alerts=None, closure=False, lage=None, minutes=0):
    h, m = map(int, hm.split(":"))
    plan = datetime(*day, h, m, tzinfo=tz)
    now = plan - timedelta(minutes=minutes)
    train = {"state": state, "delay": dep, "arrival": {"delay": arr, "cancelled": False}, "alerts": alerts or []}
    return z.record(p, cfg, plan, now, train, lage=lage, closure=closure), plan

# Dienstage 24.11. ... : 8 Dienstage, davon 3 spät, 1 Ausfall
verspaetung = [0, 0, 12, 0, 7, 0, 0, 3]
for i, v in enumerate(verspaetung):
    day = (2026, 10, 6) if False else None
base = datetime(2026, 10, 27)
for i, v in enumerate(verspaetung):
    dt = base + timedelta(weeks=i)
    run((dt.year, dt.month, dt.day), "7:52", v, v + (2 if v else 0))
dt = base + timedelta(weeks=8)
ok, plan = run((dt.year, dt.month, dt.day), "7:52", 0, 0, state="cancelled")
check("Aufzeichnen schreibt", ok and os.path.exists(p))
data = json.load(open(p)); check("8+1 Einträge", len(data) == 9)

# Mehrere Läufe am selben Tag: ein Eintrag, Höchstwert bleibt, letzter Stand überschreibt
ok, plan2 = run((2026, 12, 29), "7:52", 4, 4, minutes=20, alerts=[{"kind": "reason", "text": "Reparatur an einem Signal"}])
run((2026, 12, 29), "7:52", 9, 11, minutes=5)
run((2026, 12, 29), "7:52", 6, 8, minutes=-10, state="gone")
e = json.load(open(p))["2026-12-29 RE5 07:52"]
check("ein Eintrag je Fahrt, 3 Läufe", e["runs"] == 3)
check("Höchstwerte bleiben", e["dep_max"] == 9 and e["arr_max"] == 11)
check("letzter Stand überschreibt", e["dep"] == 6 and e["arr"] == 8 and e["gone"])
check("Grund bleibt erhalten", e["why"] == ["Reparatur an einem Signal"])
check("Wochentag Dienstag", e["wd"] == 1)

# Auswertung: 9 Dienstage vor dem 29.12.: letzte 8 → davon spät (>=5 an Start oder Ausstieg): 12, 7, 3+2=5, Ausfall
s = z.stats(p, cfg, plan2, datetime(2026, 12, 29).date())
check("stats: 8 Tage", s and s["n"] == 8)
check("stats: 4 von 8 zu spät (12, 7, 5, Ausfall)", s and s["late"] == 4 and s["cancelled"] == 1)
check("stats: heute zählt nicht mit", s and s["n"] == 8)

# Sperrtage und anderer Wochentag zählen nicht; zu wenig Daten → None
p2 = os.path.join(d, "b.json")
z_old = p; p = p2
for i in range(4):
    dt = base + timedelta(weeks=i); run((dt.year, dt.month, dt.day), "7:52", 10, 10)
check("weniger als 5 Tage → None", z.stats(p, cfg, plan2, datetime(2026, 12, 29).date()) is None)
dt = base + timedelta(weeks=4); run((dt.year, dt.month, dt.day), "7:52", 10, 10, closure=True)
check("Sperrtag zählt nicht", z.stats(p, cfg, plan2, datetime(2026, 12, 29).date()) is None)
dt = base + timedelta(weeks=5); run((dt.year, dt.month, dt.day), "7:52", 10, 10)
check("5 Tage reichen", (z.stats(p, cfg, plan2, datetime(2026, 12, 29).date()) or {}).get("n") == 5)
p = z_old

# Anzeigetext (Variante C)
check("Text: Di oft spät · meist +N", z.note(s) == "Di oft spät · meist +9 min")
check("Text: nichts bei 2 von 8", z.note({"late": 2, "wd": 1, "late_median": 9}) is None and z.note(None) is None)
check("Text: nur Ausfälle", z.note({"late": 3, "wd": 4, "late_median": None}) == "Fr oft ausgefallen")

# Robustheit
check("ohne Pfad: False", z.record(None, cfg, plan2, plan2, {"state": "ok"}) is False)
check("unbekannter Zug: nichts", z.record(p, cfg, plan2, plan2, {"state": "unknown"}) is False)
check("kaputte Datei überlebt", (open(p, "w").write("{{{") or True) and z.record(p, cfg, plan2, plan2, {"state": "ok", "delay": 0}))
check("kaputter Zug wirft nie", z.record(p, cfg, plan2, plan2, {"state": "ok", "delay": "x"}) is False)
old = datetime(2025, 1, 7, 7, 52, tzinfo=tz)
z.record(p, cfg, old, old, {"state": "ok", "delay": 0})
z.record(p, cfg, plan2, plan2, {"state": "ok", "delay": 0})
check("altes (>400 Tage) fällt weg", "2025-01-07 RE5 07:52" not in json.load(open(p)))
# Linienaufzeichnung
pl = os.path.join(d, z.LINE_FILE)
t0 = datetime(2026, 12, 29, 7, 40, tzinfo=tz)
obs = [{"planned": t0, "delay": 12, "cancelled": False, "line": "RE5", "long": False, "known": True},
       {"planned": t0 + timedelta(minutes=30), "delay": 0, "cancelled": False, "line": "RB48", "long": False, "known": False},
       {"planned": t0 + timedelta(minutes=50), "delay": 3, "cancelled": True, "line": "IC", "long": True, "known": True}]
check("Linie schreibt", z.record_line(pl, obs, t0))
ld = json.load(open(pl))
check("nur Züge mit bekannter Ist-Zeit", len(ld) == 2 and "2026-12-29 07:40 RE5" in ld)
check("Ausfall und Fernverkehr gemerkt", ld["2026-12-29 08:30 IC"]["c"] and ld["2026-12-29 08:30 IC"]["fern"])
obs[0]["delay"] = 4
check("unverändert: nichts geschrieben", z.record_line(pl, obs[2:], t0) is False)
z.record_line(pl, obs, t0)
check("Höchstwert bleibt, aktueller Wert gilt", json.load(open(pl))["2026-12-29 07:40 RE5"]["d"] == 4 and json.load(open(pl))["2026-12-29 07:40 RE5"]["dmax"] == 12)
check("Linie ohne Pfad/leer: False", z.record_line(None, obs, t0) is False and z.record_line(pl, [], t0) is False)
check("Linie wirft nie", z.record_line(pl, [{"known": True}], t0) is False)

# ---- Mitschreiben außerhalb des Zugfensters (seit 1.120) ----
import time as _t
cfg_bg = {"cat": "RE", "num": "5", "days": [1]}   # Dienstag
plan_bg = datetime(2026, 12, 29, 7, 52, tzinfo=tz)
def faellig(now): return z.hintergrund_faellig(cfg_bg, plan_bg, now)
check("BG: 3 h vorher fällig", faellig(plan_bg - timedelta(hours=3)))
check("BG: 5 h vorher nicht", not faellig(plan_bg - timedelta(hours=5)))
check("BG: 1 h nach Abfahrt fällig", faellig(plan_bg + timedelta(hours=1)))
check("BG: 3 h nach Abfahrt nicht", not faellig(plan_bg + timedelta(hours=3)))
check("BG: falscher Wochentag nicht", not z.hintergrund_faellig({"cat": "RE", "num": "5", "days": [0]}, plan_bg, plan_bg - timedelta(hours=1)))
pb = os.path.join(d, "bg.json")
z._bg_last[0] = None
n1 = plan_bg - timedelta(hours=2)
zug = {"state": "slight", "delay": 6, "arrival": {"delay": 8, "cancelled": False},
       "alerts": [{"kind": "reason", "level": "info", "text": "Reparatur an einem Signal"}]}
check("BG: startet", z.starten(pb, cfg_bg, plan_bg, n1, lambda: zug))
for _ in range(50):
    if z._bg_lock.acquire(blocking=False): z._bg_lock.release(); break
    _t.sleep(0.05)
_t.sleep(0.1)
e = json.load(open(pb))["2026-12-29 RE5 07:52"]
check("BG: Eintrag mit bg, verlauf, why_log", e["bg"] == 1 and e["verlauf"] == [["05:52", 6, 8]] and e["why_log"][0]["text"] == "Reparatur an einem Signal" and e["why_log"][0]["arr"] == 8)
check("BG: Takt 10 min (zu früh: nein)", not z.starten(pb, cfg_bg, plan_bg, n1 + timedelta(minutes=5), lambda: zug))
check("BG: nach 10 min wieder", z.starten(pb, cfg_bg, plan_bg, n1 + timedelta(minutes=11), lambda: dict(zug, delay=9, alerts=zug["alerts"] + [{"kind": "acute", "level": "info", "text": "Strecke gesperrt"}])))
_t.sleep(0.3)
e = json.load(open(pb))["2026-12-29 RE5 07:52"]
check("BG: Verlauf wächst, zweite Ursache gemerkt, erste nicht doppelt", len(e["verlauf"]) == 2 and [w["text"] for w in e["why_log"]] == ["Reparatur an einem Signal", "Strecke gesperrt"] and e["dep_max"] == 9)
check("BG: abgefahrener Zug überschreibt nichts", z.record(pb, cfg_bg, plan_bg, plan_bg + timedelta(hours=1), {"state": "gone", "delay": 0}, hintergrund=True) is False)
z._bg_last[0] = None
check("BG: Ladefehler wirft nie", z.starten(pb, cfg_bg, plan_bg, n1, lambda: 1 / 0) in (True, False))
_t.sleep(0.2)
check("BG: Sperre wird nach Fehler frei", z._bg_lock.acquire(blocking=False) and (z._bg_lock.release() or True))
check("BG: ohne Pfad nichts", z.starten(None, cfg_bg, plan_bg, n1, lambda: zug) is False)

# ---- ganzer Tag, alle Züge, mit Ursachen (seit 1.120) ----
import streckenlage as sl  # noqa: E402
ur = sl.causes_of([{"t": "d", "c": "34", "pr": "2"}, {"t": "d", "c": "34", "pr": "2"}, {"t": "h", "ext": "<b>Streckensperrung</b> zwischen  A und B", "pr": "1"},
                   {"t": "d", "c": "43", "pr": "4"}, {"t": "f", "c": "9"}, {"t": "q", "c": "85", "del": "1"}, {"t": "d", "c": "99", "pr": "2"}])
check("Ursachen: Code→Text, doppelt/erledigt/gelöscht/Qualität f weg", [(u["k"], u["text"]) for u in ur] == [("d", "Defekt an einem Signal"), ("h", "Streckensperrung zwischen A und B"), ("d", "Verzögerungen im Betriebsablauf")])
xml_plan = ('<timetable><s id="1-A-1"><tl c="RE" n="10418"/><dp pt="2612290800" pp="2" l="5" ppth="Bonn Hbf|Köln Hbf|Düsseldorf Hbf"/></s>'
            '<s id="2-B-1"><tl c="RB" n="12345"/><dp pt="2612290830" l="48" ppth="Bonn Hbf|Köln Hbf|Düsseldorf Hbf"/></s></timetable>')
xml_chg = ('<timetable><s id="1-A-1"><dp ct="2612290812"><m id="m1" t="d" c="34" pr="2"/></dp></s>'
           '<s id="2-B-1"><dp ct="2612290830"/></s></timetable>')
t_plan = datetime(2026, 12, 29, 8, 0, tzinfo=tz)
obs_i = sl.observations_iris([xml_plan], xml_chg, t_plan, "Düsseldorf Hbf", t_plan, tz)
byl = {o["line"]: o for o in obs_i}
check("IRIS: Ursache am verspäteten Zug, keine am pünktlichen", byl["5"]["causes"] == [{"k": "d", "c": "34", "text": "Defekt an einem Signal"}] and byl["48"]["causes"] == [])
pt = os.path.join(d, "tag_linie.json")
obs_i[0]["cat"] = "RE"
t1 = t_plan + timedelta(minutes=2)
check("Linie: schreibt mit Ursache", z.record_line(pt, obs_i, t1))
ld = json.load(open(pt))
k5 = [k for k in ld if k.endswith(" RE5")][0]
check("Linie: why mit Uhrzeit, Art, Code, Text, Verspätung", ld[k5]["why"] == [{"t": "08:02", "k": "d", "c": "34", "text": "Defekt an einem Signal", "d": 12}])
check("Linie: gleiche Ursache gleicher Stand: nichts geschrieben", z.record_line(pt, obs_i, t1 + timedelta(minutes=5)) is False)
obs_i[0]["causes"] = obs_i[0]["causes"] + [{"k": "h", "c": "", "text": "Streckensperrung"}]
z.record_line(pt, obs_i, t1 + timedelta(minutes=10))
ld = json.load(open(pt))
check("Linie: neue Ursache angehängt, alte nicht doppelt", [w["text"] for w in ld[k5]["why"]] == ["Defekt an einem Signal", "Streckensperrung"])
board = {"messages": {"risCauseCodes": [{"messageID": 7, "code": 36}], "disruptions": [{"messageID": 8, "text": "Weichenstörung", "effect": "X"}]},
         "departures": [{"journeyId": "j1", "timeSchedule": "2026-12-29T08:00:00+01:00", "time": "2026-12-29T08:10:00+01:00", "timeType": "REAL",
                         "transport": {"category": "RE", "line": {"name": "RE5"}, "via": [{"evaNumber": "8000085"}]},
                         "journeyInfo": {"destination": {"evaNumber": "8000085"}}, "messages": [7, 8]}], "stopPlaces": []}
try:
    obs_o = sl.observations_openboards([board], "8000085", t_plan, t_plan, tz)
    check("OpenBoards: Ursachen aus risCauseCodes und disruptions", obs_o and {u["text"] for u in obs_o[0]["causes"]} >= {"Technische Störung am Zug"})
except Exception as exc:
    check("OpenBoards: Ursachen (%s)" % type(exc).__name__, False)
z._tag_last[0] = None
pt2 = os.path.join(d, "tag2.json")
check("Tag: 3 Uhr nicht", not z.tag_faellig(datetime(2026, 12, 29, 3, 0, tzinfo=tz)))
check("Tag: 12 Uhr fällig, startet", z.tag_starten(pt2, datetime(2026, 12, 29, 12, 0, tzinfo=tz), lambda: obs_i))
_t.sleep(0.3)
check("Tag: Datei geschrieben", os.path.exists(pt2))
check("Tag: nach 5 min nicht, nach 11 min ja", not z.tag_starten(pt2, datetime(2026, 12, 29, 12, 5, tzinfo=tz), lambda: obs_i) and z.tag_starten(pt2, datetime(2026, 12, 29, 12, 11, tzinfo=tz), lambda: obs_i))
_t.sleep(0.3)
z._tag_last[0] = None
check("Tag: Ladefehler wirft nie, Sperre frei", z.tag_starten(pt2, datetime(2026, 12, 29, 13, 0, tzinfo=tz), lambda: 1 / 0) in (True, False) and (_t.sleep(0.3) or True) and z._tag_lock.acquire(blocking=False) and (z._tag_lock.release() or True))
print("\n%d Fehler" % len(fails)); sys.exit(1 if fails else 0)
