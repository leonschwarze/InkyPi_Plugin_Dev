"""Ortsprofil (tagesdashboard/ort.py) und alles, was daran hängt – ohne Netz.

  python dev/test_ort.py

Prüft: Entfernung und Bonn-Paket, Bundesland aus der Ortssuche (ISO-Kürzel, Namen), Feiertage je Bundesland
(NRW bleibt wie bisher), Kp-Schwelle nach Breite, Umland-Orte, Ostereier nur nahe Bonn, Nachrichten-Ebenen
ohne Bonner Standardquellen, Pollen/NINA/Luft ohne Rückfall auf Bonn, Festtagsbild ohne Silhouette.
Die Bilder selbst: `python dev/render.py tagesdashboard --ort hamburg` (siehe CLAUDE.md).
"""
import os
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dev"))
sys.path.insert(0, str(ROOT / "tagesdashboard"))

import festtage  # noqa: E402
import luft  # noqa: E402
import monat  # noqa: E402
import nachrichten  # noqa: E402
import nina  # noqa: E402
import ort  # noqa: E402
import ostereier  # noqa: E402
import pollen  # noqa: E402

FAILED = []
TZ = ZoneInfo("Europe/Berlin")
HAMBURG = (53.5511, 9.9937)
KOELN = (50.9375, 6.9603)
MUENCHEN = (48.1374, 11.5755)
BEUEL = (50.7358, 7.1228)


def check(name, ok):
    print(("ok   " if ok else "FEHLER"), name)
    if not ok:
        FAILED.append(name)


# ---------------------------------------------------------------- Entfernung, Bonn-Paket
check("Bonn selbst und Beuel: Bonn-Paket", ort.is_bonn(*ort.BONN) and ort.is_bonn(*BEUEL))
check("Köln (24 km): kein Bonn-Paket, aber Ostereier", not ort.is_bonn(*KOELN) and ort.has_eggs(*KOELN))
check("Hamburg: weder noch", not ort.is_bonn(*HAMBURG) and not ort.has_eggs(*HAMBURG))
check("ohne Koordinaten: kein Bonn-Paket", not ort.is_bonn(None, None) and not ort.has_eggs(None, None))
check("Entfernung Bonn–Köln ≈ 24 km", 23 < ort.km(*ort.BONN, *KOELN) < 26)

# ---------------------------------------------------------------- Bundesland
check("Kürzel aus Nominatim: DE-NW, DE-HH", ort.state_code("DE-NW") == "NW" and ort.state_code("DE-HH") == "HH")
check("Kürzel und Namen: nw, Bayern", ort.state_code("nw") == "NW" and ort.state_code("Bayern") == "BY")
check("Unbekanntes und Ausland → None", ort.state_code("") is None and ort.state_code("FR-IDF") is None and ort.state_code(None) is None)
check("Bundesland: gespeichert vor Bonn-Annahme", ort.state_for(*ort.BONN, saved="DE-BY") == "BY")
check("Bundesland: Bonn ohne Eintrag → NRW", ort.state_for(*ort.BONN) == "NW")
check("Bundesland: Hamburg ohne Eintrag → None (nicht raten)", ort.state_for(*HAMBURG) is None)

# ---------------------------------------------------------------- Feiertage
for y in (2025, 2026, 2027, 2028):
    check(f"Feiertage NRW {y}: wie bisher in monat.py", ort.holidays(y, "NW") == monat.holidays(y) and len(monat.holidays(y)) == 11)
bund = ort.holidays(2026)
check("ohne Bundesland nur die neun bundesweiten", len(bund) == 9 and date(2026, 6, 4) not in bund and date(2026, 11, 1) not in bund)
check("Bayern: Drei Könige, Fronleichnam, Allerheiligen", all(d in ort.holidays(2026, "BY") for d in (date(2026, 1, 6), date(2026, 6, 4), date(2026, 11, 1))))
check("Hamburg: Reformationstag, kein Fronleichnam", date(2026, 10, 31) in ort.holidays(2026, "HH") and date(2026, 6, 4) not in ort.holidays(2026, "HH"))
check("Berlin: Frauentag 8.3.", date(2026, 3, 8) in ort.holidays(2026, "BE"))
check("Sachsen: Buß- und Bettag 18.11.2026", ort.holidays(2026, "SN").get(date(2026, 11, 18)) == "Buß- und Bettag")
check("Thüringen: Weltkindertag 20.9.", date(2026, 9, 20) in ort.holidays(2026, "TH"))
check("Monatsraster kennt das Bundesland", monat.holidays(2026, "BY") == ort.holidays(2026, "BY") and monat.holidays(2026, None) == bund)

# ---------------------------------------------------------------- Kp, Umland
check("Kp-Schwelle: Bonn 7 (wie bisher), Hamburg 6, Kiel 5, München 8", ort.kp_min(50.7374) == 7 and ort.kp_min(53.55) == 6 and ort.kp_min(54.3) == 5 and ort.kp_min(48.1) == 8)
check("Kp-Schwelle ohne Breite: 7", ort.kp_min(None) == 7)
check("Umland Bonn: die drei festen Orte", [p[0] for p in ort.snow_places(*ort.BONN)] == ["Winterberg", "Hohe Acht", "Ölberg"])
check("Umland München: Wendelstein", [p[0] for p in ort.snow_places(*MUENCHEN)] == ["Wendelstein"])
check("Umland Hamburg: nichts in 150 km → leer", ort.snow_places(*HAMBURG) == [])
dre = ort.snow_places(51.0504, 13.7373)
check("Umland Dresden: Fichtelberg zuerst, höchstens drei", dre and dre[0][0] == "Fichtelberg" and len(dre) <= 3)
check("Umland: nie zwei Orte desselben Massivs (≥ 25 km)", all(ort.km(a[1], a[2], b[1], b[2]) >= 25 for i, a in enumerate(dre) for b in dre[i + 1:]))

