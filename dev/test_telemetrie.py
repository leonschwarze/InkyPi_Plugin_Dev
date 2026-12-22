"""Telemetrie-Seite der Wartung ohne Rendern testen (seit 1.121).

  python dev/test_telemetrie.py

Geprüft wird (alles mit fester Uhr und Attrappen für /proc, /sys und vcgencmd):
  * Verlauf: Höchstwert je halbe Stunde, höchstens 48 Werte, Lücke statt Linie, Datei nur beim Wechsel der Halbstunde
  * Datei: überlebt einen Neustart, beschädigt = neu anfangen, ohne InkyPi-Konfiguration keine Datei
  * Pipeline: Mittel, Dauer des Displays aus den Änderungszeiten, unplausible Werte fallen weg
  * Zählwerk: gleiches Bild zählt nicht, Tage getrennt, geschriebene Bytes der Speicherkarte
  * Antwortzeiten: echte HTTP-Anfrage gegen einen lokalen Server, Median, Fehler, fremde Adressen zählen nicht
  * Prozessor: Takt, Spannung, Bits der Drosselung; ohne vcgencmd fehlt die Zeile
"""
import json
import os
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
paket = types.ModuleType("tagesdashboard")
paket.__path__ = [str(ROOT / "tagesdashboard")]
sys.modules["tagesdashboard"] = paket
from tagesdashboard import telemetrie as tm  # noqa: E402

NOW = datetime(2026, 11, 24, 19, 0, 10, tzinfo=ZoneInfo("Europe/Berlin"))
fehler = 0


def check(ok, text):
    global fehler
    print(("ok      " if ok else "FEHLER  ") + text)
    fehler += not ok


def lesen(temp=50, last=0.5, frei=250000):
    return {"/sys/class/thermal/thermal_zone0/temp": f"{temp * 1000}\n", "/proc/loadavg": f"{last} 0.4 0.3 1/99 5\n",
            "/proc/meminfo": f"MemTotal:  500000 kB\nMemFree: 1 kB\nMemAvailable: {frei} kB\n"}.get


tmp = tempfile.mkdtemp(prefix="telemetrie-")
datei = os.path.join(tmp, tm.FILE)

# ---------------------------------------------------------------- Verlauf und Datei
tm.reset()
tm.beobachten(NOW, datei, lesen(50))
tm.beobachten(NOW + timedelta(minutes=5), datei, lesen(61, 1.5, 100000))
tm.beobachten(NOW + timedelta(minutes=9), datei, lesen(48))
check(len(tm._buckets) == 1 and (tm._buckets[0]["temp"], tm._buckets[0]["load"], tm._buckets[0]["ram"]) == (61, 1.5, 80),
      f"Höchstwert je halbe Stunde ({tm._buckets})")
check(not os.path.exists(datei), "innerhalb der Halbstunde wird nichts auf die Karte geschrieben")
check(tm.verlauf(NOW, lesen()) is None, "ein einzelner Wert ist noch keine Kurve")
tm.beobachten(NOW + timedelta(minutes=30), datei, lesen(50))
check(os.path.exists(datei) and os.listdir(tmp) == [tm.FILE], "Halbstunde vorbei: eine Datei, keine Reste")
stand = os.stat(datei).st_mtime_ns
for m in range(31, 59, 3):
    tm.beobachten(NOW + timedelta(minutes=m), datei, lesen(50))
check(os.stat(datei).st_mtime_ns == stand, "bis zum nächsten Wechsel kein weiterer Schreibvorgang")
for i in range(2, 80):
    tm.beobachten(NOW + timedelta(minutes=30 * i), datei, lesen(50 + i % 5))
