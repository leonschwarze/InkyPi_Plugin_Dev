"""Telemetrie-Seite der Wartung (seit 1.121; Taste C auf der Startseite der Wartung).

Seit 1.122 ein Schaltplan von links nach rechts, darunter die Kurven. Alles gemessen – was der Pi nicht verrät, fehlt
oder steht als „–“ da:

  DATENQUELLEN    wie lange sie zuletzt gebraucht haben (HTTP-Anfragen, gemessen beim Senden)
  RASPBERRY PI    Takt, Kernspannung, Drosselung, Regler, auf die Speicherkarte geschrieben
  BILD            Dauer der letzten Zeichnung: Daten, Browser, Farben, Display (darunter das Mittel der letzten zehn),
                  am Display die Bildwechsel heute und seit Start
  Kurven          CPU-Temperatur, Last und Arbeitsspeicher über 24 Stunden, Höchstwert je halbe Stunde, mit Skala

**Bildwechsel** zählt wie InkyPi: Nur wenn sich die Pixel gegenüber dem letzten Bild ändern, zeichnet das Display neu.
**Display:** Das Plugin ist fertig, bevor das Display anfängt. InkyPi legt das Bild vorher als Datei ab
(current_image_file) und schreibt danach device.json; der Abstand der beiden Änderungszeiten ist die Dauer. Gelesen
wird er beim nächsten Aufruf, denn jeder Aufruf schreibt device.json neu.

**Speicher und Speicherkarte (Pi 3 A+ mit 200 MB Limit):** Der Verlauf sind höchstens 48 Halbstunden-Werte (wenige
Kilobyte). Beobachtet wird vor und nach jedem Aufruf von generate_image (nur Lesen aus /proc und /sys). Auf
die Karte geschrieben wird nur, wenn eine Halbstunde zu Ende ist: höchstens 48 Mal am Tag, eine Datei von rund
4 kB, atomar (Nebendatei + os.replace). Nach einem Neustart steht der Verlauf also wieder da; es fehlt höchstens
die laufende Halbstunde.

Alles hier wirft nie. Zugriffe auf Dateien und Programme laufen über `read` und `run` (Vorgabe hilfsdaten._read und
_run, erst beim Aufruf nachgeschlagen, damit Tests sie ersetzen können).
"""
import hashlib
import json
import logging
import os
import re
import threading
import time as _time
from collections import deque
from datetime import datetime, timedelta
from urllib.parse import urlsplit

try:
    from . import hilfsdaten
except ImportError:  # Tests importieren die Module ohne Paket
    import hilfsdaten

logger = logging.getLogger(__name__)

FILE = "tagesdashboard_telemetrie.json"
BUCKET = 1800            # Sekunden je Verlaufswert (halbe Stunde)
HOURS = 24
MAX_BUCKETS = HOURS * 3600 // BUCKET
KEEP_DRAWS = 10          # so viele Zeichnungen für das Mittel
DISPLAY_MAX = 180        # s; mehr kann kein Display brauchen – dann gehörte die Änderung nicht dazu
KEEP_DAYS = 8            # so viele Tage Zählwerk in der Datei
HOST_MAX_AGE = 6 * 3600  # ältere Abrufe zeigt die Seite nicht mehr (die Quelle wurde länger nicht gebraucht)
TEILE = ("daten", "browser", "farben", "display")
SLOW_MS = 3000           # ab hier rot
ZEILEN = 5              # Datenquellen im Schaltplan; die sechste Zeile sagt, wie viele noch dazukommen
TEMP_RED = 70            # wie diagnose.TEMP_ROT
TEMP_SKALA = (30, 50, 70, 90)   # °C an der Kurve; die Warngrenze liegt auf einer Linie
RAM_RED = 92             # wie diagnose.RAM_ROT
KURVE_B, KURVE_H = 100, 24   # viewBox der Kurven (im Template)