# ---------------------------------------------------------------- Ostereier
sessionsbeginn = datetime(2026, 11, 11, 11, 30, tzinfo=TZ)
beethoven = datetime(2026, 12, 17, 9, 0, tzinfo=TZ)
pi_tag = datetime(2026, 3, 14, 9, 0, tzinfo=TZ)
check("Ostereier nahe Bonn: Sessionsbeginn, Beethoven", ostereier.today(sessionsbeginn)["name"] == "sessionsbeginn" and ostereier.today(beethoven)["name"] == "beethoven")
check("Ostereier anderswo: keine Bonner (Sessionsbeginn, Beethoven, Karneval, Grundgesetz)",
      all(ostereier.today(t, local=False) is None for t in (sessionsbeginn, beethoven, datetime(2027, 2, 8, 12, 0, tzinfo=TZ), datetime(2026, 5, 23, 9, 0, tzinfo=TZ))))
check("Ostereier anderswo: Pi-Tag bleibt", ostereier.today(pi_tag, local=False)["name"] == "pi-tag")

# ---------------------------------------------------------------- Nachrichten-Ebenen
def opts(**kw):
    base = {"newsFrom": "06:30", "newsTo": "08:30", "newsWeekendFrom": "08:00", "newsWeekendTo": "10:00",
            "newsBonnUrl": "", "newsNrwUrl": nachrichten.DEFAULT_FEEDS["nrw"][2], "newsBundUrl": nachrichten.DEFAULT_FEEDS["bund"][2]}
    base.update(kw)
    return lambda k: base.get(k, "")


def hhmm(t):
    h, m = t.split(":")
    return (int(h), int(m))


flag = lambda k: k == "newsEnabled"  # noqa: E731
bonn = nachrichten.read_config(opts(newsBonnUrl=nachrichten.DEFAULT_FEEDS["bonn"][2]), flag, hhmm, state="NW", bonn=True)
check("Bonn: alle drei Ebenen (GA, WDR, tagesschau)", set(bonn["feeds"]) == {"bonn", "nrw", "bund"})
koeln = nachrichten.read_config(opts(), flag, hhmm, state="NW", bonn=False)
check("Köln: kein GA-Feed, aber WDR und tagesschau", set(koeln["feeds"]) == {"nrw", "bund"})
hh = nachrichten.read_config(opts(), flag, hhmm, state="HH", bonn=False)
check("Hamburg: nur tagesschau (kein WDR, kein GA)", set(hh["feeds"]) == {"bund"})
eigen = nachrichten.read_config(opts(newsBonnUrl="https://example.org/hamburg.rss"), flag, hhmm, state="HH", bonn=False)
check("Hamburg mit eigener Adresse: Ortsebene da", "bonn" in eigen["feeds"] and eigen["feeds"]["bonn"][2] == "https://example.org/hamburg.rss")
check("Ebene „Land“ heißt nach dem Bundesland", nachrichten.read_config(opts(newsNrwUrl="https://example.org/nds.rss"), flag, hhmm, state="NI", bonn=False)["feeds"]["nrw"][0] == "Niedersachsen")

# ---------------------------------------------------------------- Pollen, NINA, Luft, Livestream
o = lambda k: {"pollenEnabled": "true", "pollenLevel": "1", "pollenRegion": ""}.get(k, "")  # noqa: E731
pf = lambda k: k == "pollenEnabled" or k.startswith("pollen") and k[6:] in pollen.TYPES  # noqa: E731
check("Pollen in Bonn: Teilregion 41 wie bisher", (pollen.read_config(o, pf, bonn=True) or {}).get("partregion") == "41")
check("Pollen anderswo ohne Eintrag: aus", pollen.read_config(o, pf, bonn=False) is None)
o2 = lambda k: {"pollenEnabled": "true", "pollenLevel": "1", "pollenRegion": "12"}.get(k, "")  # noqa: E731
check("Pollen anderswo mit Eintrag: gilt", (pollen.read_config(o2, pf, bonn=False) or {}).get("partregion") == "12")
check("NINA ohne Schlüssel und ohne Rückfall: aus", nina.read_ars("", None) is None)
check("NINA anderswo mit Schlüssel (Hamburg 02000): gilt", nina.read_ars("02000") == "020000000000")
lo = lambda k: {"airEnabled": "true", "airStation": ""}.get(k, "")  # noqa: E731
lf = lambda k: k == "airEnabled"  # noqa: E731
check("Luft in Bonn: Station DENW062 wie bisher", luft.read_config(lo, lf, *ort.BONN)["station"] == "DENW062")
check("Luft in Hamburg ohne Station: keine Bonner Station", luft.read_config(lo, lf, *HAMBURG)["station"] == "")

# ---------------------------------------------------------------- Festbild
w_bonn, w_hh = festtage.scene("weihnachten", 800, 340, seed=1), festtage.scene("weihnachten", 800, 340, seed=1, bonn=False)
check("Festbild ohne Bonn: kürzer (keine Silhouette, Berge, Spiegelungen)", len(w_hh) < len(w_bonn) * 0.9)
check("Festbild für Bonn: unverändert (bonn=True ist der Standard)", festtage.scene("weihnachten", 800, 340, seed=1, bonn=True) == w_bonn)

print()
if FAILED:
    print(f"{len(FAILED)} Fehler: " + ", ".join(FAILED))
    sys.exit(1)
print("Alles in Ordnung.")