check(len(tm._buckets) == 48, "nie mehr als 48 Werte")
check(os.path.getsize(datei) < 5000, f"Datei bleibt klein ({os.path.getsize(datei)} Byte)")
tm.reset()
spaeter = NOW + timedelta(minutes=30 * 80)
tm.beobachten(spaeter, datei, lesen(50))
check(len(tm._buckets) == 48, f"nach einem Neustart ist der Verlauf wieder da ({len(tm._buckets)})")
v = tm.verlauf(spaeter, lesen(72))
check([k["name"] for k in v] == ["CPU", "LAST", "RAM"] and v[0]["jetzt"] == "72 °C" and v[0]["pfad"].count("M") == 1, "drei Kurven ohne Lücke")
tm.beobachten(spaeter + timedelta(hours=3), datei, lesen(75))
check([s["wert"] for s in v[0]["skala"]] == [30, 50, 70, 90] and v[0]["grenze"] == v[0]["skala"][2]["y"], "Temperatur: Skala 30–90 °C, Warngrenze genau auf 70")
check([s["wert"] for s in v[1]["skala"]] == [0, 1, 2] and v[1]["skala"][0]["y"] == 24 and v[1]["skala"][-1]["y"] == 0, "Last: Skala 0–2, solange das reicht")
tm._buckets[-1]["load"] = 5.0
check([s["wert"] for s in tm.verlauf(spaeter + timedelta(hours=3), lesen())[1]["skala"]] == [0, 4, 8], "Last 5: Skala wächst auf 8")
u = tm.uhrzeiten(NOW.replace(hour=19, minute=12))
check([x["uhr"] for x in u] == [0, 6, 12, 18] and u[0]["x"] == 20.0 and u[-1]["x"] == 95.0, f"Zeitachse um 19:12 ({u})")
check([x["uhr"] for x in tm.uhrzeiten(NOW.replace(hour=6, minute=0))] == [12, 18, 0, 6], "6:00: die eigene Stunde steht rechts, links am Rand keine")
v = tm.verlauf(spaeter + timedelta(hours=3), lesen())
check(v[0]["pfad"].count("M") == 2 and v[0]["bad"] and v[0]["max"] == "75 °C", "Pause: Lücke statt Linie; ab 70 °C rot")
check(tm.verlauf(spaeter + timedelta(days=3), lesen()) is None, "Werte älter als 24 h zählen nicht")
for inhalt in ("", '{"buckets": [', "[]", '{"buckets": [1, {"t": "x"}], "draws": [{}], "count": 5}'):
    tm.reset()
    with open(datei, "w", encoding="utf-8") as f:
        f.write(inhalt)
    tm.beobachten(NOW, datei, lesen())
    check(len(tm._buckets) == 1, f"beschädigte Datei {inhalt[:14]!r}: neu anfangen")
tm.reset()
tm.beobachten(NOW, None, lambda p: None)
check(tm._buckets[0]["temp"] is None and tm.verlauf(NOW, lambda p: None) is None, "nichts lesbar: kein Fehler, keine Kurve")
check(tm.pfad(types.SimpleNamespace()) is None, "ohne InkyPi-Konfiguration keine Datei")

# ---------------------------------------------------------------- Pipeline, Display, Zählwerk
tm.reset()
cfg = types.SimpleNamespace(config_file=os.path.join(tmp, "device.json"), current_image_file=os.path.join(tmp, "current.png"))
A, B = Image.new("RGB", (8, 8), "white"), Image.new("RGB", (8, 8), "black")


def runde(bild, display=None, daten=4.0):
    """Ein Takt wie InkyPi: zeichnen, Bilddatei ablegen, Display, device.json."""
    tm.vorher(NOW, cfg)
    tm.zeichnung(NOW, daten, 12.0, 2.0)
    tm.nachher(NOW, bild, cfg)
    if display is not None:
        t = time.time()
        for p, zeit in ((cfg.current_image_file, t), (cfg.config_file, t + display)):
            with open(p, "w", encoding="utf-8") as f:
                f.write("{}")
            os.utime(p, (zeit, zeit))


check(tm.pipeline(NOW) is None, "noch nichts gezeichnet: kein Balken")
runde(A, 39.0)
check([s["sek"] == "–" for s in tm.pipeline(NOW)["stufen"]] == [False, False, False, True], "Display fehlt, solange es nicht gemessen ist")
tm.vorher(NOW, cfg)
p = tm.pipeline(NOW)
check(p["gesamt"] == "57,0 s" and p["stufen"][3]["sek"] == "39,0 s", f"Display aus den Änderungszeiten ({p['gesamt']})")
runde(B, 900.0, daten=6.0)
tm.vorher(NOW, cfg)
p = tm.pipeline(NOW)
check(p["stufen"][3]["sek"] == "–" and p["stufen"][0]["mittel"] == "5,0 s", "15 min sind keine Displayzeit: weggelassen; Mittel der Daten 5,0 s")
runde(B)
runde(B)
z = {r["name"]: r["wert"] for r in tm.zaehlwerk(NOW, lambda p: None)}
check(z == {"Bilder heute": "2", "Bilder seit Start": "2"}, f"gleiches Bild zählt nicht ({z})")
tm.nachher(NOW + timedelta(days=1), A, cfg)
z = {r["name"]: r["wert"] for r in tm.zaehlwerk(NOW + timedelta(days=1), lambda p: " 179 0 mmcblk0 1 1 1 1 1 1 2000000 1 0 1 1\n 179 1 mmcblk0p1 1 1 1 1 1 1 9 1\n", 2 * 86400)}
check(z == {"Bilder heute": "1", "Bilder seit Start": "3", "SD geschrieben": "1,0 GB", "SD pro Tag": "≈ 512 MB"}, f"neuer Tag, Sektoren zu 512 Byte ({z})")
tm.nachher(NOW, None, cfg)
tm.vorher(NOW, types.SimpleNamespace())
check(True, "kein Bild oder fremde Konfiguration: kein Absturz")

