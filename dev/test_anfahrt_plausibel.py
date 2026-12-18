"""Anfahrt: unglaubwürdige Wegzeiten (tagesdashboard/anfahrt.py, seit 1.80) ohne Netz.

  python dev/test_anfahrt_plausibel.py            # prüft tagesdashboard/
  python dev/test_anfahrt_plausibel.py <Ordner>   # Gegenprobe gegen einen älteren Stand

Anlass: Leons Beispiel „Flemingstraße 20, 53123 Bonn“, Termin 10:00, Anzeige „Los 5:21 · Bus“ (4,5 Stunden für einen
Weg innerhalb Bonns, ohne „ca.“). Es gibt zwei Wege, auf denen das passieren kann:
  1. Die Ortssuche nimmt den ersten Treffer – und der liegt bei einer gleichnamigen Straße in einer anderen Stadt.
  2. Die ÖPNV-Auskunft liefert eine Verbindung, die viel länger dauert, als die Luftlinie hergibt.
Geprüft wird: nahe Treffer bevorzugt (nur bei Bonn/53xxx im Ort), ferne Orte ohne Bonn-Bezug bleiben, unglaubwürdige
Auskunft wird zur Schätzung („ca.“), glaubwürdige bleibt unverändert, Log nennt die Dauer.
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
NAH = (50.7600, 7.0700)        # Bonn, rund 4 km von Zuhause
HAMBURG = (53.5511, 9.9937)    # gleichnamige Straße weit weg
fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(("ok   " if ok else "FEHLER ") + name + ("" if ok else f": {got!r} statt {want!r}"))


def iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


NOW = datetime(2026, 12, 11, 4, 0, tzinfo=TZ)
TERMIN = datetime(2026, 12, 11, 10, 0, tzinfo=TZ)
cfg = anfahrt.read_config(lambda k: {"tripEnabled": "true"}.get(k, ""), lambda k: k == "tripEnabled", *HOME)


def fake(geo, plan_start_before_arrival):
    """geo: Liste der Treffer; plan_start_before_arrival: Minuten zwischen Itinerar-Start und Ankunft."""
    def get(session, path, params):
        if path.endswith("/geocode"):
            return [{"lat": a, "lon": b, "name": params["text"]} for a, b in geo]
        arrive = datetime.fromisoformat(params["time"].replace("Z", "+00:00"))
        start = arrive - timedelta(minutes=plan_start_before_arrival)
        return {"itineraries": [{"startTime": iso(start), "endTime": iso(arrive - timedelta(minutes=1)), "transfers": 0,
                                 "legs": [{"mode": "BUS", "routeShortName": "603", "startTime": iso(start + timedelta(minutes=3)),
                                           "from": {"name": "Bonn, Rosental"}}]}], "direct": []}
    return get


def reset():
    anfahrt._GEO.clear()
    anfahrt._TRANSIT.clear()
    anfahrt._BIKE.clear()


# ---------------------------------------------------------------- Ortssuche
reset()
anfahrt._get = fake([HAMBURG, NAH], 20)
check("Ort mit Bonn: nahen Treffer statt des ersten", anfahrt.resolve(None, "Flemingstraße 20, 53123 Bonn", cfg), NAH)
reset()
check("Ort mit PLZ 53xxx ohne Stadt: ebenso", anfahrt.resolve(None, "Flemingstraße 20, 53123", cfg), NAH)
reset()
anfahrt._get = fake([HAMBURG], 20)
check("Ort mit Bonn, aber nur ferner Treffer: lieber kein Ort als ein falscher (seit 1.103)", anfahrt.resolve(None, "Flemingstraße 20, 53123 Bonn", cfg), None)
reset()
anfahrt._get = fake([HAMBURG, NAH], 20)
check("Ort ohne Bonn-Bezug: erster Treffer bleibt (Düsseldorf, Hamburg …)", anfahrt.resolve(None, "Flemingstraße 20, Hamburg", cfg), HAMBURG)

# Ortsfeld mit Namen und Adresse in zwei Zeilen (Leons Termine vom 18.12.): Der Name stört die Suche, die Adresse trifft.
THUERINGEN = (50.949, 10.705)
def fake_geo(path, params):
    if params["text"].startswith("Paulstraße 5, 53111 Bonn"):
        return [{"lat": NAH[0], "lon": NAH[1]}]
    return [{"lat": THUERINGEN[0], "lon": THUERINGEN[1]}]
anfahrt._get = lambda session, path, params: fake_geo(path, params)
reset()
check("Name + Adresse: die Adresszeile wird zuerst gesucht", anfahrt.resolve(None, "Nova Mowa\nPaulstraße 5, 53111 Bonn, Deutschland", cfg), NAH)
check("search_texts: Adresse ohne Deutschland, dann alles in einer Zeile",
      anfahrt.search_texts("Nova Mowa\nPaulstraße 5, 53111 Bonn, Deutschland"),
      ["Paulstraße 5, 53111 Bonn", "Nova Mowa, Paulstraße 5, 53111 Bonn, Deutschland"])
check("search_texts: einzeiliger Text bleibt", anfahrt.search_texts("Rathaus Düsseldorf"), ["Rathaus Düsseldorf"])
reset()
anfahrt._get = lambda session, path, params: [{"lat": THUERINGEN[0], "lon": THUERINGEN[1]}]
check("Name + Adresse, alle Treffer in Thüringen: kein Ort statt 5-Stunden-Weg",
      anfahrt.resolve(None, "Nova Mowa\nPaulstraße 5, 53111 Bonn, Deutschland", cfg), None)
reset()
anfahrt._get = fake([HAMBURG, NAH], 20)
check("Ort mit Bonn ohne Zuhause-Angabe: erster Treffer", anfahrt.resolve(None, "Flemingstraße 20, Bonn", dict(cfg, home=None)), HAMBURG)

# ---------------------------------------------------------------- Auskunft
EVENT = {"title": "Termin", "location": "Flemingstraße 20, 53123 Bonn", "start": TERMIN, "end": TERMIN + timedelta(hours=1),
         "all_day": False}
RAIN = [{"time": NOW + timedelta(hours=h), "precip": 2.0, "pop": 90, "wind": 10, "temp": 6, "gust": 20, "symbol": "rain"}
        for h in range(-2, 12)]


def zeile(plan_min):
    reset()
    anfahrt._get = fake([NAH], plan_min)
    cfg_r = dict(cfg, rain_prob=0)
    # Regen erzwingen, damit ÖPNV gewählt wird
    orig = anfahrt.bike_problem
    anfahrt.bike_problem = lambda *a, **k: {"text": "Regen", "kind": "rain"}
    try:
        out = anfahrt.plan([EVENT], [], NOW, TZ, cfg_r, session=requests.Session())
    finally:
        anfahrt.bike_problem = orig
    return out["by_event"].get(id(EVENT))


class Fang(logging.Handler):
    def __init__(self):
        super().__init__(logging.INFO)
        self.lines = []

    def emit(self, rec):
        self.lines.append(rec.getMessage())


fang = Fang()
logging.getLogger(anfahrt.logger.name).addHandler(fang)
logging.getLogger(anfahrt.logger.name).setLevel(logging.INFO)

normal = zeile(30)
check("glaubwürdige Auskunft (30 min): Zeit bleibt, kein „ca.“", normal and normal.startswith("Los 9:2") and "ca." not in normal, True)
lang = zeile(279)
check("Auskunft 279 min für 4 km: wird zur Schätzung („ca.“), nicht 5:21", lang and "ca." in lang and "5:21" not in lang, True)
check("… und die Schätzung liegt bei einem Weg innerhalb Bonns (Abfahrt nach 8 Uhr)", lang and int(lang.split()[2].split(":")[0]) >= 8, True)
check("Log nennt Dauer und Luftlinie", any("279 min" in l and "Luftlinie" in l for l in fang.lines), True)

# ---------------------------------------------------------------- Weg zum Bahnhof (reise.py)
import reise  # noqa: E402

for lang_min, want in ((25, False), (279, True)):
    reset()
    reise._WEG.clear()
    anfahrt._get = fake([NAH], lang_min)
    mins, geschaetzt = reise.walk_minutes("Bonn Hbf", HOME, TERMIN, TZ, NOW, session=requests.Session())
    check(f"Weg zum Bahnhof, Auskunft {lang_min} min: {'Schätzung' if want else 'Auskunft bleibt'}", geschaetzt, want)
    check(f"… Minuten {'unter 90' if want else 'wie angefragt'}", mins < 90 if want else mins == lang_min, True)

print("ALLE TESTS OK" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
