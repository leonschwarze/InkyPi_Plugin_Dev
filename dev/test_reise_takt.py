"""Kalenderfahrten im Betrieb nachgespielt (seit 1.79): erscheint die Zugkarte zum Fensterbeginn, auch wenn
vorher Bilder aus dem Cache kamen? Ohne Rendern, mit dem echten generate_image wie in dev/test_takt.py.

  python dev/test_reise_takt.py          # ~30 s
  python dev/test_reise_takt.py -v       # zusätzlich jede Runde ausgeben

Testtag: Freitag, 11.12.2026. Im Kalender steht der Navigator-Termin ICE 316 ab Köln Hbf 9:43 (DEV_PROTO=reise);
die erfundene ÖPNV-Auskunft braucht für Köln 45 min. Fenster = 9:43 − 45 − 5 − 30 = 8:23 bis 9:58.
Takt 5 min wie bei Leon (Zug-Takt), „Sonst alle“ 15 min.

Geprüft:
  * vor 8:23 zeichnet das Dashboard nur alle 15 min neu (Bild-Cache), nicht alle 5
  * die erste Runde ab 8:23 zeichnet neu und zeigt die Karte – auch mitten im Ruhetakt (Cache-Kante)
  * im Fenster zeichnet jede Runde neu, die Karte steht dabei
  * nach 9:58 ist die Karte weg und der Takt wieder 15 min
  * Kalenderfahrten aus: nie eine Karte, immer 15 min (Gegenprobe)
  * der feste Zug (Einstellungen) bleibt, wenn die Kalenderfahrt abgewählt ist
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "dev"
INKYPI = Path(os.environ.get("INKYPI_DIR", ROOT.parent / "InkyPi")) / "src"
sys.path.insert(0, str(DEV))
sys.path.insert(0, str(INKYPI))
os.environ["DEV_PROTO"] = "reise"  # vor dem Start des Kalender-Servers

import render  # noqa: E402  (link_plugins, DevConfig, BASE_SETTINGS)

render.link_plugins(INKYPI)
os.chdir(INKYPI)

from PIL import Image  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
START = datetime(2026, 12, 11, 7, 30, tzinfo=TZ)  # Freitag
END = datetime(2026, 12, 11, 10, 40, tzinfo=TZ)
VERBOSE = "-v" in sys.argv
DRIFT = timedelta(seconds=7)

import mock_brightsky, mock_news, mock_radar, mock_luft, mock_pollen, mock_pegel, mock_bahn, mock_vrr  # noqa: E402,E401
mock_brightsky.install(START, "herbst")
mock_news.install(START, "normal")
mock_radar.install(START, "trocken")
mock_luft.install(START, "gut")
mock_pollen.install(START, "gut")
mock_pegel.install(START, "keine")
import mock_schnee  # noqa: E402
mock_schnee.install(START, "normal")
import mock_nina  # noqa: E402
mock_nina.install(START, "keine")
mock_bahn.install(START, "ok")
mock_vrr.install(START, "ruhig")
import caldav_server  # noqa: E402
url, user, password = caldav_server.start(START.date())

module = __import__("plugins.tagesdashboard.tagesdashboard", fromlist=["x"])
anfahrt = __import__("plugins.tagesdashboard.anfahrt", fromlist=["x"])
reise = __import__("plugins.tagesdashboard.reise", fromlist=["x"])
import mock_transitous  # noqa: E402
mock_transitous.install(START, anfahrt)
import mock_ziel, mock_pi  # noqa: E402,E401
mock_ziel.install(START)
mock_pi.install(START, "ok", __import__("plugins.tagesdashboard.pizustand", fromlist=["x"]))

clock = {"now": START}
module.Tagesdashboard.current_time = lambda self, tz: clock["now"].astimezone(tz)
plugin = module.Tagesdashboard({"id": "tagesdashboard"})
renders = []  # (Zeit, Karte oder None)


def fake_render(dimensions, html_file, css_file=None, template_params=None, *args, **kwargs):
    train = (template_params or {}).get("train")
    renders.append((clock["now"], train["label"] if train else None))
    return Image.new("RGB", tuple(dimensions), "white")


plugin.render_image = fake_render

BASE = dict(render.BASE_SETTINGS, nextcloudUrl=url, username=user, cfgVersion=str(module.CFG_VERSION),
            einkSnap="true", showWear="true", catEnabled="true", newsEnabled="false", quietMinutes="15",
            reiseEnabled="true", reiseLead="30", reiseBuffer="5")
fails = 0


def check(name, cond, detail=""):
    global fails
    fails += not cond
    print(("ok     " if cond else "FEHLER ") + name + ("" if cond else f"  {detail}"))


def play(extra):
    """Spielt InkyPi im 5-min-Takt von START bis END; liefert alle Runden als (Zeit, neu gezeichnet?, Karte)."""
    module._IMAGE_CACHE.clear()
    module._NIGHT_CACHE.clear()
    reise.forget()
    settings = dict(BASE, **extra)
    cfg = render.DevConfig((800, 480), "horizontal", {"NEXTCLOUD_APP_PASSWORD": password})
    cfg.values["plugin_cycle_interval_seconds"] = 300
    renders.clear()
    clock["now"], rounds = START, []
    while clock["now"] <= END:
        before = len(renders)
        plugin.generate_image(dict(settings), cfg)
        fresh = len(renders) > before
        rounds.append((clock["now"], fresh, renders[-1][1] if fresh else None))
        if VERBOSE:
            print(f"    {clock['now']:%H:%M:%S} {'neu ' + str(renders[-1][1]) if fresh else 'Cache'}")
        clock["now"] += timedelta(minutes=5) + DRIFT
    return rounds


def hm(h, m):
    return START.replace(hour=h, minute=m, second=0)


# ---------------------------------------------------------------- Kalenderfahrt an
rounds = play({})
before = [r for r in rounds if r[0] < hm(8, 22)]
inside = [r for r in rounds if hm(8, 23) <= r[0] <= hm(9, 58)]
after = [r for r in rounds if r[0] > hm(9, 58) + timedelta(minutes=1)]
check("vor dem Fenster: höchstens jede dritte Runde neu (15 min statt 5)",
      sum(r[1] for r in before) <= (len(before) + 2) // 3 + 1,
      f"{sum(r[1] for r in before)} von {len(before)}")
check("vor dem Fenster: keine Karte", not [r[2] for r in before if r[1] and r[2]])
first_in = next(r for r in rounds if r[0] >= hm(8, 22) + timedelta(seconds=30))
check("erste Runde ab 8:23 zeichnet neu, mitten im Ruhetakt", first_in[1])
check("… und zeigt die Karte ICE 316", first_in[2], "ICE 316")
check("im Fenster: jede Runde neu", all(r[1] for r in inside), [f"{r[0]:%H:%M}" for r in inside if not r[1]])
check("im Fenster: überall die Karte", all(r[2] == "ICE 316" for r in inside), [(f"{r[0]:%H:%M}", r[2]) for r in inside if r[2] != "ICE 316"])
check("nach 9:58: Karte weg", not [r[2] for r in after if r[1] and r[2]])
check("nach 9:58: wieder Ruhetakt", sum(r[1] for r in after) <= (len(after) + 2) // 3 + 1,
      f"{sum(r[1] for r in after)} von {len(after)}")

# ---------------------------------------------------------------- Gegenprobe: abgewählt
rounds = play({"reiseEnabled": "false"})
check("Gegenprobe Kalenderfahrten aus: nie eine Karte", not [r for r in rounds if r[2]])
check("Gegenprobe Kalenderfahrten aus: Ruhetakt durchgehend",
      sum(r[1] for r in rounds) <= (len(rounds) + 2) // 3 + 1, f"{sum(r[1] for r in rounds)} von {len(rounds)}")

# ---------------------------------------------------------------- fester Zug bleibt
rounds = play({"reiseEnabled": "false", "trainEnabled": "true", "trainStation": "Bonn Hbf", "trainLine": "RE 5",
               "trainTime": "08:04", "trainFrom": "07:30", "trainTo": "08:15", "trainTarget": "Düsseldorf Hbf",
               "trainFr": "true"})
check("fester Zug bei abgewählter Kalenderfahrt: Karte RE 5 im Fenster",
      any(r[2] == "RE 5" for r in rounds), True)

print("\nalles ok" if not fails else f"\n{fails} Fehler")
sys.exit(1 if fails else 0)
