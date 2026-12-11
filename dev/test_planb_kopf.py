"""Kopf der Plan-B-Karte (seit 1.87) ohne Rendern.

  python dev/test_planb_kopf.py

Prüft: Überschrift nach Anlass („Streckenstörung“ nur bei echter Streckenlage, sonst „Zugausfall“, „Teilausfall“,
„Verspätung“), Kopfzeile rechts („geplanter RE 5 / 8:04 · jetzt +22“ / „fällt aus“), Lage-Zeile ohne Doppelungen und
die Karte aus build() mit den drei neuen Feldern.
"""
import os
import sys
from datetime import datetime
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

import planb  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
PLAN = datetime(2026, 11, 10, 8, 4, tzinfo=TZ)
fails = 0


def check(name, cond):
    global fails
    print(("ok     " if cond else "FEHLER ") + name)
    if not cond:
        fails += 1


zug = {"label": "RE 5", "state": "late", "delay": 22, "arrival": {"delay": 22}, "alerts": []}
strecke = {"verdict": "streckenweit", "trigger": True, "text": "Strecke: 4 von 5 Zügen +20", "tag": "Strecke betroffen"}
linie = {"verdict": "linie", "trigger": False, "text": "", "tag": "Linie betroffen"}
alarm = dict(zug, alerts=[{"source": "route", "kind": "acute", "level": "high"}])

check("Überschrift: Verspätung ohne Lage", planb.head_title(zug) == "Verspätung")
check("Überschrift: Streckenstörung bei Urteil „streckenweit“", planb.head_title(zug, strecke) == "Streckenstörung")
check("Überschrift: Streckenstörung bei gemeldeter Streckenstörung", planb.head_title(alarm) == "Streckenstörung")
check("Überschrift: Ausfall", planb.head_title(dict(zug, state="cancelled")) == "Zugausfall")
check("Überschrift: Teilausfall", planb.head_title(dict(zug, state="partial")) == "Teilausfall")
check("Überschrift: Streckenlage schlägt Ausfall", planb.head_title(dict(zug, state="cancelled"), strecke) == "Streckenstörung")
check("Überschrift: nur die eigene Linie ist keine Streckenstörung", planb.head_title(zug, linie) == "Verspätung")

check("Kopfzeile: Verspätung", planb.head_plan(zug, PLAN) == "geplanter RE 5 / 8:04 · jetzt +22")
check("Kopfzeile: Ausfall", planb.head_plan(dict(zug, state="cancelled"), PLAN) == "geplanter RE 5 / 8:04 · fällt aus")
check("Kopfzeile: Teilausfall", planb.head_plan(dict(zug, state="partial"), PLAN) == "geplanter RE 5 / 8:04 · Teilausfall")
check("Kopfzeile: pünktlich am Start, spät an der Ankunft",
      planb.head_plan(dict(zug, delay=0, arrival={"delay": 17}), PLAN) == "geplanter RE 5 / 8:04 · Ankunft +17")
check("Kopfzeile: ohne Zeit und ohne Verspätung", planb.head_plan(dict(zug, delay=0, arrival={}), None) == "geplanter RE 5")

why = ["RE 5 +22", "Streckenstörung", "Strecke: 4 von 5 Zügen +20", "Strecke betroffen"]
check("Lage-Zeile: ohne Zug, Überschrift und Etikett", planb.detail_text(why, zug, "Streckenstörung") == "Strecke: 4 von 5 Zügen +20")
check("Lage-Zeile: Einzelfall bleibt", planb.detail_text(["RE 5 +22", "Einzelfall"], zug, "Verspätung") == "Einzelfall")
check("Lage-Zeile: leer, wenn nur der Zug selbst", planb.detail_text(["RE 5 fällt aus"], dict(zug, state="cancelled"), "Zugausfall") == "")

# build(): ohne Wohnort bleibt die Karte, trägt aber die neuen Felder (kein Netz nötig)
cfg = {"cat": "RE", "num": "5", "dep": PLAN.time(), "target": "Düsseldorf Hbf"}
card = planb.build(zug, cfg, datetime(2026, 11, 10, 7, 42, tzinfo=TZ), TZ, None, lage=strecke)
check("build: Titel, Kopfzeile und Lage-Zeile", card and card["title"] == "Streckenstörung"
      and card["plan"] == "geplanter RE 5 / 8:04 · jetzt +22" and card["detail"] == "Strecke: 4 von 5 Zügen +20")
check("build: why bleibt unverändert", card and card["why"][0] == "RE 5 +22")

print("\nALLES OK" if not fails else f"\n{fails} Fehler")
sys.exit(1 if fails else 0)
