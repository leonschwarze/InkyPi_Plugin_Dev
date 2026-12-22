"""Trocken ankommen (seit 1.112) ohne Rendern: Regen-Spannen aus dem Radar, Hinweis für Rad und Bus/Bahn mit Gegenproben.
Aufruf: python dev/test_trocken.py"""
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tagesdashboard"))
import trocken  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 12, 15, 32, tzinfo=TZ)
fails = []


def check(name, cond):
    print(("ok    " if cond else "FEHLER"), name)
    if not cond:
        fails.append(name)


def t(h, m):
    return datetime(2026, 11, 12, h, m, tzinfo=TZ)


def grid(v):
    """5×5-Raster, Wert in der Mitte (0,01 mm/5 min); radar.mmh rechnet ×0,12."""
    g = [[0] * 5 for _ in range(5)]
    g[2][2] = v
    return g


def frames(wet_from, wet_to, n=25):
    """Radarbilder alle 5 min ab jetzt; nass (≈2,4 mm/h) für Zeitstempel in (wet_from, wet_to]."""
    out = []
    for i in range(n):
        ts = NOW + timedelta(minutes=5 * i)
        out.append((ts, grid(20 if wet_from < ts <= wet_to else 0)))
    return out


def ride(dep, ride_dep, arr, walk_end=3, line="Bus 603", stop="Rosental"):
    return {"depart": dep, "ride_dep": ride_dep, "arrive": arr, "walk": False, "walk_end": walk_end, "line": line,
            "stop": stop, "delay": 0, "realtime": False}


def first_ride(depart, alts):
    r = ride(depart, depart + timedelta(minutes=8), depart + timedelta(minutes=25))
    r["alts"] = alts
    return {"depart": depart, "ride": r, "approx": False, "bike_min": 12}


# --- Spannen -------------------------------------------------------------
sp = trocken.wet_spans(frames(t(15, 50), t(16, 5)), NOW)
check("Spanne: Bilder 15:52–16:02 ergeben 15:47–16:02 (Bild gilt für die 5 Minuten davor)", sp == [(t(15, 47), t(16, 2))])
check("zu wenig Radarbilder -> None", trocken.wet_spans(frames(t(15, 50), t(16, 5))[:4], NOW) is None)
check("trocken -> leere Liste", trocken.wet_spans(frames(t(0, 0), t(0, 0)), NOW) == [])
check("Minuten im Regen", trocken.wet_minutes([(t(15, 55), t(16, 3))], [(t(15, 50), t(16, 0))]) == 5)

# --- Bus/Bahn ------------------------------------------------------------
spans = trocken.wet_spans(frames(t(15, 56), t(16, 8)), NOW)
alts = [ride(t(15, 45), t(15, 53), t(16, 10), line="Bus 605"), ride(t(15, 35), t(15, 43), t(16, 0))]
h = trocken.hint(first_ride(t(15, 55), alts), "transit", spans, NOW)
check("Bus: Hinweis mit der kleinsten Verschiebung (10 min)", h and h["shift"] == 10 and h["go"] == t(15, 45) and h["how"] == "Bus 605")
check("Bus: Text 'Geh 15:45', Weg und Regenbeginn", h and trocken.texts(h)[0] == "Geh 15:45" and "Bus 605 ab Rosental" in trocken.texts(h)[1]
      and trocken.texts(h)[2].startswith("Regen ab 15:5"))
# Gegenproben
check("Gegenprobe: Weg liegt schon trocken -> kein Hinweis", trocken.hint(first_ride(t(15, 55), alts), "transit", trocken.wet_spans(frames(t(16, 30), t(16, 50)), NOW), NOW) is None)
check("Gegenprobe: nur 2 min im Regen (< MIN_WET) -> kein Hinweis", trocken.hint(first_ride(t(15, 55), alts), "transit", trocken.wet_spans(frames(t(15, 52), t(15, 57)), NOW), NOW) is None)
check("Gegenprobe: keine trockene Alternative -> kein Hinweis", trocken.hint(first_ride(t(15, 55), [ride(t(15, 50), t(15, 58), t(16, 15))]), "transit", spans, NOW) is None)
check("Gegenprobe: Alternative zu früh (> 25 min) -> kein Hinweis", trocken.hint(first_ride(t(15, 55), [ride(t(15, 20), t(15, 28), t(15, 45))]), "transit", spans, NOW) is None)
check("Gegenprobe: Alternative liegt vor jetzt -> kein Hinweis", trocken.hint(first_ride(t(15, 55), [ride(t(15, 30), t(15, 38), t(15, 50))]), "transit", spans, NOW) is None)
check("Gegenprobe: Weg läuft schon -> kein Hinweis", trocken.hint(first_ride(t(15, 20), alts), "transit", spans, NOW) is None)
check("Gegenprobe: geschätzte Verbindung (ca.) -> kein Hinweis", trocken.hint(dict(first_ride(t(15, 55), alts), approx=True), "transit", spans, NOW) is None)
check("Gegenprobe: ohne Radar -> kein Hinweis", trocken.hint(first_ride(t(15, 55), alts), "transit", None, NOW) is None)
check("Gegenprobe: Fußweg statt Verbindung -> kein Hinweis", trocken.hint({"depart": t(15, 55), "ride": {"walk": True}, "approx": False}, "transit", spans, NOW) is None)
# Fußweg am Ziel zählt mit
late = trocken.wet_spans(frames(t(16, 12), t(16, 25)), NOW)
check("Bus: Regen erst am Ziel (Fußweg am Ende) wird erkannt", trocken.hint(first_ride(t(15, 55), [ride(t(15, 45), t(15, 53), t(16, 4))]), "transit", late, NOW) is not None)

# --- Rad ------------------------------------------------------------------
bike = {"depart": t(15, 50), "bike_min": 12, "approx": False}
spans = trocken.wet_spans(frames(t(15, 55), t(16, 10)), NOW)
h = trocken.hint(bike, "bike", spans, NOW)
check("Rad: so viel früher, dass der Weg vor dem Regen endet", h and h["go"] + timedelta(minutes=12) <= t(15, 56) and h["how"] == "Rad")
check("Rad: Gegenprobe – Regen erst nach dem Weg", trocken.hint(bike, "bike", trocken.wet_spans(frames(t(16, 10), t(16, 20)), NOW), NOW) is None)
check("Rad: Gegenprobe – Regen hält länger als 25 min Vorsprung hilft", trocken.hint(bike, "bike", trocken.wet_spans(frames(t(15, 30), t(17, 30), n=25), NOW), NOW) is None)
check("Rad: Text nennt Minuten und Ankunft", h and "mit dem Rad · an" in trocken.texts(h)[1])

print("\n%d Fehler" % len(fails) if fails else "\nalle Prüfungen bestanden")
sys.exit(1 if fails else 0)
