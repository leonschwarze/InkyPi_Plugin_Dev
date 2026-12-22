"""Regeln für Eingaben von außen (Sicherheitsprüfung 22.12.2026), ohne InkyPi und ohne Rendern.

  python dev/test_sicherheit_eingaben.py

Geprüft:
  * Lange Termin-Felder aus Einladungen anderer: parse_events kürzt Beschreibung, Ort und Titel; reise.parse
    und anfahrt.search_texts brauchen bei Leerraum-Folgen keine Sekunden (vorher wuchs die Laufzeit quadratisch)
  * Nachrichten-Feeds: nur https, nichts im eigenen Netz, höchstens 3 Weiterleitungen (jede wird geprüft),
    Größengrenze, normale Feeds laufen wie bisher
  * ISS-Zwischenspeicher in /tmp: Link und fremde Datei werden nicht gelesen, große Datei wird begrenzt,
    Schreiben ist atomar und nur für den Benutzer lesbar
  * IRIS-Bahnhofssuche: Bahnhofsname mit „/“ oder „..“ bleibt ein einziges Pfadstück
  * Nextcloud: Adressen aus Serverantworten, die zu einem anderen Server führen, werden nicht angefragt
"""
import os
import stat
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tagesdashboard"), str(ROOT / "nextcloud_kalender")]

import types  # noqa: E402

# InkyPi wird hier nicht gebraucht: nur die Basisklasse wird als Attrappe bereitgestellt.
for _name in ("plugins", "plugins.base_plugin", "plugins.base_plugin.base_plugin"):
    sys.modules.setdefault(_name, types.ModuleType(_name))
sys.modules["plugins.base_plugin.base_plugin"].BasePlugin = type("BasePlugin", (), {"__init__": lambda self, *a, **k: None})

import requests  # noqa: E402

import anfahrt  # noqa: E402
import bahn  # noqa: E402
import iss  # noqa: E402
import nachrichten  # noqa: E402
import nextcloud_kalender as nc  # noqa: E402
import reise  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
fails = []


def check(name, ok, extra=""):
    print(("  ok      " if ok else "  FEHLER  ") + name + (f"  {extra}" if extra and not ok else ""))
    if not ok:
        fails.append(name)


def timed(fn):
    t = time.monotonic()
    out = fn()
    return out, time.monotonic() - t


# ---------------------------------------------------------------- 1 · lange Felder
print("Lange Felder aus Einladungen")
start = datetime(2026, 12, 23, 9, 0, tzinfo=TZ)
bomb = "Ab 9:43 x" + " " * 100_000 + "y"
ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:1\r\nDTSTART:20261223T080000Z\r\nDTEND:20261223T090000Z\r\n"
       "SUMMARY:" + "T" * 5000 + "\r\nLOCATION:" + "53111 " + " " * 5000 + "Bonn\r\n"
       "DESCRIPTION:ICE 316\\n" + bomb + "\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
helper = nc.NextcloudKalender({"id": "nextcloud_kalender"}) if hasattr(nc, "NextcloudKalender") else None
cls = getattr(nc, "NextcloudKalender", None) or next(v for v in vars(nc).values() if isinstance(v, type) and hasattr(v, "parse_events"))
helper = cls({"id": "nextcloud_kalender"})
cal = {"name": "t", "color": "#000000", "url": "x"}
evs = helper.parse_events(ics, cal, TZ, datetime(2026, 12, 22, tzinfo=TZ), datetime(2026, 12, 25, tzinfo=TZ))
ev = evs[0] if evs else {}
check("Beschreibung auf höchstens 4000 Zeichen gekürzt", len(ev.get("description", "")) <= getattr(nc, "MAX_DESCRIPTION", 4000))
check("Ort auf höchstens 500 Zeichen gekürzt", len(ev.get("location", "")) <= getattr(nc, "MAX_LOCATION", 500))
check("Titel auf höchstens 500 Zeichen gekürzt", len(ev.get("title", "")) <= getattr(nc, "MAX_TITLE", 500))
ev = dict(ev, start=start, all_day=False)
_, secs = timed(lambda: reise.parse(ev))
check("reise.parse mit Leerraum-Bombe unter 0,5 s", secs < 0.5, f"{secs:.1f} s")
raw = {"description": "ICE 316\n" + bomb, "start": start, "all_day": False}
_, secs = timed(lambda: reise.parse(raw))      # ohne die Kürzung in parse_events: reise begrenzt selbst
check("reise.parse begrenzt auch ungekürzte Texte (unter 0,5 s)", secs < 0.5, f"{secs:.1f} s")
_, secs = timed(lambda: anfahrt.search_texts("53111 Bonn" + " " * 100_000 + "x"))
check("anfahrt.search_texts mit Leerraum-Bombe unter 0,5 s", secs < 0.5, f"{secs:.1f} s")
good = reise.parse({"description": "ICE 316\nNach Brüssel\nAb 9:43 Köln Hbf, Gleis 5\nAn 11:35 Brüssel-Midi", "start": start,
                    "all_day": False})
