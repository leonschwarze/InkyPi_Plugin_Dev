"""Fotowetter (tagesdashboard/foto.py) ohne Rendern (seit 1.78).

  python dev/test_foto.py

Prüft: Neuschnee (Schnee in der Nacht, Luft ≤ 1,5 °C, nicht bei Tauwetter), Nebel (Symbol oder Sicht < 1 km, Fenster
bis zum letzten Nebelstunde), Raureif (nur mit übergebener Reif-Funktion), Abendrot (30–80 % Wolken, trocken, Sicht,
„möglich“-Text), Rangfolge (Schnee vor Nebel vor Reif vor Abendrot), klarer Tag allein = keine Karte, abgelaufenes
Fenster = nichts, „Foto morgen“ für einen anderen Tag, Fenster-Ende (edge) für den Bild-Cache.
"""
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tagesdashboard"))

import foto  # noqa: E402

FAILED = []
TZ = ZoneInfo("Europe/Berlin")
D = date(2026, 11, 24)


def check(name, condition):
    print(f"[{'ok' if condition else 'FEHLER'}] {name}")
    if not condition:
        FAILED.append(name)


def at(h, m=0, d=D):
    return datetime(d.year, d.month, d.day, 0, 0, tzinfo=TZ) + timedelta(hours=h, minutes=m)


def recs(*overs):
    over = {}
    for o in overs:
        for h, v in o.items():
            over.setdefault(h, {}).update(v)
    out = []
    for h in range(-24, 48):
        r = {"dt": at(0) + timedelta(hours=h), "temperature": 5.0, "precipitation": 0, "precipitation_probability": 5,
             "condition": "dry", "icon": "clear-day", "cloud_cover": 10, "visibility": 20000}
        r.update(over.get(h, {}))
        out.append(r)
    return out


SUN = (at(7, 58), at(16, 28))
NOW = at(6, 0)

# klarer Tag allein: keine Karte (Goldene Stunde ist kein Anlass)
check("klarer Tag allein: keine Karte", foto.find(recs(), NOW, D, SUN) is None)

# Neuschnee
snow = {h: {"icon": "snow", "condition": "snow", "precipitation": 0.4, "temperature": -1.0} for h in range(0, 8)}
cold = {h: {"temperature": -1.0} for h in range(8, 12)}
r = foto.find(recs(snow, cold), NOW, D, SUN)
check("Neuschnee erkannt", r is not None and r["kind"] == "schnee")
check("Neuschnee-Text", r and r["top"].startswith("Foto: Neuschnee bis etwa") and "Schnee über Nacht" in r["sub"])
warm = {h: {"temperature": 3.0} for h in range(0, 12)}
r2 = foto.find(recs(snow, warm, {h: {"temperature": 3.0} for h in range(0, 8)}), NOW, D, SUN)
check("Tauwetter: kein Neuschnee", r2 is None or r2["kind"] != "schnee")

# Nebel
fog = {h: {"icon": "fog", "visibility": 350} for h in range(5, 10)}
r = foto.find(recs(fog), NOW, D, SUN)
check("Nebel erkannt", r is not None and r["kind"] == "nebel")
check("Nebel: Text mit Sicht", r and "bis etwa" in r["top"] and "Sicht unter" in r["sub"])
check("Nebel: Fenster endet am letzten Nebelstunde", r and r["end"] == at(9))
r = foto.find(recs({h: {"visibility": 600} for h in range(5, 9)}), NOW, D, SUN)
check("Sicht unter 1 km zählt auch ohne Symbol", r is not None and r["kind"] == "nebel")

# Raureif braucht die Reif-Funktion
reif = lambda rec: 6 <= rec["dt"].hour <= 9 and rec["dt"].date() == D  # noqa: E731
check("ohne Reif-Funktion kein Raureif", foto.find(recs(), NOW, D, SUN) is None)
r = foto.find(recs(), NOW, D, SUN, reif=reif)
check("Raureif erkannt", r is not None and r["kind"] == "reif" and "Raureif bis etwa" in r["top"])

# Abendrot: halb offener Himmel zum Sonnenuntergang
half = {h: {"cloud_cover": 55} for h in range(15, 18)}
r = foto.find(recs(half), at(14), D, SUN)
check("Abendrot erkannt", r is not None and r["kind"] == "abendrot" and "möglich" in r["top"])
check("Abendrot: Sonnenuntergang in Zeile 2", r and "Sonnenuntergang 16:28" in r["sub"])
for name, over in (("Regen", {"precipitation": 0.5, "icon": "rain"}), ("dicht bewölkt", {"cloud_cover": 95}),
                   ("klar", {"cloud_cover": 10}), ("Dunst", {"visibility": 4000})):
    x = foto.find(recs({h: dict(half[h], **over) for h in range(15, 18)}), at(14), D, SUN)
    check(f"Abendrot nicht bei {name}", x is None)

# Rangfolge
both = recs(fog, half)
r = foto.find(both, NOW, D, SUN, reif=reif)
check("Rangfolge: Nebel vor Raureif vor Abendrot", r and r["kind"] == "nebel")
r = foto.find(recs(snow, cold, fog, half), NOW, D, SUN, reif=reif)
check("Rangfolge: Neuschnee vor allem", r and r["kind"] == "schnee")

# Zeit: Fenster vorbei = nichts; anderer Tag = „Foto morgen“
check("Abendrot vorbei: nichts", foto.find(recs(half), at(17, 30), D, SUN) is None)
d2 = D + timedelta(days=1)
sun2 = (at(8, 0, d2), at(16, 27, d2))
r = foto.find(recs({h: {"cloud_cover": 55} for h in range(39, 42)}), at(21), d2, sun2)
check("Foto morgen", r is not None and r["top"].startswith("Foto morgen:"))
check("Fenster-Ende für den Cache (edge)", foto.find(recs(fog), NOW, D, SUN)["end"] > NOW)

# Robust
check("keine Daten: None", foto.find([], NOW, D, SUN) is None)
check("keine Sonnenzeiten: None", foto.find(recs(fog), NOW, D, None) is None)
check("Sonne fehlt teilweise: None", foto.find(recs(fog), NOW, D, (None, None)) is None)

print()
print("ALLE OK" if not FAILED else f"{len(FAILED)} FEHLER: {FAILED}")
sys.exit(1 if FAILED else 0)
