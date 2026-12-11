"""QR-Code unter Plan B (seit 1.86) ohne Rendern.

  python dev/test_planb_qr.py

Prüft: Aufbau des Such-Links (Start, Ziel, Zeit prozentkodiert, entschlüsselt wieder die Ausgangswerte), Zeit = planmäßige
Abfahrt minus 1 Minute (auch bei Verspätung des Zuges), Größe des Codes (53 Module = Fehlerkorrektur L; mit M wären es 61 und
die Karte liefe unten über), Zurücklesen des Codes aus einem Bild, Karte mit und ohne Schalter, kein Code ohne Verbindungen
und bei unbekanntem Bahnhof (die Karte bleibt dann, wie sie war) und Gegenprobe zur Größe.
"""
import copy
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parent.parent
DEV = REPO / "dev"
inkypi_src = Path(os.environ.get("INKYPI_DIR", REPO.parent / "InkyPi")).resolve() / "src"
sys.path.insert(0, str(DEV))
from render import link_plugins  # noqa: E402

link_plugins(inkypi_src)
sys.path.insert(0, str(inkypi_src))
sys.path.insert(0, str(REPO / "tagesdashboard"))

import anfahrt  # noqa: E402
import bahn  # noqa: E402
import livestream  # noqa: E402
import mock_transitous  # noqa: E402
import planb  # noqa: E402
import status  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 10, 7, 42, tzinfo=TZ)
fails = 0


def check(name, got, want=True):
    global fails
    if got != want:
        fails += 1
        print(f"FEHLER {name}: {got!r} != {want!r}")
    else:
        print(f"ok     {name}")


# ---- Such-Link ---------------------------------------------------------------------
when = datetime(2026, 11, 10, 8, 20, tzinfo=TZ)
link = planb.search_link(("Siegburg/Bonn", "8005556"), ("Düsseldorf Hbf", "8000085"), when)
parts = urlsplit(link)
check("Adresse: bahn.de-Verbindungssuche", f"{parts.scheme}://{parts.netloc}{parts.path}", planb.BAHN_SUCHE)
frag = parse_qs(parts.fragment)
check("Fragment: Start und Ziel als Anzeigetext", (frag["so"], frag["zo"]), (["Siegburg/Bonn"], ["Düsseldorf Hbf"]))
check("Fragment: Start mit Bahnhofsnummer", frag["soid"], ["A=1@O=Siegburg/Bonn@L=8005556@"])
check("Fragment: Ziel mit Bahnhofsnummer", frag["zoid"], ["A=1@O=Düsseldorf Hbf@L=8000085@"])
check("Fragment: Abfahrt, Suche starten, Abfahrt statt Ankunft", (frag["hd"], frag["sts"], frag["hza"]),
      (["2026-11-10T08:20:00"], ["true"], ["D"]))
check("alles prozentkodiert (kein @, kein Leerzeichen, kein Umlaut)", re.fullmatch(r"[A-Za-z0-9%:&=._~-]+", parts.fragment) is not None)
check("Name mit Umlaut und Schrägstrich übersteht den Rundlauf", unquote(parts.fragment).count("Düsseldorf Hbf") >= 2)

# ---- Größe und Lesbarkeit -----------------------------------------------------------
svg, n = livestream.qr_svg(link, cls="qr", error="l")
check("53 Module + 2 × Ruhezone (bei 3 px je Modul 171 px)", n, 53 + 2 * livestream.QUIET)
check("Gegenprobe: mit Fehlerkorrektur M wäre der Code größer (61 Module)", livestream.qr_svg(link, cls="qr", error="m")[1], 61 + 2 * livestream.QUIET)


def to_image(svg_text, size, scale=4):
    import numpy as np
    img = np.full((size * scale, size * scale), 255, np.uint8)
    for x, y, w in re.findall(r"M(\d+) (\d+)h(\d+)v1h-\d+z", svg_text):
        x, y, w = int(x), int(y), int(w)
        img[y * scale:(y + 1) * scale, x * scale:(x + w) * scale] = 0
    return np.pad(img, 4 * scale, constant_values=255)


try:
    import cv2
except ImportError:
    cv2 = None
    print("(OpenCV fehlt: der Code wird nicht zurückgelesen)")
if cv2 is not None:
    text, _, _ = cv2.QRCodeDetector().detectAndDecode(to_image(svg, n))
    check("Code liest sich als derselbe Link zurück", text, link)


# ---- Karte -----------------------------------------------------------------------------
class Sess:
    headers = {"User-Agent": "x"}


def train(**kw):
    base = {"label": "RE 5", "state": "late", "delay": 22, "alerts": [],
            "arrival": {"name": "Düsseldorf", "planned": "8:58", "actual": "9:20", "delay": 22, "cancelled": False}}
    base.update(kw)
    return base


