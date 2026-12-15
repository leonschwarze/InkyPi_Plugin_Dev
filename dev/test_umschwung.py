"""Wetterumschwung (tagesdashboard/umschwung.py) und „Sperrung vorbei“ (sperrung.over, seit 1.100) ohne Rendern.

  python dev/test_umschwung.py

Umschwung: Temperatursprung (kälter/wärmer) und Böensprung lösen aus, jeweils mit Gegenprobe knapp darunter; die Karte
ist erst ab einer Stunde vor dem Beginn sichtbar (nicht früher), bleibt sichtbar, solange der Umschwung läuft, und
verschwindet danach; Regen steht nur als Zusatz in der Zeile; Texte; Cache-Grenzen.
Sperrung vorbei: Merken in der Datei (atomar, nur bei Änderung, ohne Ende nichts), kaputte Datei, sichtbar ab dem Vorabend
des ersten Pendeltags (frühestens zum Ende der Sperrung), danach Datei weg, Cache-Grenzen.
Dann Ende zu Ende mit dem echten generate_image (Karte zur rechten Zeit, Schalter aus, Gegenprobe ohne Sprung).
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dev"))
sys.path.insert(0, str(ROOT / "tagesdashboard"))

import sperrung  # noqa: E402
import umschwung  # noqa: E402

FAILED = []
TZ = ZoneInfo("Europe/Berlin")


def check(name, condition):
    print(f"[{'ok' if condition else 'FEHLER'}] {name}")
    if not condition:
        FAILED.append(name)


def at(h, m=0, day=10):
    return datetime(2026, 11, day, 0, 0, tzinfo=TZ) + timedelta(hours=h, minutes=m)


def recs(temps=None, gusts=None, rain=None):
    """Stundenwerte von 0 bis 36 Uhr; temps/gusts/rain: {Stunde (Ende): Wert}."""
    out = []
    for h in range(0, 37):
        out.append({"dt": at(h), "temperature": (temps or {}).get(h, 10.0), "wind_gust_speed": (gusts or {}).get(h, 25),
                    "precipitation": (rain or {}).get(h, 0)})
    return out


def drop(total, start=14, hours=3):
    """Temperatur fällt ab Stunde `start` binnen `hours` Stunden um total Grad und bleibt unten."""
    t = {}
    for h in range(start + 1, 37):
        t[h] = 10.0 - total * min(1.0, (h - start) / hours)
    return t


# ---- Temperatur ---------------------------------------------------------------------------------------------------
r = umschwung.find(recs(drop(9)), at(13, 20))
check("Kaltfront 9° in 3 h wird erkannt", r is not None and r["dt"] <= -8.9)
check("… Text „9° kälter“", r and "9° kälter" in r["sub"])
check("… Beginn 14 Uhr, Titel „ab 14 Uhr“", r and r["start"] == at(14) and r["text"] == "Umschwung ab 14 Uhr")
check("Gegenprobe: 5° in 3 h reichen nicht", umschwung.find(recs(drop(5)), at(13, 20)) is None)
check("Grenze: genau 6° lösen aus", umschwung.find(recs(drop(6)), at(13, 20)) is not None)
w = umschwung.find(recs({h: 10.0 + 8 * min(1.0, (h - 14) / 3) for h in range(15, 37)}), at(13, 20))
check("Wärmer wird ebenso erkannt", w is not None and "wärmer" in w["sub"])
slow = {h: 10.0 - 1.5 * (h - 14) for h in range(15, 37)}
check("Gegenprobe: 1,5° je Stunde über viele Stunden (> 3 h Fenster nur 4,5°) löst nicht aus",
      umschwung.find(recs({h: v for h, v in slow.items() if h <= 17} | {h: slow[17] for h in range(18, 37)}), at(13, 20)) is None)

# ---- Sichtbarkeit: erst ab einer Stunde vorher --------------------------------------------------------------------
t = recs(drop(9))
check("zwei Stunden vorher: noch nicht sichtbar", not umschwung.find(t, at(12, 0))["visible"])
check("kurz vor 13 Uhr (61 min vorher): nicht sichtbar", not umschwung.find(t, at(12, 59))["visible"])
check("13:00 (60 min vorher): sichtbar", umschwung.find(t, at(13, 0))["visible"])
check("14:10 (läuft): „jetzt“ und sichtbar", (lambda x: x["visible"] and x["text"] == "Umschwung jetzt")(umschwung.find(t, at(14, 10))))
check("nach dem Ende (17:05): keine Karte mehr", umschwung.find(t, at(17, 5)) is None)
check("Gegenprobe ohne Sprung: nie sichtbar", umschwung.find(recs(), at(13, 20)) is None)

# ---- Böen ---------------------------------------------------------------------------------------------------------
g = umschwung.find(recs(gusts={16: 40, 17: 60, 18: 62}), at(15, 30))
check("Böensprung 25 -> 62 wird erkannt", g is not None and "Böen bis 62" in g["sub"])
check("Gegenprobe: Böen 50 (unter 55) lösen nicht aus", umschwung.find(recs(gusts={17: 50, 18: 50}), at(15, 30)) is None)
check("Gegenprobe: dauerhaft hohe Böen (kein Sprung) lösen nicht aus",
      umschwung.find(recs(gusts={h: 60 for h in range(0, 37)}), at(13, 0)) is None)
check("Böen nur als Zusatz neben dem Temperatursprung",
      "Böen bis 58" in umschwung.find(recs(drop(8), gusts={16: 58, 17: 58}), at(13, 30))["sub"])

# ---- Regen als Zusatz ---------------------------------------------------------------------------------------------
rr = umschwung.find(recs(drop(9), rain={17: 1.2}), at(13, 30))
check("Regen steht als Zusatz („Regen ab 16“)", rr and "Regen ab 16" in rr["sub"])
check("Gegenprobe: Regen allein löst nichts aus", umschwung.find(recs(rain={17: 3.0, 18: 3.0}), at(13, 30)) is None)

# ---- Cache-Grenzen ------------------------------------------------------------------------------------------------
check("Grenzen: Erscheinen, Beginn, Ende", umschwung.boundaries(umschwung.find(t, at(12, 0))) == [at(13), at(14), at(17)])
check("ohne Umschwung keine Grenzen", umschwung.boundaries(None) == [])

# ---- Sperrung vorbei ----------------------------------------------------------------------------------------------
tmp = tempfile.mkdtemp(prefix="sperrung-test-")
path = os.path.join(tmp, sperrung.STATE_FILE)
END = datetime(2027, 1, 19, 21, 0, tzinfo=TZ)
hit = {"closure": {"stations": ["Köln Hbf"], "end": END}, "dep": datetime(2027, 1, 19, 8, 4, tzinfo=TZ), "cfg": {"label": "RE 5"}}
sperrung.remember(path, hit)
st = sperrung.load_state(path)
check("Merken: Bahnhof, Ende und Linie", st and st["stations"] == ["Köln Hbf"] and st["end"] == END and st["label"] == "RE 5")
m1 = os.path.getmtime(path)
os.utime(path, (m1 - 100, m1 - 100))
sperrung.remember(path, hit)
check("gleicher Stand wird nicht neu geschrieben", os.path.getmtime(path) == m1 - 100)
sperrung.remember(path, {"closure": {"stations": ["Köln Hbf"], "end": None}, "dep": hit["dep"], "cfg": {}})
check("ohne bekanntes Ende wird nichts überschrieben", sperrung.load_state(path)["end"] == END)
check("keine .tmp-Reste", not [f for f in os.listdir(tmp) if f.endswith(".tmp")])

DAYS_DI = [1]
DAYS_WERK = [0, 1, 2, 3, 4]
n = lambda d, h, m=0: datetime(2027, 1, d, h, m, tzinfo=TZ)  # noqa: E731
o = sperrung.over(path, n(19, 20), DAYS_WERK)
check("vor dem Ende: nicht sichtbar, aber Grenzen bekannt", o and not o["visible"] and o["start"] == END)
o = sperrung.over(path, n(19, 21, 30), DAYS_WERK)
check("nach dem Ende, nächster Pendeltag ist morgen: sofort sichtbar", o and o["visible"] and o["title"] == "Köln Hbf wieder offen")
check("… Zeile mit Linie", o and o["sub"] == "Sperrung vorbei · RE 5 wie geplant")
check("am Pendeltag selbst noch sichtbar", sperrung.over(path, n(20, 7), DAYS_WERK)["visible"])
check("danach (21.1.) weg, Datei gelöscht", sperrung.over(path, n(21, 7), DAYS_WERK) is None and not os.path.exists(path))
sperrung.remember(path, hit)
o = sperrung.over(path, n(19, 22), DAYS_DI)
check("nur dienstags: eine Woche vorher noch nicht sichtbar", o and not o["visible"])
check("… Beginn Montag 25.1. 18 Uhr", o and o["start"] == n(25, 18))
check("… Montag 17:59 nicht, 18:00 ja", not sperrung.over(path, n(25, 17, 59), DAYS_DI)["visible"]
      and sperrung.over(path, n(25, 18), DAYS_DI)["visible"])
check("… Dienstag 26.1. sichtbar, Mittwoch weg", sperrung.over(path, n(26, 9), DAYS_DI)["visible"]
      and sperrung.over(path, n(27, 0, 1), DAYS_DI) is None)
sperrung.remember(path, hit)
check("Grenzen: Erscheinen und Verschwinden", sperrung.over_boundaries(sperrung.over(path, n(20, 7), DAYS_WERK)) == [n(19, 21), n(21, 0)])
check("ohne Karte keine Grenzen", sperrung.over_boundaries(None) == [])
with open(path, "w") as f:
    f.write("{kaputt")
check("kaputte Datei: keine Karte, kein Absturz", sperrung.over(path, n(20, 7), DAYS_WERK) is None)
with open(path, "w") as f:
    json.dump({"v": 1, "stations": [], "end": "2027-01-19T21:00:00+01:00"}, f)
check("Datei ohne Bahnhof: keine Karte", sperrung.over(path, n(20, 7), DAYS_WERK) is None)
check("fehlende Datei: keine Karte", sperrung.over(os.path.join(tmp, "gibt-es-nicht.json"), n(20, 7), None) is None)

print("ALLES OK" if not FAILED else f"{len(FAILED)} FEHLER: {FAILED}")
sys.exit(1 if FAILED else 0)
