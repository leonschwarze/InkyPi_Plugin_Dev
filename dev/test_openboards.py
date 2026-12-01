"""OpenBoards-Stufe der Zugkarte ohne Rendern (seit 1.61): python dev/test_openboards.py"""
import os, sys
from datetime import datetime, time
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tagesdashboard"))
sys.path.insert(0, os.path.join(ROOT, "dev"))
import requests
import bahn, mock_openboards

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 1, 7, 20, tzinfo=TZ)
CFG = {"station": "Bonn Hbf", "cat": "RE", "num": "5", "label": "RE 5", "dep": time(7, 42), "start": time(6, 0),
       "end": time(9, 0), "days": [0, 1, 2, 3, 4], "target": "Düsseldorf Hbf", "alerts": True, "route": False}
fails = []


def check(name, cond, info=""):
    print(("ok   " if cond else "FEHL ") + name, "" if cond else info)
    if not cond:
        fails.append(name)


def run(scn, keys=True, now=NOW):
    orig = requests.Session.post
    try:
        mock_openboards.install(now, scn)
        return bahn.load(CFG, now, TZ, "cid" if keys else None, "key" if keys else None)
    finally:
        requests.Session.post = orig


r = run("ok")
check("pünktlich", r["state"] == "ok" and r["planned"] == "7:42" and r["dest"] == "Koblenz Hbf", r)
check("Ankunft", r["arrival"] and r["arrival"]["planned"] == "8:34" and r["arrival"]["name"] == "Düsseldorf", r["arrival"])
r = run("spaet")
check("spät +12", r["state"] == "late" and r["badge"] == "+12" and r["actual"] == "7:54", r)
check("Ankunft spät", r["arrival"]["actual"] == "8:46" and r["arrival"]["delay"] == 12, r["arrival"])
check("Ursache nur bei Verspätung ohne Meldung", r["alerts"] == [], r["alerts"])
r = run("gleis")
check("Gleiswechsel", r["platform"] == "4" and r["platform_changed"] and r["planned_platform"] == "1", r)
r = run("ausfall")
check("Ausfall", r["state"] == "cancelled" and r["arrival"] is None, r)
r = run("stoerung")
texts = [a["text"] for a in r["alerts"]]
check("Störungsmeldungen", "Technische Störung am Zug" in texts and any("Signalstörung" in t for t in texts), texts)
check("rot nur bei schwerer Wirkung", all(a["level"] == "high" for a in r["alerts"] if "Signal" in a["text"]), r["alerts"])
r = run("leer")
check("nicht im Fahrplan", r["state"] == "unknown" and r["badge"] == "nicht im Fahrplan", r)
for scn in ("down", "403"):
    # OpenBoards kaputt -> Rückfall auf IRIS; ohne IRIS-Mock (kein Netz im Test) bleibt „keine Daten“, aber kein Absturz
    try:
        r = run(scn)
        check(f"{scn}: kein Absturz", r["state"] == "unknown", r)
    except Exception as exc:  # noqa
        check(f"{scn}: kein Absturz", False, repr(exc))
check("ohne Schlüssel kein OpenBoards-Aufruf", run("ok", keys=False)["state"] == "unknown")
xml = b'<timetable><s id="1-2-3"><tl c="NX" n="28526"/><dp pt="2612011804" pp="1" l="RE5" ppth="A|B"/></s></timetable>'
check("IRIS: RRX-Zug (Gattung NX, Linie RE5) wird gefunden", bahn.find_planned(xml, "RE", "5", "2612011804") is not None)
check("IRIS: andere Linie wird nicht verwechselt", bahn.find_planned(xml, "RE", "6", "2612011804") is None)
print("\nFehler:", fails or "keine")
sys.exit(1 if fails else 0)