# Bekannte Hosts -> Name auf der Seite. Kalender und Nachrichten kommen dazu (name_url).
HOST_NAMES = {
    "api.brightsky.dev": "Wetter DWD", "opendata.dwd.de": "DWD Daten", "apis.deutschebahn.com": "Bahn OpenBoards",
    "iris.noncd.db.de": "Bahn IRIS", "api.transitous.org": "Transitous", "openservice-test.vrr.de": "VRR Strecke",
    "warnung.bund.de": "NINA", "data.sensor.community": "Luft Sensoren", "luftdaten.umweltbundesamt.de": "Luft UBA",
    "services.swpc.noaa.gov": "Polarlicht", "api.open-meteo.com": "Schnee", "geocoding-api.open-meteo.com": "Ortssuche",
    "www.pegelonline.wsv.de": "Pegel", "celestrak.org": "ISS", "xkcd.com": "xkcd", "tile.openstreetmap.org": "Karte OSM",
}

_lock = threading.RLock()
_path = None
_geladen = False
_buckets = []            # [{"t": Beginn (Unix), "temp", "load", "ram"}] – Höchstwerte der Halbstunde, älteste zuerst
_draws = deque(maxlen=KEEP_DRAWS)   # [{"at", "daten", "browser", "farben", "display"}], Sekunden
_count = {}              # "JJJJ-MM-TT" -> Bildwechsel
_start_count = 0         # seit dem Start von InkyPi
_hosts = {}              # Host -> {"name", "ms", "recent", "ok", "t"}
_extra_names = {}
_hash = None             # Prüfsumme des zuletzt gelieferten Bildes
_wartet = None           # (Zeitpunkt der Übergabe an InkyPi, Eintrag in _draws oder None): Display noch zu messen
_neu = None              # Eintrag in _draws aus dem laufenden Aufruf
_installiert = False


# ---------------------------------------------------------------------------------------------- Datei
def pfad(device_config):
    """Datei neben InkyPis device.json; ohne InkyPi-Konfiguration (Entwicklungsrechner) None: nur im Speicher."""
    cfg = getattr(device_config, "config_file", None)
    return os.path.join(os.path.dirname(cfg), FILE) if isinstance(cfg, str) and cfg else None