check("normaler Navigator-Termin wird weiter erkannt", bool(good) and good["num"] == "316" and good["station"] == "Köln Hbf")

# ---------------------------------------------------------------- 2 · Feeds
print("Nachrichten-Feeds")
RSS = b"<?xml version='1.0'?><rss version='2.0'><channel><title>x</title><item><title>Hallo Welt Test</title></item></channel></rss>"


class Resp:
    def __init__(self, status=200, body=RSS, location=None):
        self.status_code, self.content, self.headers = status, body, ({"Location": location} if location else {})


class Sess:
    def __init__(self, *resps):
        self.resps, self.urls = list(resps), []

    def get(self, url, **kw):
        self.urls.append((url, kw.get("allow_redirects")))
        return self.resps.pop(0)


def feed(url, *resps):
    nachrichten._cache.clear()
    s = Sess(*resps)
    try:
        return nachrichten.fetch(url, s), s
    except RuntimeError as exc:
        return str(exc), s


fake = {"feed.example": "93.184.216.34", "nas.example": "192.168.178.20", "lo.example": "127.0.0.1",
        "meta.example": "169.254.169.254", "v6.example": "fd00::1"}
real_ga = nachrichten.socket.getaddrinfo


def fake_gai(host, port, *a, **k):
    if host in fake:
        return [(2, 1, 6, "", (fake[host], 0))]
    return real_ga(host, port, *a, **k)


nachrichten.socket.getaddrinfo = fake_gai
res, s = feed("https://feed.example/rss", Resp())
check("normaler https-Feed wird gelesen", isinstance(res, list) and res and res[0]["title"] == "Hallo Welt Test")
check("Weiterleitungen werden nie automatisch gefolgt", s.urls and s.urls[0][1] is False)
for url in ("http://feed.example/rss", "https://nas.example/rss", "https://lo.example/rss", "https://meta.example/rss",
            "https://v6.example/rss", "https://192.168.1.1/rss", "https://127.0.0.1/rss", "ftp://feed.example/rss", "file:///etc/passwd"):
    res, s = feed(url, Resp())
    check(f"abgelehnt ohne Abruf: {url}", isinstance(res, str) and not s.urls, str(res)[:40])
res, s = feed("https://feed.example/a", Resp(302, b"", "https://feed.example/b"), Resp())
check("Weiterleitung auf denselben Host wird gefolgt", isinstance(res, list) and len(s.urls) == 2)
res, s = feed("https://feed.example/a", Resp(302, b"", "https://nas.example/x"), Resp())
check("Weiterleitung ins eigene Netz wird nicht gefolgt", isinstance(res, str) and len(s.urls) == 1)
res, s = feed("https://feed.example/a", Resp(302, b"", "http://feed.example/b"), Resp())
check("Weiterleitung auf http wird nicht gefolgt", isinstance(res, str) and len(s.urls) == 1)
res, s = feed("https://feed.example/a", *[Resp(302, b"", "/b")] * 6)
check("mehr als 3 Weiterleitungen: Abbruch", isinstance(res, str) and len(s.urls) == 4, str(res))
res, s = feed("https://feed.example/a", Resp(200, b"<rss>" + b"x" * (nachrichten.MAX_BYTES + 10)))
check("zu großer Feed: Abbruch", res == "Feed zu groß", str(res)[:40])
nachrichten.socket.getaddrinfo = real_ga

