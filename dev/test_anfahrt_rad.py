"""Anfahrt: einstellbare Höchstdauer für Radwege (tripBikeMax, tagesdashboard/anfahrt.py, seit 1.92) ohne Netz.

  python dev/test_anfahrt_rad.py            # prüft tagesdashboard/
  python dev/test_anfahrt_rad.py <Ordner>   # Gegenprobe gegen einen älteren Stand

Anlass: Bei gutem Wetter schlug die Anfahrt das Rad vor, auch wenn der Weg Stunden dauert. Jetzt gilt: Ist ein
noch ausstehender Weg der Kette länger als die Grenze (Standard 30 min, 0 = keine Grenze), fahren Bus und Bahn –
für die ganze Kette, wie bei Regen. Geprüft werden: Standard und Einstellung, genau auf der Grenze (bleibt Rad), knapp
darüber, 0 = aus, ein langer zweiter Weg macht die ganze Kette zu ÖPNV, schon zurückliegende lange Wege zählen nicht,
Grund in der Karte (kurz, mit Dauer in Stunden), Wetter geht vor (Regentext bleibt).
"""
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
TD = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "tagesdashboard"
sys.path.insert(0, str(TD))

import requests  # noqa: E402

import anfahrt  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
HOME = (50.7374, 7.0982)
fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("ok   " if ok else "FEHLER ") + name + ("" if ok else f": {got!r} statt {want!r}"))


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


NOW = datetime(2026, 12, 14, 8, 30, tzinfo=TZ)
ORTE = {"a": (50.7500, 7.1000), "b": (50.7600, 7.1200)}
RADZEIT = {}   # Zielname -> Minuten (Antwort der Radroute)


def fake(session, path, params):
    if path.endswith("/geocode"):
        pos = ORTE[params["text"].strip().lower()]
        return [{"lat": pos[0], "lon": pos[1]}]
    to = tuple(float(x) for x in params["toPlace"].split(","))
    name = next((k for k, v in ORTE.items() if abs(v[0] - to[0]) < 1e-4 and abs(v[1] - to[1]) < 1e-4), "zuhause")
    arrive = datetime.fromisoformat(params["time"].replace("Z", "+00:00"))
    if params.get("directModes") == "BIKE":
        return {"direct": [{"duration": RADZEIT.get(name, 10) * 60, "legs": [{"mode": "BIKE"}]}], "itineraries": []}
    start = arrive - timedelta(minutes=25)
    return {"itineraries": [{"startTime": iso(start), "endTime": iso(arrive - timedelta(minutes=1)), "transfers": 0,
                             "legs": [{"mode": "BUS", "routeShortName": "603", "startTime": iso(start + timedelta(minutes=3)),
                                       "from": {"name": "Bonn, Rosental"}}]}], "direct": []}


def termin(ort, hh, mm=0, tag=14):
    start = datetime(2026, 12, tag, hh, mm, tzinfo=TZ)
    return {"title": f"Termin {ort}", "location": ort, "start": start, "end": start + timedelta(minutes=45), "all_day": False}


def config(**settings):
    opt = lambda k: {"tripEnabled": "true", **settings}.get(k, "")  # noqa: E731
    return anfahrt.read_config(opt, lambda k: opt(k) == "true", *HOME)


def lauf(events, rad, trocken=True, **settings):
    anfahrt._GEO.clear()
    anfahrt._TRANSIT.clear()
    anfahrt._BIKE.clear()
    RADZEIT.clear()
    RADZEIT.update(rad)
    anfahrt._get = fake
    orig = anfahrt.bike_problem
    anfahrt.bike_problem = (lambda *a, **k: None) if trocken else (lambda *a, **k: {"kind": "regen", "text": "Regen ab 9 Uhr", "dt": NOW})
    try:
        return anfahrt.plan(events, [], NOW, TZ, config(**settings), session=requests.Session())
    finally:
        anfahrt.bike_problem = orig


def wie(out, ev):
    z = out["by_event"].get(id(ev)) or ""
    return "Rad" if z.endswith("Rad") else ("ÖPNV" if "Bus 603" in z else z)


# ---------------------------------------------------------------- Einstellung
check("Standard der Höchstdauer: 30 Minuten", config().get("bike_max"), 30)
check("Einstellung gelesen", config(tripBikeMax="45").get("bike_max"), 45)
check("0 = keine Grenze", config(tripBikeMax="0").get("bike_max"), 0)
check("Unsinn fällt auf den Standard zurück", config(tripBikeMax="viel").get("bike_max"), 30)
dt = getattr(anfahrt, "duration_text", lambda m: None)
check("Dauertext unter 2 Stunden", dt(95), "95 min")
check("Dauertext in Stunden", dt(310), "5 h 10 min")
check("Dauertext volle Stunden", dt(180), "3 h")

# ---------------------------------------------------------------- Entscheidung
e = termin("a", 10)
check("kurzer Weg (20 min): Rad", wie(lauf([e], {"a": 20}), e), "Rad")
check("genau 30 min: noch Rad", wie(lauf([e], {"a": 30}), e), "Rad")
class Sammler(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.zeilen = []

    def emit(self, rec):
        self.zeilen.append(rec.getMessage())


sammler = Sammler()
logging.getLogger(anfahrt.__name__).addHandler(sammler)
logging.getLogger(anfahrt.__name__).setLevel(logging.INFO)
out = lauf([e], {"a": 31})
check("31 min: Bus und Bahn", wie(out, e), "ÖPNV")
check("Grund steht im Log", any("Radweg 31 min, Grenze 30" in z for z in sammler.zeilen), True)
check("Grund steht nicht in der Karte", out["card"] and "zu weit" not in out["card"]["why"] and "Rad 31" not in out["card"]["why"], True)
sammler.zeilen.clear()
out = lauf([e], {"a": 300})
check("5 Stunden: Bus und Bahn, Log mit Stunden", any("Radweg 5 h, Grenze 30" in z for z in sammler.zeilen), True)
check("mit tripBikeMax=0 bleibt das Rad auch bei 5 Stunden (wie bisher)", wie(lauf([e], {"a": 300}, tripBikeMax="0"), e), "Rad")
check("mit tripBikeMax=60 sind 45 min in Ordnung", wie(lauf([e], {"a": 45}, tripBikeMax="60"), e), "Rad")

# ---------------------------------------------------------------- Kette
e1, e2 = termin("a", 10), termin("b", 11, 30)
out = lauf([e1, e2], {"a": 20, "b": 70})
check("Kette: langer zweiter Weg -> beide Wege mit Bus und Bahn", (wie(out, e1), wie(out, e2)), ("ÖPNV", "ÖPNV"))
out = lauf([e1, e2], {"a": 20, "b": 25})
check("Kette: beide Wege kurz -> beide mit dem Rad", (wie(out, e1), wie(out, e2)), ("Rad", "Rad"))

# ---------------------------------------------------------------- Zurückliegendes und Wetter
vorbei = termin("a", 7, 0)   # Ankunft 6:55, vor NOW: Weg liegt hinter einem, auch wenn er lang war
spaeter = termin("b", 9, 30)
frueh = lauf([vorbei, spaeter], {"a": 300, "b": 20})
check("zurückliegender langer Weg zählt nicht (nächster Weg: Rad)", wie(frueh, spaeter), "Rad")
out = lauf([e], {"a": 300}, trocken=False)
check("Regen und zu weit: der Wettergrund bleibt in der Karte", out["card"] and "Regen ab 9 Uhr" in out["card"]["why"], True)

print("ALLE TESTS OK" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