# ---------------------------------------------------------------- Antwortzeiten


class Antwort(BaseHTTPRequestHandler):
    def do_GET(self):
        time.sleep(0.05)
        self.send_response(503 if "kaputt" in self.path else 200)
        self.end_headers()

    def log_message(self, *a):
        pass


server = HTTPServer(("127.0.0.1", 0), Antwort)
threading.Thread(target=server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{server.server_port}/"
os.environ["NO_PROXY"] = "127.0.0.1"
tm.reset()
tm.messung_einschalten()
huelle = requests.sessions.Session.send
tm._installiert = False
tm.messung_einschalten()
check(requests.sessions.Session.send is huelle, "zweimal einschalten: nur eine Stoppuhr")
check(requests.Session().get(url).status_code == 200 and tm.antworten(5) == ([], 0), "unbekannte Adresse wird nicht gezählt")
tm.name_url(url, "Kalender")
requests.Session().get(url)
a = tm.antworten(5)[0]
check(len(a) == 1 and a[0]["name"] == "Kalender" and 45 <= int(a[0]["text"].split()[0]) < 1000 and not a[0]["bad"], f"echte Anfrage gemessen ({a})")
requests.Session().get(url + "kaputt")
check(tm.antworten(5)[0][0]["text"] == "Fehler", "Antwort 503: „Fehler“")
server.shutdown()
server.server_close()
try:
    requests.Session().get(url, timeout=1)
    check(False, "Verbindungsfehler wird durchgereicht")
except requests.ConnectionError:
    check(tm.antworten(5)[0][0]["bad"], "Verbindungsfehler wird durchgereicht und gezählt")
tm.reset()
for ms in (100, 9000, 120, 110, 130):
    tm._notieren("https://api.brightsky.dev/weather?lat=1", ms, True)
for host, ms in (("warnung.bund.de", 3000), ("xkcd.com", 50), ("celestrak.org", 70)):
    tm._notieren(f"https://{host}/", ms, True)
z, mehr = tm.antworten(3)
check([(x["name"], x["text"]) for x in z] == [("NINA", "3,0 s"), ("Wetter DWD", "120 ms"), ("ISS", "70 ms")] and mehr == 1 and z[0]["bad"], "Median, langsamste zuerst, Rest gezählt")
check(tm.antworten(5, time.time() + 7 * 3600) == ([], 0), "nach 6 h ohne Abruf verschwindet die Quelle")
tm.name_url("", "x"), tm.name_url("http://[kaputt", "x"), tm._notieren(None, 1, True)
check(True, "kaputte Adressen werfen nie")


# ---------------------------------------------------------------- Prozessor und ganze Seite
def pi(throttled):
    return lambda cmd, timeout=3: {"arm": "frequency(48)=600000000\n", "core": "volt=1.2000V\n", "get_throttled": f"throttled={throttled}\n"}.get(cmd[-1])


def drossel(bits):
    return next((r["wert"], r["bad"]) for r in tm.prozessor(lambda p: None, pi(bits)) if r["name"] == "Drosselung")


check([(r["name"], r["wert"]) for r in tm.prozessor({"/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq": "1400000\n"}.get, pi("0x0"))]
      == [("Takt", "600/1400 MHz"), ("Kernspannung", "1,20 V"), ("Drosselung", "keine")], "Takt, Spannung, keine Drosselung")
check(drossel("0x80008") == ("jetzt: Hitze", True) and drossel("0x80000") == ("war: Hitze", True) and drossel("0x50000") == ("war: Strom", True)
      and drossel("0x50005") == ("jetzt: Strom", True), "Bits der Drosselung: jetzt/war, Hitze/Strom")
check(tm.prozessor(lambda p: None, lambda c, timeout=3: None) == [], "kein Raspberry Pi: keine Behauptung")
tm.reset()
s = tm.build(NOW, "1.122", None, lambda p: 1 / 0, lambda c, timeout=3: 1 / 0)
check(s["pipeline"] is None and s["pi"] == [] and s["bilder"] == [] and [t["title"] for t in s["tasten"]] == ["Neu zeichnen", "Protokoll", "Wartung", "Schließen"], "alles scheitert: die Seite steht trotzdem")
json.dumps(s)
print(f"\n{fehler} Fehler" if fehler else "\nAlles ok.")
sys.exit(1 if fehler else 0)