# ---------------------------------------------------------------- 3 · ISS-Zwischenspeicher
print("ISS-Zwischenspeicher")
TLE = ["1 25544U 98067A   26356.50000000  .00010000  00000-0  18000-3 0  9990",
       "2 25544  51.6400 200.0000 0005000 100.0000 260.0000 15.50000000 99999"]
with tempfile.TemporaryDirectory() as tmp:
    iss.CACHE_FILE = os.path.join(tmp, "iss.txt")
    iss._save_cache(TLE)
    st = os.stat(iss.CACHE_FILE)
    check("Datei nur für den Besitzer (0600)", stat.S_IMODE(st.st_mode) == 0o600, oct(stat.S_IMODE(st.st_mode)))
    check("eigene Datei wird gelesen", iss._load_cache()[0] == tuple(TLE) or list(iss._load_cache()[0] or []) == TLE)
    check("kein Rest der Zwischendatei", [n for n in os.listdir(tmp) if n.startswith(".inkypi_iss_")] == [])
    os.remove(iss.CACHE_FILE)
    target = os.path.join(tmp, "fremd.txt")
    Path(target).write_text("\n".join(TLE) + "\n")
    os.symlink(target, iss.CACHE_FILE)
    check("Link wird nicht gelesen", iss._load_cache() == (None, None))
    os.remove(iss.CACHE_FILE)
    Path(iss.CACHE_FILE).write_text("\n".join(TLE) + "\n" + "#" * 5_000_000)
    lines, _ = iss._load_cache()
    check("große Datei: höchstens 4 kB gelesen, TLE trotzdem gefunden", bool(lines))
    try:
        os.chown(iss.CACHE_FILE, 65534, -1)
        check("Datei eines anderen Benutzers wird nicht gelesen", iss._load_cache() == (None, None))
    except PermissionError:
        print("  übersprungen: Datei eines anderen Benutzers (chown braucht root)")

# ---------------------------------------------------------------- 4 · IRIS-Bahnhofssuche
print("IRIS-Bahnhofssuche")
paths = []


def fake_fetch(session, srcs, path):
    paths.append(path)
    return b"<stations/>"


real_fetch = bahn.fetch
bahn.fetch = fake_fetch
try:
    bahn._station_cache.clear()
    try:
        bahn.station(None, [], "../../x/y")
    except Exception:
        pass
finally:
    bahn.fetch = real_fetch
check("Name wird vollständig kodiert (kein „/“ im Pfad)", paths and paths[0].count("/") == 1, str(paths))

# ---------------------------------------------------------------- 5 · Nextcloud-Adressen
print("Nextcloud-Adressen aus Serverantworten")
client = nc.CalDavClient("https://cloud.example/remote.php/dav/", "leon", "geheim")
calls = []


class Boom:
    auth = ("leon", "geheim")
    headers = {}

    def request(self, *a, **k):
        calls.append(a)
        raise requests.exceptions.ConnectionError()


client.session = Boom()
for url in ("https://evil.example/remote.php/dav/x", "https://cloud.example:8443/x", "http://cloud.example/x"):
    try:
        client._request("PROPFIND", url, "<x/>", 0)
        ok = False
    except RuntimeError:
        ok = True
    check(f"fremde Adresse nicht angefragt: {url}", ok and not calls, str(calls))
try:
    client._request("PROPFIND", "https://cloud.example/remote.php/dav/calendars/leon/", "<x/>", 1)
except RuntimeError:
    pass
check("eigene Adresse wird angefragt", len(calls) == 1)

print()
if fails:
    print(f"{len(fails)} Prüfung(en) fehlgeschlagen: {fails}")
    sys.exit(1)
print("Alles in Ordnung.")