os.environ["DEV_PLANB"] = "beide"
mock_transitous.install(NOW, anfahrt)
cfg = {"cat": "RE", "num": "5", "dep": NOW.replace(hour=8, minute=4).time(), "target": "Düsseldorf Hbf", "station": "Bonn Hbf"}
home = (50.7358, 7.0990)
status.reset()
card = planb.build(train(), cfg, NOW, TZ, home, Sess(), qr=True)
qr = card["qr"]
check("mit Schalter: Code da", qr is not None)
check("Beschriftung: erste Zeile (ICE 521) und Ziel", (qr["line"], qr["what"], qr["to"]),
      ("ICE 521", "ICE 521 ab Siegburg/Bonn 8:21", "Düsseldorf Hbf"))
check("Zubringer steht dabei (für den Text neben dem Code)", qr["how"], "Bahn 66 ab Rosental")
check("Link: Start ist der Einstiegsbahnhof des ICE, nicht Zuhause", "L%3D8005556" in qr["href"] and "O%3DSiegburg%2FBonn" in qr["href"])
check("Link: Abfahrt = planmäßige Abfahrt − 1 min (8:21 → 8:20)", parse_qs(urlsplit(qr["href"]).fragment)["hd"], ["2026-11-10T08:20:00"])
check("Größe: 57 Module einschließlich Ruhezone", qr["n"], 57)
check("Karte ohne Schalter: kein Code, Zeilen unverändert", (planb.build(train(), cfg, NOW, TZ, home, Sess())["qr"],
                                                              len(planb.build(train(), cfg, NOW, TZ, home, Sess())["rows"])), (None, 2))

# Verspätung des Zuges: gesucht wird nach der PLANMÄSSIGEN Zeit (die Bahn sortiert die Suche danach)
late = copy.deepcopy(mock_transitous._plan_dus(NOW, "beide"))
ice_leg = next(l for it in late["itineraries"] for l in it["legs"] if l.get("routeShortName") == "ICE 521")
ice_leg["startTime"] = ice_leg["startTime"].replace("T07:21:00Z", "T07:30:00Z")  # 8:30 Ortszeit statt 8:21 (UTC+1)
pt = datetime(2026, 11, 10, 8, 4, tzinfo=TZ)
opt = next(o for o in planb.parse_itineraries(late, TZ, NOW, "RE5", pt) if o["long"])
check("ICE 9 min verspätet: Zeile zeigt 8:30, Verspätung 9", (bahn.hm(opt["board_dep"]), opt["delay"]), ("8:30", 9))
row = planb.rows_view([dict(opt, kind="ice")], None, NOW)[0]
late_qr = planb.qr_card(opt, row, cfg, Sess())
check("… der Link nutzt trotzdem 8:20 (planmäßig 8:21 − 1 min)", parse_qs(urlsplit(late_qr["href"]).fragment)["hd"], ["2026-11-10T08:20:00"])
check("… die Beschriftung zeigt die tatsächliche Zeit 8:30", late_qr["what"], "ICE 521 ab Siegburg/Bonn 8:30")

# ---- kein Code, aber auch kein Absturz ----------------------------------------------------
os.environ["DEV_PLANB"] = "nichts"
mock_transitous.install(NOW, anfahrt)
anfahrt._GEO.clear()
none_card = planb.build(train(), cfg, NOW, TZ, home, Sess(), qr=True)
check("keine Verbindung: Hinweis statt Code", (none_card["rows"], none_card["qr"], none_card["problem"]),
      ([], None, "Keine Verbindung gefunden"))

os.environ["DEV_PLANB"] = "beide"
mock_transitous.install(NOW, anfahrt)
anfahrt._GEO.clear()
original = bahn.station


def unknown(*args, **kwargs):
    raise RuntimeError("Bahnhof nicht gefunden")


bahn.station = unknown
try:
    card2 = planb.build(train(), cfg, NOW, TZ, home, Sess(), qr=True)
    check("Bahnhofssuche scheitert: Karte bleibt mit zwei Zeilen, ohne Code", (len(card2["rows"]), card2["qr"], card2["problem"]), (2, None, ""))
finally:
    bahn.station = original

check("Siegburg/Bonn ist ohne Netz bekannt (Schrägstrich im Namen)", bahn.station(None, [], "Siegburg/Bonn"), ("8005556", "Siegburg/Bonn"))
check("Schalter lesen", (planb.read_qr(lambda k: k == "trainPlanBQr"), planb.read_qr(lambda k: False)), (True, False))

print("ALLES OK" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
