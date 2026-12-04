"""Tempo der Wetterseite (Taste B, seit 1.72): Bright Sky (3 Abrufe), UV-Liste und Pollen laufen gleichzeitig.

  python dev/test_wetter_tempo.py

Simuliert Netzlatenz (je Abruf LATENZ Sekunden) und prüft: (1) die Wetterdaten sind identisch mit dem
Nacheinander-Ablauf, (2) die Wartezeit ist deutlich kürzer, (3) die Fehlersemantik bleibt – fehlende Warnungen,
Messwerte oder UV-Liste lassen die Seite stehen, fehlende Vorhersage nicht, (4) die Seite wird fertig gezeichnet."""
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
INKYPI = Path(os.environ.get("INKYPI_DIR", ROOT.parent / "InkyPi")) / "src"
sys.path.insert(0, str(ROOT / "dev"))
sys.path.insert(0, str(INKYPI))

import render  # noqa: E402

render.link_plugins(INKYPI)
os.chdir(INKYPI)

import mock_brightsky  # noqa: E402
import mock_pollen  # noqa: E402
import requests  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 10, 15, 7, tzinfo=TZ)
LATENZ = 0.4
FAILED = []


def check(condition, name):
    print(("OK     " if condition else "FEHLER ") + name)
    if not condition:
        FAILED.append(name)


module = __import__("plugins.tagesdashboard.tagesdashboard", fromlist=["x"])
module.Tagesdashboard.current_time = lambda self, tz: NOW.astimezone(tz)
plugin = module.Tagesdashboard({"id": "tagesdashboard", "version": "9.99"})
settings = dict(render.BASE_SETTINGS, cfgVersion=str(module.CFG_VERSION), einkSnap="true", pollenEnabled="true",
                trainEnabled="false")
flag = lambda k: plugin._opt(settings, k) == "true"  # noqa: E731
cfg = render.DevConfig((800, 480), "horizontal", {})

mock_pollen.install(NOW, "hoch")
KAPUTT = set()   # Teile der URL, die ausfallen sollen


def installiere(**kw):
    mock_brightsky.install(NOW, "herbst", **kw)
    basis = requests.Session.get

    def langsam(self, url, **k):
        time.sleep(LATENZ)
        if any(t in url for t in KAPUTT):
            raise requests.ConnectionError("simuliert")
        return basis(self, url, **k)

    requests.Session.get = langsam


installiere()


def lade(fast):
    t = time.monotonic()
    w = plugin.load_weather(settings, TZ, NOW, NOW.date(), flag, days=6, fast=fast)
    return w, time.monotonic() - t


alt, t_alt = lade(False)
neu, t_neu = lade(True)
print(f"nacheinander {t_alt:.2f} s, gleichzeitig {t_neu:.2f} s")
for key in ("records", "uv", "place", "alert"):
    check(neu.get(key) == alt.get(key), f"{key}: identisch mit dem Nacheinander-Ablauf")
check(neu["uv"] is not None, "UV-Index ist da")
check(t_neu < t_alt * 0.5, "gleichzeitig deutlich schneller (< 50 % der Zeit)")

for teil, name in (("/alerts", "Warnungen"), ("/current_weather", "Messwerte"), ("uvi.json", "UV-Liste")):
    KAPUTT.clear()
    KAPUTT.add(teil)
    try:
        w, _ = lade(True)
        check(bool(w["records"]), f"{name} fallen aus: Seite bleibt (Vorhersage da)")
    except Exception as exc:  # noqa: BLE001
        check(False, f"{name} fallen aus: Seite bleibt – {exc}")
KAPUTT.clear()
KAPUTT.add("/weather")
try:
    lade(True)
    check(False, "Vorhersage fällt aus: Fehler wird gemeldet")
except RuntimeError as exc:
    check("DWD-Vorhersage" in str(exc), "Vorhersage fällt aus: Fehler wird gemeldet")
KAPUTT.clear()

img = plugin.wetter_image(settings, cfg, NOW, (800, 480), TZ, flag)
check(img is not None and img.size == (800, 480), "Wetterseite wird gezeichnet")

print("\nAlles in Ordnung." if not FAILED else f"\n{len(FAILED)} Fehler.")
sys.exit(1 if FAILED else 0)