def _zahl(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _laden(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return
        b = [x for x in data.get("buckets", []) if isinstance(x, dict) and _zahl(x.get("t"))][-MAX_BUCKETS:]
        _buckets[:] = [{k: x.get(k) if _zahl(x.get(k)) else None for k in ("t", "temp", "load", "ram")} for x in b]
        _draws.clear()
        for d in data.get("draws", []):
            if isinstance(d, dict) and _zahl(d.get("at")) and _zahl(d.get("browser")):
                _draws.append({k: d.get(k) if _zahl(d.get(k)) else None for k in ("at",) + TEILE})
        c = data.get("count")
        _count.clear()
        if isinstance(c, dict):
            _count.update({k: int(v) for k, v in c.items() if isinstance(k, str) and _zahl(v)})
    except (OSError, ValueError):
        pass  # fehlt oder beschädigt: neu anfangen


def _schreiben(path):
    """Atomar; ein Fehler (Karte voll, schreibgeschützt) kostet nichts als diese Zeile im Journal."""
    tage = sorted(_count)[-KEEP_DAYS:]
    data = {"v": 1, "buckets": _buckets[-MAX_BUCKETS:], "draws": list(_draws), "count": {k: _count[k] for k in tage}}
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError as exc:
        logger.warning("Telemetrie: Datei nicht geschrieben (%s)", exc)
        try:
            os.unlink(tmp)
        except OSError:
            pass


def _init(path):
    global _path, _geladen
    if path and (not _geladen or path != _path):
        _path, _geladen = path, True
        _laden(path)


# ---------------------------------------------------------------------------------------------- Beobachten
def _messen(read):
    """{"temp": °C, "load": 1-min-Last, "ram": % belegt}; was fehlt, fehlt."""
    out = {}
    try:
        out["temp"] = int(read("/sys/class/thermal/thermal_zone0/temp")) / 1000
    except (TypeError, ValueError):
        pass
    try:
        out["load"] = float(read("/proc/loadavg").split()[0])
    except (AttributeError, IndexError, ValueError):
        pass
    try:
        mem = dict(re.findall(r"^(\w+):\s+(\d+) kB", read("/proc/meminfo"), re.M))
        out["ram"] = (1 - int(mem["MemAvailable"]) / int(mem["MemTotal"])) * 100
    except (TypeError, KeyError, ZeroDivisionError):
        pass
    return out


def beobachten(now, path=None, read=None):
    """Einen Messpunkt in die laufende Halbstunde einrechnen (Höchstwert). Ist die Halbstunde zu Ende, wandert sie in
    die Datei. Wirft nie."""
    try:
        read = read or hilfsdaten._read
        werte = _messen(read)
        ts = now.timestamp()
        start = int(ts // BUCKET) * BUCKET
        with _lock:
            _init(path)
            fertig = False
            if not _buckets or _buckets[-1]["t"] != start:
                fertig = bool(_buckets)
                _buckets.append({"t": start, "temp": None, "load": None, "ram": None})
                del _buckets[:-MAX_BUCKETS]
            b = _buckets[-1]
            for k, v in werte.items():
                b[k] = round(v, 2) if b[k] is None or v > b[k] else b[k]
            if fertig and _path:   # die Halbstunde davor ist fertig → jetzt auf die Karte (samt Zählwerk und Zeichnungen)
                _schreiben(_path)
    except Exception:  # Zusatz: nie das Bild kosten
        logger.exception("Telemetrie: Messpunkt nicht gemerkt")


def zeichnung(now, daten, browser, farben):
    """Dauer (s) einer Zeichnung des Hauptbilds; das Display kommt später dazu (vorher)."""
    global _neu
    with _lock:
        _neu = {"at": now.timestamp(), "daten": round(daten, 1), "browser": round(browser, 1), "farben": round(farben, 1),
                "display": None}
        _draws.append(_neu)


def vorher(now, device_config):
    """Zu Beginn von generate_image: Messpunkt, und wie lange das Display für das vorige Bild gebraucht hat. Wirft nie."""
    global _wartet, _neu
    beobachten(now, pfad(device_config))
    try:
        with _lock:
            wartet, _wartet, _neu = _wartet, None, None
        if wartet and wartet[1] is not None:
            begonnen = os.path.getmtime(device_config.current_image_file)
            dauer = os.path.getmtime(device_config.config_file) - begonnen
            if begonnen >= wartet[0] - 1 and 0 < dauer <= DISPLAY_MAX:
                wartet[1]["display"] = round(dauer, 1)
    except (OSError, AttributeError, TypeError):
        pass  # andere InkyPi-Version: das Display fehlt dann in der Pipeline


def nachher(now, image, device_config):
    """Am Ende von generate_image: noch ein Messpunkt (nach dem Browser ist es am wärmsten) und das Zählwerk. Wirft nie."""
    global _hash, _wartet, _start_count
    beobachten(now, pfad(device_config))
    try:
        summe = hashlib.sha256(image.tobytes()).digest()
        with _lock:
            if summe != _hash:
                tag = now.date().isoformat()
                _count[tag] = _count.get(tag, 0) + 1
                _start_count += 1
                _hash, _wartet = summe, (_time.time(), _neu)
    except Exception:
        logger.debug("Telemetrie: Bildwechsel nicht gezählt", exc_info=True)


# ---------------------------------------------------------------------------------------------- Antwortzeiten
def _host(url):
    try:
        return (urlsplit(url if "://" in url else "https://" + url).hostname or "").lower()
    except (ValueError, TypeError):
        return ""


def name_url(url, name):
    """Quellen, deren Adresse in den Einstellungen steht (Kalender, Nachrichten), bekommen so ihren Namen."""
    host = _host(url)
    if host:
        with _lock:
            _extra_names[host] = name


def _notieren(url, ms, ok):
    try:
        host = _host(url)
        with _lock:
            name = _extra_names.get(host) or HOST_NAMES.get(host)
            if not name:   # fremde Hosts (InkyPis eigene Abrufe) gehören nicht hierher
                return
            h = _hosts.setdefault(host, {"name": name, "recent": deque(maxlen=5)})
            h.update(name=name, ms=ms, ok=ok, t=_time.time())
            if ok:
                h["recent"].append(ms)
    except Exception:
        pass


def messung_einschalten():
    """requests.Session.send einmal mit einer Stoppuhr umhüllen (nur Lesen; Fehler der Anfrage laufen unverändert
    weiter). Nötig, weil jedes Modul seine eigene Session baut – an einer Stelle messen statt an dreißig."""
    global _installiert
    if _installiert:
        return
    try:
        import requests
        orig = requests.sessions.Session.send

        def send(self, request, **kwargs):
            t = _time.monotonic()
            try:
                r = orig(self, request, **kwargs)
            except Exception:
                _notieren(getattr(request, "url", ""), (_time.monotonic() - t) * 1000, False)
                raise
            _notieren(getattr(request, "url", ""), (_time.monotonic() - t) * 1000, getattr(r, "status_code", 500) < 500)
            return r

        send._telemetrie = True
        if not getattr(orig, "_telemetrie", False):
            requests.sessions.Session.send = send
        _installiert = True
    except Exception:
        logger.exception("Telemetrie: Messung der Antwortzeiten nicht eingeschaltet")


def antworten(platz, now_ts=None):
    """([{"name", "text", "bad"}], Zahl der nicht gezeigten). Wert = Median der letzten fünf Anfragen; Fehler und
    die langsamsten zuerst."""
    now_ts = now_ts or _time.time()
    zeilen = []
    with _lock:
        for h in _hosts.values():
            if now_ts - h["t"] > HOST_MAX_AGE:
                continue
            r = sorted(h["recent"])
            ms = r[len(r) // 2] if r else h["ms"]
            zeilen.append({"name": h["name"], "ms": ms, "text": _ms(ms) if h["ok"] else "Fehler",
                           "bad": not h["ok"] or ms >= SLOW_MS, "ok": h["ok"]})
    zeilen.sort(key=lambda z: (z["ok"], -z["ms"]))
    return zeilen[:platz], max(0, len(zeilen) - platz)


def _ms(ms):
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.1f} s".replace(".", ",")


# ---------------------------------------------------------------------------------------------- Seite
def _komma(x, stellen=1):
    return f"{x:.{stellen}f}".replace(".", ",")


def pipeline(now):
    """Die vier Arbeitsschritte der letzten Zeichnung und das Mittel der letzten zehn. None, solange nichts gezeichnet
    wurde. Fehlt die Zeit des Displays (noch nicht gemessen, oder das Bild blieb gleich), steht dort „–“."""
    with _lock:
        d = [dict(x) for x in _draws]
    if not d:
        return None
    letzte = d[-1]
    summe = sum(letzte[k] or 0 for k in TEILE)
    stufen = []
    for k, name in zip(TEILE, ("Daten", "Browser", "Farben", "Display")):
        werte = [x[k] for x in d if x[k] is not None]
        stufen.append({"name": name, "key": k, "sek": "–" if letzte[k] is None else f"{_komma(letzte[k])} s",
                       "mittel": f"{_komma(sum(werte) / len(werte))} s" if len(werte) > 1 else ""})
    return {"stufen": stufen, "gesamt": f"{_komma(summe)} s", "um": _tag_uhr(letzte["at"], now)}


def verlauf(now, read=None):
    """Drei Kurven auf einer Zeitachse von vollen 24 Stunden (man sieht, wie viel schon gesammelt ist). None, solange
    weniger als zwei Halbstunden vorliegen. „jetzt“ ist frisch gemessen, die Kurve zeigt Höchstwerte."""
    ts, spanne = now.timestamp(), HOURS * 3600
    with _lock:
        b = [dict(x) for x in _buckets if ts - spanne <= x["t"] <= ts]
    frisch = _messen(read or hilfsdaten._read)
    out = []
    for key, name, einheit, skala, rot, st in (("temp", "CPU", " °C", TEMP_SKALA, TEMP_RED, 0),
                                               ("load", "LAST", "", None, None, 2),
                                               ("ram", "RAM", " %", (0, 50, 100), RAM_RED, 0)):
        werte = [(x["t"], x[key]) for x in b if x[key] is not None]
        if len(werte) < 2:
            continue
        top = max(v for _, v in werte)
        if skala is None:   # Last: Obergrenze verdoppeln, bis der Höchstwert passt
            oben = 2
            while oben < top:
                oben *= 2
            skala = (0, oben // 2, oben)
        lo, hi = skala[0], skala[-1]
        y = lambda v: round(KURVE_H - (min(max(v, lo), hi) - lo) / (hi - lo) * KURVE_H, 1)  # noqa: E731
        teile, vor = [], None
        for t, v in werte:
            x = (min(t + BUCKET, ts) - (ts - spanne)) / spanne * KURVE_B
            # Lücke (Pi aus): neu ansetzen; das kurze h macht auch einen einzelnen Wert sichtbar
            teile.append(f"L{x:.1f},{y(v)}" if vor is not None and t - vor <= BUCKET * 1.5 else f"M{x:.1f},{y(v)}h0.5")
            vor = t
        fmt = lambda v: _komma(v, st) + einheit  # noqa: E731
        out.append({"name": name, "jetzt": fmt(frisch[key]) if key in frisch else "–", "max": fmt(top),
                    "pfad": " ".join(teile), "grenze": y(rot) if rot else None, "bad": bool(rot and top >= rot),
                    "skala": [{"wert": v, "y": y(v), "pct": round(y(v) / KURVE_H * 100, 1)} for v in skala]})
    return out or None


def uhrzeiten(now):
    """Zeitachse der Kurven: 0, 6, 12 und 18 Uhr in den letzten 24 Stunden als [{"uhr", "x"}] (x in Prozent). Ganz am
    linken Rand fehlt die Zahl, dort steht „Uhr“."""
    out = []
    for tage in (1, 0):
        for h in (0, 6, 12, 18):
            t = (now - timedelta(days=tage)).replace(hour=h, minute=0, second=0, microsecond=0)
            x = (t.timestamp() - now.timestamp()) / (HOURS * 3600) * 100 + 100
            if 4 <= x <= 100:
                out.append({"uhr": h, "x": round(x, 1)})
    return out


def _tag_uhr(ts, now):
    dt = datetime.fromtimestamp(ts, now.tzinfo)
    days = (dt.date() - now.date()).days
    hm = f"{dt.hour}:{dt.minute:02d}"
    return hm if days == 0 else f"gestern {hm}" if days == -1 else f"{dt.day}.{dt.month}. {hm}"


def prozessor(read=None, run=None):
    """[{"name", "wert", "bad"}]: Takt, Kernspannung, Drosselung, Regler. Was der Pi nicht verrät, fehlt."""
    read = read or hilfsdaten._read
    run = run or hilfsdaten._run
    out = []

    def zeile(name, wert, bad=False):
        out.append({"name": name, "wert": wert, "bad": bool(bad)})

    hz = None
    m = re.search(r"=(\d+)", run(["vcgencmd", "measure_clock", "arm"]) or "")
    if m:
        hz = int(m.group(1)) / 1e6
    else:
        try:
            hz = int(read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")) / 1000
        except (TypeError, ValueError):
            pass
    try:
        maxhz = int(read("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq")) / 1000
    except (TypeError, ValueError):
        maxhz = None
    if hz is not None:
        zeile("Takt", f"{hz:.0f}" + (f"/{maxhz:.0f}" if maxhz else "") + " MHz")
    m = re.search(r"=([\d.]+)V", run(["vcgencmd", "measure_volts", "core"]) or "")
    if m:
        zeile("Kernspannung", f"{_komma(float(m.group(1)), 2)} V")
    m = re.search(r"=(0x[0-9a-fA-F]+)", run(["vcgencmd", "get_throttled"]) or "")
    if m:
        v = int(m.group(1), 16)   # Bits 0–3 jetzt, 16–19 seit dem Start: Unterspannung, Takt begrenzt, gedrosselt, Hitze
        for wort, bits in (("jetzt", v), ("war", v >> 16)):
            if bits & 0b1110:
                grund = [g for bit, g in ((0b1000, "Hitze"), (0b0001, "Strom")) if bits & bit]
                zeile("Drosselung", f"{wort}{': ' if grund else ''}{'+'.join(grund)}", True)
                break
        else:
            zeile("Drosselung", "keine")
    gov = (read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor") or "").strip()
    if gov:
        zeile("Regler", gov)
    return out


def _groesse(b):
    if b >= 1e9:
        return f"{_komma(b / 1e9)} GB"
    return f"{b / 1e6:.0f} MB"


def speicherkarte(read):
    """Seit dem Start auf die Karte geschrieben (aus /proc/diskstats), Bytes oder None."""
    for ln in (read("/proc/diskstats") or "").splitlines():
        t = ln.split()
        if len(t) > 9 and re.fullmatch(r"mmcblk\d+", t[2]):
            try:
                return int(t[9]) * 512   # Sektoren zu 512 Byte
            except ValueError:
                return None
    return None


def zaehlwerk(now, read=None, uptime=None):
    """[{"name", "wert"}]: Bildwechsel heute und seit dem Start von InkyPi, seit dem Start des Pi auf die Karte Geschriebenes."""
    read = read or hilfsdaten._read
    out = []
    with _lock:
        heute = _count.get(now.date().isoformat())
        seit = _start_count
    out.append({"name": "Bilder heute", "wert": f"{heute or 0}"})
    out.append({"name": "Bilder seit Start", "wert": f"{seit}"})
    karte = speicherkarte(read)
    if karte is not None:
        out.append({"name": "SD geschrieben", "wert": _groesse(karte)})
        if uptime and uptime >= 3600:
            out.append({"name": "SD pro Tag", "wert": "≈ " + _groesse(karte / uptime * 86400)})
    return out


TASTEN = [("A", "Neu zeichnen", "5 s: Update", False), ("B", "Protokoll", "", False),
          ("C", "Wartung", "5 s: Ruhiges Bild", True), ("D", "Schließen", "5 s: Ausschalten", False)]


def build(now, version="", uptime=None, read=None, run=None):
    """Alles, was das Template für die Seite braucht."""
    def sicher(was, fn, ersatz):
        try:
            return fn()
        except Exception:  # ein Kasten weniger ist besser als keine Seite
            logger.exception("Telemetrie: %s nicht gelesen", was)
            return ersatz

    zeilen, mehr = sicher("Antwortzeiten", lambda: antworten(ZEILEN), ([], 0))
    zahlen = sicher("Zählwerk", lambda: zaehlwerk(now, read, uptime), [])
    return {"version": version or "", "zeit": now.strftime("%H:%M:%S"),
            "pipeline": sicher("Pipeline", lambda: pipeline(now), None),
            "verlauf": sicher("Verlauf", lambda: verlauf(now, read), None), "uhrzeiten": uhrzeiten(now),
            "antworten": zeilen, "mehr": mehr,
            "pi": sicher("Prozessor", lambda: prozessor(read, run), []) + [z for z in zahlen if z["name"].startswith("SD")],
            "bilder": [z for z in zahlen if z["name"].startswith("Bilder")],
            "tasten": [{"letter": a, "title": t, "sub": s, "hell": h} for a, t, s, h in TASTEN]}


def reset():
    """Nur für Tests: Modulspeicher zurücksetzen (die Umhüllung von requests bleibt)."""
    global _path, _geladen, _start_count, _hash, _wartet, _neu
    with _lock:
        _path, _geladen, _start_count, _hash, _wartet, _neu = None, False, 0, None, None, None
        _buckets.clear()
        _draws.clear()
        _count.clear()
        _hosts.clear()
        _extra_names.clear()
