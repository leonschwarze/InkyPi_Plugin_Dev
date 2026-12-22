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
print("\n%d Fehler" % len(fails)); sys.exit(1 if fails else 0)
