"""Hilfsbild und Zustandsdatei im Dashboard (Taste A „neu zeichnen“, Taste D „Hilfsbild“).

  python dev/test_hilfsbild.py

Ruft das echte generate_image auf (render_image ist ersetzt und merkt sich nur die Aufrufe) und prüft:
  * check(): Zähler, Hilfsbild, Ablauf, Nacht, kaputte Datei
  * Ohne Datei ändert sich nichts: zweite Runde in der Ruhezeit kommt aus dem Bild-Cache
  * Gegenprobe (der Fehler, den die Datei behebt): ohne check() bliebe der Tastendruck im Cache hängen
  * Neuer Zähler → beide Caches werden übersprungen, danach wieder Cache
  * Hilfsbild: wird gezeichnet, steht nicht im Bild-Cache, danach einmal frisch gezeichnet
  * Nacht: kein Hilfsbild, Nachtbild bleibt eingefroren, auch bei neuem Zähler
  * Protokoll (seit 1.119): B auf der Wartung, Filter und Seite aus der Datei, Vorrang, Ablauf, nie im Cache, nachts nichts
  * Nachtfenster-Standardwerte des Dienstes = Standardwerte des Dashboards (kein Auseinanderlaufen)
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "dev"
INKYPI = Path(os.environ.get("INKYPI_DIR", ROOT.parent / "InkyPi")) / "src"
sys.path.insert(0, str(DEV))
sys.path.insert(0, str(INKYPI))
sys.path.insert(0, str(ROOT / "tasten"))

import render  # noqa: E402

render.link_plugins(INKYPI)
os.chdir(INKYPI)

from PIL import Image  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
START = datetime(2026, 11, 17, 10, 0, tzinfo=TZ)  # Dienstag
fails = 0


def check(cond, msg):
    global fails
    print(("ok    " if cond else "FEHLER") + " " + msg)
    if not cond:
        fails += 1


import mock_brightsky, mock_news, mock_radar, mock_luft, mock_pollen, mock_pegel, mock_bahn, mock_vrr  # noqa: E402,E401
import mock_schnee, mock_nina  # noqa: E402,E401
mock_brightsky.install(START, "herbst")
mock_news.install(START, "normal")
mock_radar.install(START, "trocken")
mock_luft.install(START, "gut")
mock_pollen.install(START, "gut")
mock_pegel.install(START, "keine")
mock_schnee.install(START, "normal")
mock_nina.install(START, "keine")
mock_bahn.install(START, "ok")
mock_vrr.install(START, "ruhig")
import caldav_server  # noqa: E402
url, user, password = caldav_server.start(START.date())

module = __import__("plugins.tagesdashboard.tagesdashboard", fromlist=["x"])
hb = __import__("plugins.tagesdashboard.hilfsbild", fromlist=["x"])
import mock_ziel, mock_pi  # noqa: E402,E401  (erst nach den anderen Mocks: mock_ziel merkt sich beim Import das bisherige get)
mock_ziel.install(START)
mock_pi.install(START, "ok", __import__("plugins.tagesdashboard.pizustand", fromlist=["x"]))

clock = {"now": START}
module.Tagesdashboard.current_time = lambda self, tz: clock["now"].astimezone(tz)
plugin = module.Tagesdashboard({"id": "tagesdashboard", "version": "9.99"})
calls = []   # (Zeit, params) je Zeichnen


def fake_render(dimensions, html, css, params):
    calls.append((clock["now"], params))
    return Image.new("RGB", tuple(dimensions), "white")


plugin.render_image = fake_render
TMP = Path(tempfile.mkdtemp(prefix="hilfsbild-"))
STATE = TMP / "tasten_zustand.json"
hb.state_path = lambda device_config: str(STATE)

BASE = dict(render.BASE_SETTINGS, nextcloudUrl=url, username=user, cfgVersion=str(module.CFG_VERSION),
            einkSnap="true", trainEnabled="false", quietMinutes="30")


def cfg():
    c = render.DevConfig((800, 480), "horizontal", {"NEXTCLOUD_APP_PASSWORD": password})
    c.values["plugin_cycle_interval_seconds"] = 5 * 60
    return c


def state(**kw):
    import json
    STATE.write_text(json.dumps(dict({"v": 1}, **kw)))


def fresh():
    module._IMAGE_CACHE.clear()
    module._NIGHT_CACHE.clear()
    hb.reset()
    calls.clear()
    if STATE.exists():
        STATE.unlink()


def go(minutes=0, extra=None):
    clock["now"] = clock["now"] + timedelta(minutes=minutes)
    n = len(calls)
    plugin.generate_image(dict(BASE, **(extra or {})), cfg())
    if len(calls) == n:
        return "cache"
    return next((k for k in ("hilfe", "protokoll", "telemetrie") if k in calls[-1][1]), "neu")


# ---------------------------------------------------------------- check() einzeln
now = START
hb.reset()
check(hb.check(str(TMP / "gibtsnicht.json"), now) == (False, False), "check: ohne Datei weder Hilfsbild noch frisch")
state(neu=1)
check(hb.check(str(STATE), now) == (False, True), "check: erster Blick auf einen Zähler → frisch (Neustart des Prozesses)")
check(hb.check(str(STATE), now) == (False, False), "check: derselbe Zähler → nicht noch einmal")
state(neu=2)
check(hb.check(str(STATE), now) == (False, True), "check: Zähler +1 → frisch")
state(neu=2, hilfe_bis=now.timestamp() + 60)
check(hb.check(str(STATE), now) == (True, False), "check: hilfe_bis in der Zukunft → Hilfsbild")
check(hb.check(str(STATE), now + timedelta(seconds=61)) == (False, True), "check: abgelaufen → aus und einmal frisch")
check(hb.check(str(STATE), now + timedelta(seconds=62)) == (False, False), "check: danach wieder normal")
state(neu=3, hilfe_bis=now.timestamp() + 60)
check(hb.check(str(STATE), now, night=True) == (False, False), "check: nachts weder Hilfsbild noch frisch")
state(neu=4)
check(hb.check(str(STATE), now) == (False, True), "check: nachts verpasster Zähler 3 wird nicht nachgeholt, 4 gilt am Tag")
for bad in ("{kaputt", "[1]", '{"hilfe_bis": "bald", "neu": "x"}', '{"hilfe_bis": true}'):
    STATE.write_text(bad)
    hb.reset()
    r = hb.check(str(STATE), now)
    check(r[0] is False, f"check: Unsinn in der Datei ({bad[:18]}) → kein Hilfsbild")

# ---------------------------------------------------------------- Cache ohne Datei
fresh()
check([go(), go(5), go(5), go(5)] == ["neu", "cache", "cache", "cache"], "ohne Zustandsdatei: Ruhetakt wie bisher (Bild-Cache)")

# Gegenprobe: Ohne die Datei bliebe ein Tastendruck unsichtbar
fresh()
orig = hb.pruefen   # seit 1.56 ruft das Dashboard pruefen() auf (check() ist nur noch die Hilfsbild-Hülle darum)
go()
hb.pruefen = lambda *a, **k: (None, False)
state(neu=1)
check(go(5) == "cache", "Gegenprobe: ohne pruefen() bliebe der Druck von A im Bild-Cache hängen (der Fehler aus der Recherche)")
hb.pruefen = orig

# ---------------------------------------------------------------- Taste A
fresh()
go()
check(go(5) == "cache", "vor dem Druck: Cache")
state(neu=1)
check(go(1) == "neu", "A: Zähler geändert → neu gezeichnet, obwohl der Cache noch gültig wäre")
check(go(1) == "cache", "danach wieder Cache (kein Dauerfeuer)")
state(neu=2)
check(go(1) == "neu", "A ein zweites Mal → wieder neu")

# ---------------------------------------------------------------- Taste D
fresh()
go()
state(neu=1, hilfe_bis=clock["now"].timestamp() + 180)
check(go(1) == "hilfe", "D: Hilfsbild gezeichnet")
hp = calls[-1][1]["hilfe"]
check(hp["version"] == "9.99" and [t["letter"] for t in hp["tasten"]] == list("ABCD"), "D: Version und vier Tasten in der Wartung")
check(hp["tasten"][1]["title"] == "Wetter groß", "D: Tasten-Dienst ohne Protokoll → die Leiste verspricht es auch nicht")
state(neu=1, dienst="1.6", hilfe_bis=clock["now"].timestamp() + 180)
go()
check(calls[-1][1]["hilfe"]["tasten"][1]["title"] == "Protokoll", "D: Tasten-Dienst 1.6 → „B Protokoll“")
quellen = [t["name"] for t in calls[-1][1]["hilfe"]["tests"]]
check(any("Wetter" in q or "Datenquellen" in q for q in quellen), f"D: Datenquellen der letzten echten Runde im Selbsttest ({quellen})")
check(go(1) == "hilfe", "D: weitere Runde im Hilfsbild zeichnet wieder (kein Cache – der Pi-Zustand ändert sich)")
state(neu=2, hilfe_bis=0)
check(go(1) == "neu", "D schließt: Dashboard frisch, nicht das Hilfsbild aus dem Cache")
check("hilfe" not in calls[-1][1], "nach dem Schließen ist es das Dashboard")
check(go(1) == "cache", "danach wieder Cache")

# Hilfsbild läuft ab, ohne dass der Dienst den Zähler anhebt (Dienst gestorben)
fresh()
go()
state(hilfe_bis=clock["now"].timestamp() + 60)
go(0.5)
check(go(2) == "neu" and "hilfe" not in calls[-1][1], "Ablauf ohne Dienst: Dashboard wieder da, einmal frisch")

# Hilfsbild landet nie im Cache
fresh()
state(hilfe_bis=clock["now"].timestamp() + 600)
go()
state(hilfe_bis=0)
check(go(1) == "neu" and "hilfe" not in calls[-1][1], "Hilfsbild als erste Runde: danach kommt nicht das Hilfsbild aus dem Cache")

# ---------------------------------------------------------------- Nacht
NACHT = dict(nightEnabled="true", nightFrom="23:00", nightTo="06:00", nightFreeze="true", cfgVersion=str(module.CFG_VERSION))
fresh()
clock["now"] = START.replace(hour=0, minute=30)
check(go(0, NACHT) == "neu", "Nacht: erstes Nachtbild")
state(neu=1, hilfe_bis=clock["now"].timestamp() + 180)
check(go(15, NACHT) == "cache", "Nacht: weder Hilfsbild noch neues Bild, der Cache bleibt")
check(all("hilfe" not in p for _, p in calls), "Nacht: Hilfsbild nie gezeichnet")
clock["now"] = START.replace(hour=6, minute=5)
state(neu=1, hilfe_bis=0)
check(go(0, NACHT) == "neu", "Morgens ist alles normal")

# ---------------------------------------------------------------- Protokoll (seit 1.119)
fresh()
clock["now"] = START
go()
bis = clock["now"].timestamp() + 180
state(dienst="1.6", hilfe_bis=bis, protokoll_bis=bis, protokoll_filter="warn", protokoll_seite=3, protokoll_ab=bis - 180)
check(hb.protokoll_wunsch(str(STATE)) == {"filter": "warn", "seite": 3, "ab": bis - 180}, "Protokoll: Filter, Seite, Zeitpunkt aus der Datei")
check(go(1) == "protokoll", "Protokoll geht der Wartung vor")
check(calls[-1][1]["protokoll"]["warn"] is True and [t["letter"] for t in calls[-1][1]["protokoll"]["tasten"]] == list("ABCD"),
      "Protokoll: Filter kommt an, Tastenleiste da")
check(go(1) == "protokoll", "Protokoll: nie aus dem Cache")
check(go(2) == "neu" and go(1) == "cache", "Protokoll abgelaufen: einmal frisch, dann wieder Cache")
state(protokoll_filter="Quatsch", protokoll_seite="x", protokoll_ab=True)
check(hb.protokoll_wunsch(str(STATE)) == {"filter": "alle", "seite": 1, "ab": None}, "Protokoll: Unsinn in der Datei → alles, Seite 1")
for v, soll in (("1.6", True), ("1.10", True), ("2.0", True), ("1.5", False), (None, False), ("x", False)):
    state(dienst=v)
    check(hb.protokoll_moeglich(str(STATE)) is soll, f"Protokoll möglich mit Dienst {v}: {soll}")
fresh()
clock["now"] = START.replace(hour=0, minute=30)
go(0, NACHT)
state(protokoll_bis=clock["now"].timestamp() + 180)
check(go(1, NACHT) == "cache", "Protokoll: nachts nichts")

# ---------------------------------------------------------------- Telemetrie (seit 1.121)
fresh()
clock["now"] = START
go()
state(dienst="1.7", telemetrie_bis=clock["now"].timestamp() + 180)
check(go(1) == "telemetrie" and go(1) == "telemetrie", "Telemetrie: eigene Seite, nie aus dem Cache")
t = calls[-1][1]["telemetrie"]
check(t["pipeline"] and len(t["pipeline"]["segmente"]) >= 3, f"Telemetrie: die Zeichnung davor ist gemessen ({t['pipeline']})")
check(go(2) == "neu" and go(1) == "cache", "Telemetrie abgelaufen: einmal frisch, dann wieder Cache")
for v, soll in (("1.7", True), ("1.6", False), (None, False)):
    state(dienst=v)
    check(hb.telemetrie_moeglich(str(STATE)) is soll, f"Telemetrie möglich mit Dienst {v}: {soll}")

# ---------------------------------------------------------------- Standardwerte gleich
import tasten  # noqa: E402
d = module.Tagesdashboard.DEFAULTS if hasattr(module.Tagesdashboard, "DEFAULTS") else getattr(module, "DEFAULTS")
for k, v in tasten.NIGHT_DEFAULTS.items():
    check(d.get(k) == v, f"Dienst und Dashboard: Standard {k} = {v}")

# ---------------------------------------------------------------- Pi-Updates aus der Datei (seit 1.55)
hd = __import__("plugins.tagesdashboard.hilfsdaten", fromlist=["x"])
APT_AUS = ("Inst a [1] (2 Debian-Security:12/stable-security [arm64])\nInst b [1] (2 Debian:12/stable [arm64])\n"
           "2 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.\n")
apt_calls = []
orig_run, orig_bg = hd._run, hd.APT_HINTERGRUND


def apt_run(cmd, timeout=3):
    if "apt-get" in cmd:
        apt_calls.append(cmd)
        return APT_AUS
    return orig_run(cmd, timeout)


hd._run, hd.APT_HINTERGRUND = apt_run, False
hd._apt_zuletzt.clear()
fresh()
clock["now"] = START
c = cfg()
c.config_file = str(TMP / "device.json")
APT_PFAD = TMP / hd.APT_DATEI
plugin.generate_image(dict(BASE), c)
check(APT_PFAD.exists() and len(apt_calls) == 1, "Pi-Updates: das normale Zeichnen stößt die Abfrage an, Ergebnis steht in der Datei")
import json as _json  # noqa: E402
check(_json.loads(APT_PFAD.read_text())["n"] == 2, "Pi-Updates: Datei enthält die Zahl (2)")
state(neu=9, hilfe_bis=clock["now"].timestamp() + 60)
plugin.generate_image(dict(BASE), c)
upd = [f"{x['name']}: {x['wert']}" for x in calls[-1][1]["hilfe"]["updates"]]
check("hilfe" in calls[-1][1] and "Raspberry Pi: 2 offen" in upd and "davon Sicherheit: 1" in upd, f"Pi-Updates: Hilfsbild zeigt die Zahl aus der Datei ({upd})")
check(len(apt_calls) == 1, "Pi-Updates: Taste D fragt apt nicht noch einmal")
c2 = cfg()   # ohne config_file (Entwicklungsrechner): keine Abfrage, keine Zeile
n = len(apt_calls)
fresh(); clock["now"] = START
plugin.generate_image(dict(BASE), c2)
check(len(apt_calls) == n, "Pi-Updates: ohne InkyPi-Konfiguration keine Abfrage")
hd._run, hd.APT_HINTERGRUND = orig_run, orig_bg
hd._apt_zuletzt.clear()

print()
print("Alles ok." if not fails else f"{fails} Fehler.")
sys.exit(1 if fails else 0)
