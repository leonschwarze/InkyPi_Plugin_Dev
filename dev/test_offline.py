"""Totalausfall: Dashboard zeichnet mit den zuletzt guten Daten weiter (seit 1.83).

  python dev/test_offline.py

Prüft mit dem echten generate_image: ohne Vorgeschichte (frisch gestartet) wie bisher ein Fehler; nach einem guten Lauf
und dem Ausfall von Wetter UND Kalender kommt ein Bild mit „Keine Verbindung seit … · Daten von …“; Wetter fällt allein
aus: kein Offline-Hinweis, aber (seit 1.91) das letzte gute Wetter mit „● Wetter … · Daten von …“ (dazu test_wetterfehler.py);
Daten älter als 12 Stunden: Fehler wie bisher; das Netz kommt zurück: Hinweis weg; Offline-Bilder landen nicht im Bild-Cache.
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "dev"
INKYPI = Path(os.environ.get("INKYPI_DIR", ROOT.parent / "InkyPi")).resolve() / "src"
sys.path.insert(0, str(DEV))
from render import link_plugins  # noqa: E402

link_plugins(INKYPI)
os.chdir(INKYPI)
sys.path.insert(0, str(INKYPI))
sys.path.insert(0, str(ROOT / "tagesdashboard"))

from PIL import Image  # noqa: E402

import caldav_server  # noqa: E402
import mock_brightsky  # noqa: E402
import mock_news  # noqa: E402
import mock_radar  # noqa: E402
import mock_luft  # noqa: E402
import mock_pollen  # noqa: E402
import mock_nina  # noqa: E402
import mock_xkcd  # noqa: E402
from plugins.tagesdashboard import tagesdashboard as td  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
fails = 0
seen = {}


def check(name, cond):
    global fails
    if not cond:
        fails += 1
        print(f"FEHLER {name}")
    else:
        print(f"ok     {name}")


class Cfg:
    def get_resolution(self):
        return (800, 480)

    def get_config(self, key, default=None):
        return {"timezone": "Europe/Berlin", "orientation": "horizontal"}.get(key, default)

    def load_env_key(self, key):
        return seen.get("pw") if key == "NEXTCLOUD_APP_PASSWORD" else None


def run(t, wetter=True, kalender=True):
    """Ein Lauf; Rückgabe (Parameter, Fehler oder None). Der Zwischenspeicher _LAST_GOOD bleibt zwischen Läufen."""
    mock_brightsky.install(t, "trocken", fail=not wetter)
    mock_news.install(t, "normal")
    mock_radar.install(t, "trocken")
    for mod in (mock_luft, mock_pollen, mock_nina):
        mod.install(t)
    mock_xkcd.install(t, "normal")
    import mock_ziel
    mock_ziel.install(t)
    url, user, pw = caldav_server.start(t.date())
    seen["pw"] = pw if kalender else "falsch"
    td._IMAGE_CACHE.clear()
    td._NIGHT_CACHE.clear()
    p = td.Tagesdashboard({"id": "tagesdashboard"})
    if not wetter:  # der Zwischenspeicher der Wetterbibliothek würde den Ausfall sonst verdecken
        def down(*a, **k):
            raise RuntimeError("DWD-Vorhersage konnte nicht geladen werden")
        p.load_weather = down
    p.current_time = lambda tz: t.astimezone(tz)
    got = {}
    p.render_image = lambda dims, html, css, params: got.update(params) or Image.new("RGB", dims, "white")
    settings = {"nextcloudUrl": url, "username": user, "latitude": "50.73", "longitude": "7.10", "einkSnap": "false",
                "verifySSL": "false"}
    try:
        p.generate_image(settings, Cfg())
    except RuntimeError as exc:
        return got, str(exc)
    return got, None


T = datetime(2026, 11, 10, 15, 7, tzinfo=TZ)
td._LAST_GOOD.clear()

got, err = run(T)
check("guter Lauf: kein Fehler, kein Hinweis", err is None and not got.get("offline_text"))
check("guter Lauf merkt Wetter und Kalender", "weather" in td._LAST_GOOD and "calendar" in td._LAST_GOOD)

got, err = run(T + timedelta(minutes=40), wetter=False, kalender=False)
check("Totalausfall nach gutem Lauf: Bild statt Fehler", err is None)
check("Kopf: Keine Verbindung seit 15:47 · Daten von 15:07", got.get("offline_text") == "Keine Verbindung seit 15:47 · Daten von 15:07")
check("Kopf-Eintrag im Status", got["status"] and got["status"][0]["name"] == "Keine Verbindung" and got["status"][0]["long"])
check("alte Daten werden gezeichnet", bool(got.get("weather")) and bool(got.get("calendar")))
check("kein Offline-Bild im Bild-Cache", not td._IMAGE_CACHE)

got, err = run(T + timedelta(minutes=70), wetter=False, kalender=False)
check("zweiter Ausfalllauf: „seit“ bleibt bei 15:47", got.get("offline_text", "").startswith("Keine Verbindung seit 15:47"))

got, err = run(T + timedelta(minutes=80), wetter=False)
check("nur das Wetter fällt aus: kein Offline-Hinweis", err is None and not got.get("offline_text"))
check("… und der Ausfall-Zähler ist zurückgesetzt", "down_since" not in td._LAST_GOOD)
check("… das letzte gute Wetter wird gezeichnet (seit 1.91)", bool(got.get("weather")) and got.get("wx_error") is None
      and got.get("stale_weather") == "15:07")

got, err = run(T + timedelta(minutes=90))
check("Netz zurück: Hinweis weg", err is None and not got.get("offline_text"))

td._LAST_GOOD["weather"] = (T - timedelta(hours=13), *td._LAST_GOOD["weather"][1:])
td._LAST_GOOD["calendar"] = (T - timedelta(hours=13), *td._LAST_GOOD["calendar"][1:])
got, err = run(T + timedelta(minutes=100), wetter=False, kalender=False)
check("Daten älter als 12 Stunden: Fehler wie bisher", err is not None)

td._LAST_GOOD.clear()
got, err = run(T + timedelta(minutes=110), wetter=False, kalender=False)
check("frisch gestartet, alles aus: Fehler wie bisher", err is not None and "Weder Wetter noch Kalender" in err)

print("ALLES OK" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
