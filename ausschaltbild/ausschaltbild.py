"""Ausschalt- und Neustartbild für InkyPi.

Beim Ausschalten: „Ausgeschaltet – der Stecker kann gezogen werden“ (schlafende Katze).
Beim Neustart:    „Kurze Pause – der Pi startet neu“ (Katze mit roter Tasse, es dampft).

Ein E-Ink-Display braucht nur Strom, während es das Bild wechselt; danach bleibt das Bild
ohne Strom stehen. Dieses Skript zeichnet beim Ausschalten des Raspberry Pi ein letztes
Bild: die schlafende Katze aus dem Tagesdashboard auf einem Kissen, dazu der Hinweis,
dass der Stecker gezogen werden kann, und wann heruntergefahren wurde. Bei einem Neustart
zeigt es stattdessen die Katze mit der Tasse („Kurze Pause“): Der Stecker soll dann gerade
nicht gezogen werden, und nach ein paar Minuten ist das Dashboard wieder da.

Aufgerufen wird es vom systemd-Dienst `inkypi-ausschaltbild.service` (ExecStop). Beim
Herunterfahren stoppt systemd die Dienste in umgekehrter Startreihenfolge; der Dienst ist
`Before=inkypi.service`, läuft also erst, wenn InkyPi schon beendet ist (sonst würden zwei
Programme gleichzeitig auf das Display schreiben) und solange die Speicherkarte noch
beschreibbar ist.

Aufrufe:
  ausschaltbild.py --beim-ausschalten   vom Dienst: beim Ausschalten das Ausschaltbild, beim
                                        Neustart das Neustartbild; wird der Dienst nur gestoppt
                                        (systemctl stop), bleibt das Display unberührt
  ausschaltbild.py --zeigen             sofort aufs Display (Test; InkyPi vorher stoppen)
  ausschaltbild.py --png datei.png      nur als Bild speichern (ohne Display)
      [--size 800x480] [--vertical] [--time "2026-11-15 22:14"]
  (bei --zeigen und --png: --neustart zeigt das Neustartbild statt des Ausschaltbilds)
  ausschaltbild.py --probe              Prüfung bei der Installation: Einstellungen, Schrift,
                                        Treiber vorhanden? Bild nach /tmp
  ausschaltbild.py --nach-dem-start     vom Dienst inkypi-ausschaltbild-start.service: sobald
                                        InkyPi läuft, sofort neu zeichnen lassen (sonst erst nach
                                        einem ganzen Takt) – man sieht, dass der Pi wieder läuft

Dieses Skript darf das Herunterfahren nie aufhalten: Jeder Fehler wird nur protokolliert
(journalctl -u inkypi-ausschaltbild, dazu die Datei letzter-lauf.txt neben dem Skript).
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eink  # noqa: E402  (Kopie von shared/eink.py, siehe dev/sync_lib.py)

VERSION = "1.2"
INKYPI = Path("/usr/local/inkypi")
DEVICE_JSON = INKYPI / "src" / "config" / "device.json"
FONT_DIRS = [INKYPI / "src" / "static" / "fonts", HERE]
FONT_NAME = "Jost-SemiBold.ttf"          # Jost 600 wie im Dashboard
FONT_FALLBACK = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
LOG_FILE = HERE / "letzter-lauf.txt"
LOG_KEEP = 200

# Gestaltungsfarben (wie im Dashboard); eink.py rastet sie auf die Displayfarben ein
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
YELLOW = (255, 196, 0)
BLUE = (0, 130, 201)
RED = (227, 0, 27)

WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
SS = 4                                   # Überabtastung für die Katze (glatte Kurven)

# ---------------------------------------------------------------- die Katze

# Pfade der Pose „schläft“ aus tagesdashboard/katze.py (schlaeft()), dazu ein Kissen.
# dev/test_ausschaltbild.py prüft, dass sie mit katze.py übereinstimmen – bis auf den
# Anfang des Körpers: Im Dashboard (Katze ~40 px) verschmelzen Körper- und Kopflinie links;
# hier, 6-mal so groß, liefen sie als Doppellinie nebeneinander. Der Körper beginnt deshalb
# unter dem Kopf (M12 29 Q8 13 statt M5 29 Q3 13) und verschwindet dort hinter dessen Fläche.
# Art: F = Fläche (weiß) mit Kontur, L = nur Linie, D = schwarz gefüllt.
CAT_W, CAT_H = 54, 30
CAT = [
    ("F", "M12 29 Q8 13 22 11 Q42 10 47 23 Q48.5 29 44 29 Z"),                      # Körper
    ("L", "M46.5 26 Q42 29.5 33 28 Q28.5 27.2 29.5 24.8"),                         # Schwanz
    ("F", "M7 29 Q5 21 9.5 17.5 L10 10.5 L15 14.5 Q18 13.8 21 15 L26 12 L25.5 18.5"
          " Q28.5 23.5 25 29 Z"),                                                  # Kopf
    ("L", "M11.5 21.8 Q13.3 23.4 15.1 21.8 M18 21.8 Q19.8 23.4 21.6 21.8"),        # Augen zu
    ("D", "M15.5 24.6 L18 24.6 L16.75 25.9 Z"),                                    # Nase
]
# Kissen unter der Katze (gelb): Kanten nach außen gewölbt, Ecken als Zipfel; die Oberkante
# wölbt sich über die Unterkante der Katze (y = 29) – sie sinkt ein wenig ein.
CUSHION = "M-6 27.5 Q27 23.5 60 27.5 Q63 33.5 60 39.5 Q27 42.5 -6 39.5 Q-9 33.5 -6 27.5 Z"
CUSHION_TUFTS = ["M-3.5 30.5 L-1.5 31.5", "M57.5 30.5 L55.5 31.5",       # Falten an den Zipfeln
                 "M-3.5 36.5 L-1.5 35.5", "M57.5 36.5 L55.5 35.5"]
# „Z Z“ in Blau (größer als im Dashboard, wo es nur ~3 px wären)
ZZ = ["M40 3 h6 l-6 6 h6", "M49 -4.5 h4.5 l-4.5 4.5 h4.5"]   # mit Abstand über dem Rücken
ART_X0, ART_Y0, ART_X1, ART_Y1 = -9.5, -6, 63.5, 42.5   # Begrenzung aller Formen (Einheiten)

# ---- Neustart: Pose „tasse“ aus tagesdashboard/katze.py (tasse()), Katze mit roter Tasse.
# Gleiche Pfade, gleiche Reihenfolge wie dort (dev/test_ausschaltbild.py vergleicht sie).
# Drittes Feld = Drehung/Verschiebung wie das <g transform> im SVG, von innen nach außen:
#   ("rotate", Grad, cx, cy) im Uhrzeigersinn, ("translate", dx, dy).
# Art: F = weiß, R = rot (Fläche mit Kontur), L = Linie, D = schwarz gefüllt.
_KOPF = (("rotate", -8, 20, 13),)
_TASSE = (("rotate", 20, 56.5, 43.5), ("translate", 0, -0.6))
PAUSE_POSE = [
    ("L", "M33 43.5 Q40 42 38.5 34 Q37.5 29.5 34 29", ()),                           # Schwanz
    ("F", "M13.5 18 C8 25 8 35 10 43.5 L30 43.5 C32 35 32 25 26.5 18", ()),          # Körper
    ("L", "M14.5 43.5 Q14.5 39.5 17.5 39.5 Q20 39.5 20 43.5 Q20 39.5 22.5 39.5"
          " Q25.5 39.5 25.5 43.5", ()),                                              # Vorderpfoten
    ("F", "M10.2 11.5 L11.0 1.5 L17.0 5.2 Q20.0 4.4 23.0 5.2 L29.0 1.5 L29.8 11.5"
          " Q31.0 20.0 20.0 21.5 Q9.0 20.0 10.2 11.5 Z", _KOPF),                     # Kopf
    ("D", "M18.7 15.6 L21.3 15.6 L20.0 17.0 Z", _KOPF),                              # Nase
    ("L", "M14.0 16.0 L8.5 15.0 M14.0 18.0 L9.0 19.0 M26.0 16.0 L31.5 15.0"
          " M26.0 18.0 L31.0 19.0", _KOPF),                                          # Schnurrhaare
    ("L", "M14 12.5 Q16 10.6 18 12.5 M22 12.5 Q24 10.6 26 12.5", _KOPF),             # Augen zu
    ("F", "M27 30 Q34 26.5 41.5 27 Q43.8 27.5 43 29.5 Q41.8 31.5 36 31.3"
          " Q31 31.4 27.5 34", ()),                                                  # Pfote an der Tasse
    ("R", "M43 28 H58 L57 42 Q56.5 43.5 55 43.5 H46 Q44.5 43.5 44 42 Z", _TASSE),    # Tasse
    ("L", "M58 31.5 Q63.5 31.5 63 35.8 Q62.5 39 57.2 39", _TASSE),                   # Henkel
    ("L", "M49.5 24 Q47 21 49.5 18 Q52 15 49.5 12", _TASSE),                         # Dampf
]
PAUSE_DX = -10.0          # Pose mittig aufs Kissen (27 - 68/2 - 3)
PAUSE_CUSHION_DY = 14.5   # Kissen eine Etage tiefer: Unterkante der Pose (43.5) statt 29
PAUSE_BOUNDS = (-9.5, -2.0, 63.5, 57.0)

_TOKEN = re.compile(r"[MLQCHZhlz]|-?\d*\.?\d+")


def path_points(d, steps=14):
    """SVG-Pfad (nur M, L, Q, C, H, Z, h, l) -> Liste von (Punkte, geschlossen)."""
    tokens = _TOKEN.findall(d)
    shapes, pts, x, y, cmd, i = [], [], 0.0, 0.0, None, 0

    def num():
        nonlocal i
        v = float(tokens[i])
        i += 1
        return v

    while i < len(tokens):
        if re.fullmatch(r"[A-Za-z]", tokens[i]):
            cmd = tokens[i]
            i += 1
        if cmd == "M":
            if pts:
                shapes.append((pts, False))
            x, y = num(), num()
            pts = [(x, y)]
            cmd = "L"                    # weitere Zahlenpaare nach M sind Linien
        elif cmd == "L":
            x, y = num(), num()
            pts.append((x, y))
        elif cmd == "l":
            x, y = x + num(), y + num()
            pts.append((x, y))
        elif cmd == "h":
            x += num()
            pts.append((x, y))
        elif cmd == "H":
            x = num()
            pts.append((x, y))
        elif cmd == "Q":
            cx, cy, ex, ey = num(), num(), num(), num()
            for s in range(1, steps + 1):
                t = s / steps
                pts.append(((1 - t) ** 2 * x + 2 * (1 - t) * t * cx + t * t * ex,
                            (1 - t) ** 2 * y + 2 * (1 - t) * t * cy + t * t * ey))
            x, y = ex, ey
        elif cmd == "C":
            c1x, c1y, c2x, c2y, ex, ey = num(), num(), num(), num(), num(), num()
            for s in range(1, steps + 1):
                t = s / steps
                m = 1 - t
                pts.append((m ** 3 * x + 3 * m * m * t * c1x + 3 * m * t * t * c2x + t ** 3 * ex,
                            m ** 3 * y + 3 * m * m * t * c1y + 3 * m * t * t * c2y + t ** 3 * ey))
            x, y = ex, ey
        elif cmd in ("Z", "z"):
            shapes.append((pts, True))
            pts = []
            cmd = None
        else:
            raise ValueError(f"Pfadbefehl nicht unterstützt: {cmd!r} in {d!r}")
    if pts:
        shapes.append((pts, False))
    return shapes


def _stroke(draw, pts, closed, width, colour):
    if closed:
        pts = pts + [pts[0], pts[1] if len(pts) > 1 else pts[0]]
    draw.line(pts, fill=colour, width=width, joint="curve")
    r = width / 2                        # runde Enden (PIL kennt nur eckige)
    for px, py in (pts[0], pts[-1]):
        draw.ellipse([px - r, py - r, px + r, py + r], fill=colour)


def art_bounds(kind="poweroff"):
    """(x0, y0, x1, y1) der Zeichnung in Einheiten: Ausschaltbild oder Neustartbild."""
    return PAUSE_BOUNDS if kind == "reboot" else (ART_X0, ART_Y0, ART_X1, ART_Y1)


def art_size(scale, kind="poweroff"):
    """Breite und Höhe der Zeichnung in Pixeln bei scale Pixeln je Einheit."""
    x0, y0, x1, y1 = art_bounds(kind)
    return (x1 - x0) * scale, (y1 - y0) * scale


def _move(points, xf):
    """Drehung/Verschiebung wie ein SVG-<g transform>; xf von innen nach außen."""
    for op in xf:
        if op[0] == "translate":
            points = [(px + op[1], py + op[2]) for px, py in points]
        else:                                    # rotate: Grad, Mittelpunkt (y nach unten)
            a, cx, cy = math.radians(op[1]), op[2], op[3]
            ca, sa = math.cos(a), math.sin(a)
            points = [(cx + (px - cx) * ca - (py - cy) * sa, cy + (px - cx) * sa + (py - cy) * ca)
                      for px, py in points]
    return points


def draw_art(dr, x0, y0, scale, stroke, kind="poweroff"):
    """Katze auf dem Kissen zeichnen; (x0, y0) = linke obere Ecke, scale = Pixel je Einheit,
    stroke = Strich in Pixeln (alles schon in der überabgetasteten Größe).
    kind "poweroff": schlafende Katze mit Z Z, "reboot": Katze mit roter Tasse."""
    sw = max(1, round(stroke))
    bx0, by0 = art_bounds(kind)[:2]
    fills = {"F": WHITE, "R": RED, "D": BLACK}

    def shape(art, d, xf=(), fill=None, line=BLACK):
        for pts, closed in path_points(d):
            p = [(x0 + (px - bx0) * scale, y0 + (py - by0) * scale) for px, py in _move(pts, xf)]
            if art in fills and len(p) > 2:      # wie SVG: auch ein offener Pfad wird gefüllt
                dr.polygon(p, fill=fill or fills[art])
            if art != "D":
                _stroke(dr, p, closed, sw, line)

    if kind == "reboot":
        shape("F", CUSHION, (("translate", 0, PAUSE_CUSHION_DY),), fill=YELLOW)
        for d in CUSHION_TUFTS:
            shape("L", d, (("translate", 0, PAUSE_CUSHION_DY),))
        for art, d, xf in PAUSE_POSE:
            shape(art, d, tuple(xf) + (("translate", PAUSE_DX, 0),))
        return
    shape("F", CUSHION, fill=YELLOW)
    for d in CUSHION_TUFTS:
        shape("L", d)
    for art, d in CAT:
        shape(art, d)
    for d in ZZ:
        shape("L", d, line=BLUE)


# ---------------------------------------------------------------- Text und Layout

def find_font():
    for d in FONT_DIRS:
        if (d / FONT_NAME).exists():
            return str(d / FONT_NAME)
    return FONT_FALLBACK if os.path.exists(FONT_FALLBACK) else None


def font(path, size):
    if path:
        return ImageFont.truetype(path, max(8, round(size)))
    return ImageFont.load_default(size=max(8, round(size)))


def wrap(draw, text, fnt, width):
    """Zeilenumbruch nach Wörtern, damit nichts über den Rand läuft. Bei zwei Zeilen werden
    sie ausgeglichen („Der Stecker kann jetzt / gezogen werden.“ statt eines einzelnen
    „werden.“ in der zweiten Zeile)."""
    lines, line = [], ""
    words = text.split()
    for word in words:
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=fnt) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    lines += [line] if line else []
    if len(lines) == 2:
        splits = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
        fits = [s for s in splits if max(draw.textlength(x, font=fnt) for x in s) <= width]
        if fits:
            lines = list(min(fits, key=lambda s: max(draw.textlength(x, font=fnt) for x in s)))
    return lines


TEXTS = {
    "poweroff": {"title": "Ausgeschaltet",
                 "main": "Der Stecker kann jetzt gezogen werden.",
                 "when": "Heruntergefahren {}",
                 "note": "Grüne LED am Pi aus? Dann ist er fertig."},
    "reboot": {"title": "Kurze Pause",
               "main": "Der Pi startet neu. Bitte den Stecker nicht ziehen.",
               "when": "Neustart gestartet {}",
               "note": "Das dauert ein paar Minuten, dann ist das Dashboard wieder da."},
}


def when_text(when):
    return f"{WEEKDAYS[when.weekday()]} {when.day}.{when.month}. · {when.hour}:{when.minute:02d} Uhr"


def unit(width, height):
    """--u wie im Dashboard (quer min(1vw, 1,667vh), hochkant min(1,45vw, 0,98vh))."""
    if width >= height:
        return min(width / 100, height / 60)
    return min(width * 1.45 / 100, height * 0.98 / 100)


def build(width, height, when, font_path=None, kind="poweroff"):
    """Bild (kind "poweroff" = Ausschaltbild, "reboot" = Neustartbild) in Leserichtung (hochkant schon gedreht), Gestaltungsfarben, noch nicht eingerastet.

    Gezeichnet wird ss-mal so groß und am Ende verkleinert: Kurven werden glatt, und die
    Schrift bekommt gleichmäßige Abstände (bei Originalgröße rundet FreeType jeden Buchstaben
    einzeln, dann stand da „gef ahren“). eink.py macht die grauen Kanten danach wieder hart.
    """
    font_path = font_path or find_font()
    ss = SS if width * height <= 900_000 else 2       # 1600×1200 wäre ×4 zu viel für einen Pi Zero
    u = unit(width, height) * ss
    W, H = width * ss, height * ss
    portrait = height > width
    img = Image.new("RGB", (W, H), WHITE)
    dr = ImageDraw.Draw(img)

    # Texte: Titel groß, Hinweis mittel, Zeitpunkt und LED-Hinweis klein (≥ 1,7 u)
    sizes = {"title": 7 * u, "main": 3.2 * u, "small": 2.3 * u}
    f = {k: font(font_path, v) for k, v in sizes.items()}
    t = TEXTS["reboot" if kind == "reboot" else "poweroff"]
    blocks = [
        (t["title"], "title", 1.4 * u),
        (t["main"], "main", 2.4 * u),
        (t["when"].format(when_text(when)), "small", 0.7 * u),
        (t["note"], "small", 0),
    ]

    # Zeichnung (Kissen samt Katze) 38 u breit quer, 46 u hochkant
    bx0, _, bx1, _ = art_bounds(kind)
    art_scale = (46 if portrait else 38) * u / (bx1 - bx0)
    art_w, art_h = art_size(art_scale, kind)
    margin, gap = 4 * u, (3 if portrait else 4) * u
    text_w = W - 2 * margin if portrait else W - 2 * margin - art_w - gap

    # Text setzen: Zeilen umbrechen und messen. Zeilenhöhe = Schriftgröße (Oberkante der
    # Großbuchstaben bis Unterlänge passt hinein), dazu Abstände je Block.
    lines = []
    for text, key, after in blocks:
        parts = wrap(dr, text, f[key], text_w)
        for n, part in enumerate(parts):
            lead = after if n == len(parts) - 1 else 0.25 * sizes[key]
            lines.append((part, f[key], sizes[key], lead))
    text_h = sum(h + a for _, _, h, a in lines)
    longest = max(dr.textlength(t, font=fn) for t, fn, _, _ in lines)

    def put(x, y, text, fn, size):
        # anchor "ls" = linke Grundlinie; die Grundlinie liegt bei ~0,8 der Schriftgröße
        dr.text((x, y + 0.8 * size), text, font=fn, fill=BLACK, anchor="ls")

    if portrait:
        total = art_h + gap + text_h
        y0 = (H - total) / 2
        draw_art(dr, (W - art_w) / 2, y0, art_scale, 0.6 * u, kind)
        y = y0 + art_h + gap
        for text, fn, h, after in lines:
            put((W - dr.textlength(text, font=fn)) / 2, y, text, fn, h)
            y += h + after
    else:
        x0 = (W - (art_w + gap + longest)) / 2
        draw_art(dr, x0, (H - art_h) / 2, art_scale, 0.6 * u, kind)
        x, y = x0 + art_w + gap, (H - text_h) / 2
        for text, fn, h, after in lines:
            put(x, y, text, fn, h)
            y += h + after
    return img.resize((width, height), Image.BOX) if ss > 1 else img


# ---------------------------------------------------------------- InkyPi-Einstellungen

def load_device(path=DEVICE_JSON):
    with open(path) as f:
        return json.load(f)


def settings_of(device):
    """Auflösung, Drehung und Treiber-Sättigung so, wie InkyPi sie verwendet."""
    res = device.get("resolution") or [800, 480]
    width, height = int(res[0]), int(res[1])
    orientation = device.get("orientation", "horizontal")
    inverted = bool(device.get("inverted_image", False))
    try:
        saturation = float((device.get("image_settings") or {}).get("inky_saturation", 0.5))
    except (TypeError, ValueError):
        saturation = 0.5
    tz = device.get("timezone") or "Europe/Berlin"
    return {"width": width, "height": height, "orientation": orientation, "inverted": inverted,
            "saturation": saturation, "timezone": tz, "display_type": device.get("display_type", "inky")}


def local_now(tz):
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(tz))
    except Exception:
        return datetime.now()


def for_display(img, cfg):
    """Einrasten und drehen wie InkyPis display_manager (hochkant 90°, „inverted“ +180°)."""
    out = eink.snap(img, cfg["saturation"])
    if cfg["orientation"] == "vertical":
        out = out.rotate(90, expand=1)
    if cfg["inverted"]:
        out = out.rotate(180)
    return out


def logical_size(cfg):
    w, h = cfg["width"], cfg["height"]
    return (h, w) if cfg["orientation"] == "vertical" else (w, h)


def forget_image_hash(path=DEVICE_JSON):
    """InkyPi überspringt ein Bild, das gleich dem zuletzt gezeigten ist (Prüfsumme in
    device.json). Das Nachtbild ist die ganze Nacht gleich – nach dem Einschalten bliebe
    sonst das Ausschaltbild stehen. Deshalb die Prüfsumme vergessen (atomar schreiben:
    erst eine neue Datei, dann umbenennen)."""
    device = load_device(path)
    info = device.get("refresh_info") or {}
    if info.get("image_hash") is None:
        return False
    info["image_hash"] = None
    device["refresh_info"] = info
    fd, tmp = tempfile.mkstemp(dir=str(Path(path).parent), prefix=".device-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(device, f, indent=4)
        f.flush()
        os.fsync(f.fileno())
    st = os.stat(path)
    os.chmod(tmp, st.st_mode & 0o777)
    try:
        os.chown(tmp, st.st_uid, st.st_gid)
    except PermissionError:
        pass
    os.replace(tmp, path)
    return True


# ---------------------------------------------------------------- Ausschalten erkennen

_POWEROFF = re.compile(r"^\s*\d+\s+(poweroff|halt)\.target\s+start\b", re.M)


def shutdown_kind(jobs_text):
    """Aus `systemctl list-jobs`: 'poweroff' (auch halt), 'reboot' bzw. None."""
    if _POWEROFF.search(jobs_text):
        return "poweroff"
    if re.search(r"^\s*\d+\s+(reboot|kexec|soft-reboot)\.target\s+start\b", jobs_text, re.M):
        return "reboot"
    return None


def current_shutdown():
    try:
        out = subprocess.run(["systemctl", "list-jobs", "--no-legend", "--no-pager"],
                             capture_output=True, text=True, timeout=10).stdout
    except Exception as e:
        log(f"systemctl list-jobs fehlgeschlagen: {e}")
        return None
    return shutdown_kind(out)


# ---------------------------------------------------------------- Display

def show(img):
    from inky.auto import auto   # erst hier: --png läuft auch ohne Display-Treiber
    display = auto()
    display.set_border(display.BLACK)    # wie InkyPi
    if img.size != (display.width, display.height):
        raise ValueError(f"Bild {img.size} passt nicht zum Display {display.width}x{display.height}")
    return display


def log(msg):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    try:                                 # nur die letzten LOG_KEEP Zeilen behalten
        old = LOG_FILE.read_text().splitlines()[-(LOG_KEEP - 1):] if LOG_FILE.exists() else []
        LOG_FILE.write_text("\n".join(old + [line]) + "\n")
    except OSError:
        pass


def draw_now(cfg, when, kind="poweroff"):
    t0 = time.monotonic()
    img = for_display(build(*logical_size(cfg), when, kind=kind), cfg)
    display = show(img)
    display.set_image(img, saturation=cfg["saturation"])
    display.show()                       # wartet, bis das Display fertig ist (bis ~30 s)
    name = "Neustartbild" if kind == "reboot" else "Ausschaltbild"
    log(f"{name} gezeichnet in {time.monotonic() - t0:.1f} s")


# ---------------------------------------------------------------- nach dem Start sofort neu zeichnen

# InkyPis Hintergrund-Thread wartet nach dem Start zuerst einen ganzen Takt (bei Leon 15 min),
# bevor er das erste Mal zeichnet (refresh_task.py: condition.wait(timeout=sleep_time) am Anfang
# der Schleife). Bis dahin stünde das Ausschaltbild bzw. ein altes Bild auf dem Display. Der Dienst
# inkypi-ausschaltbild-start.service (WantedBy=inkypi.service) startet deshalb mit InkyPi und löst
# dasselbe aus wie der Knopf „Display“ in InkyPis Playlist: POST /display_plugin_instance.
INKYPI_URL = "http://127.0.0.1:80"
SERVER_WAIT = 180        # s, bis die Weboberfläche antwortet (Pi Zero braucht beim Start lange)
REQUEST_TIMEOUT = 240    # s, InkyPi antwortet erst, wenn das Display fertig ist
RETRIES = 3              # Versuche, falls das Plugin beim Start noch kein Netz hat
RETRY_PAUSE = 30         # s zwischen den Versuchen


def active_instance(device, now):
    """Welche Instanz zeigt InkyPi gerade? Wie PlaylistManager.determine_active_playlist: aktive
    Playlists (start ≤ jetzt < end, auch über Mitternacht), die kürzeste gewinnt; darin die Instanz
    am current_plugin_index (die zuletzt gezeigte), sonst die erste. -> (Playlist, Plugin-ID, Name).
    Wie InkyPi zählt auch eine aktive Playlist ohne Plugins (InkyPi zeigt dann nichts) – wir springen
    nicht auf eine andere Playlist aus, sonst stünde ein Bild da, das InkyPi um diese Zeit nie zeigt."""
    hm = now.strftime("%H:%M")

    def active(p):
        start, end = p.get("start_time", "00:00"), p.get("end_time", "24:00")
        return start <= hm < end if start <= end else (hm >= start or hm < end)

    def minutes(p):
        h1, m1 = map(int, p.get("start_time", "00:00").split(":"))
        h2, m2 = map(int, p.get("end_time", "24:00").split(":"))
        d = (h2 * 60 + m2) - (h1 * 60 + m1)
        return d if d > 0 else d + 24 * 60

    playlists = ((device.get("playlist_config") or {}).get("playlists")) or []
    candidates = sorted((p for p in playlists if active(p)), key=minutes)
    if not candidates or not candidates[0].get("plugins"):
        return None
    p = candidates[0]
    idx = p.get("current_plugin_index")
    inst = p["plugins"][idx] if isinstance(idx, int) and 0 <= idx < len(p["plugins"]) else p["plugins"][0]
    return p["name"], inst["plugin_id"], inst["name"]


def _http(url, data=None, timeout=10):
    import urllib.request
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                 headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def wait_for_server(base, limit=SERVER_WAIT, step=3):
    """Wartet, bis InkyPis Weboberfläche antwortet (Type=simple: „gestartet“ heißt nur „Prozess läuft“)."""
    t_end = time.monotonic() + limit
    while True:
        try:
            _http(base + "/", timeout=5)
            return True
        except Exception:
            if time.monotonic() >= t_end:
                return False
            time.sleep(step)


def redraw_after_start(device_path=DEVICE_JSON, base=INKYPI_URL, retries=RETRIES, pause=RETRY_PAUSE,
                       server_wait=SERVER_WAIT):
    import urllib.error
    if not wait_for_server(base, server_wait):
        log(f"Nach dem Start: InkyPi antwortet nach {server_wait} s nicht – es zeichnet beim nächsten Takt")
        return False
    device = load_device(device_path)   # erst jetzt lesen: InkyPi schreibt beim Start in device.json
    cfg = settings_of(device)
    target = active_instance(device, local_now(cfg["timezone"]))
    if not target:
        log("Nach dem Start: keine aktive Playlist mit Plugins – nichts zu zeichnen")
        return False
    playlist, plugin_id, name = target
    body = json.dumps({"playlist_name": playlist, "plugin_id": plugin_id, "plugin_instance": name}).encode()
    for attempt in range(1, retries + 1):
        t0 = time.monotonic()
        try:
            _http(base + "/display_plugin_instance", body, timeout=REQUEST_TIMEOUT)
            log(f"Nach dem Start neu gezeichnet: {name} ({plugin_id}, Playlist {playlist}) "
                f"in {time.monotonic() - t0:.1f} s")
            return True
        except urllib.error.HTTPError as e:
            reason = e.read().decode("utf-8", "replace")[:200].strip()
        except Exception as e:
            reason = f"{type(e).__name__}: {e}"
        log(f"Nach dem Start: Versuch {attempt}/{retries} fehlgeschlagen ({reason})")
        if attempt < retries:
            time.sleep(pause)
    log("Nach dem Start: aufgegeben – InkyPi zeichnet beim nächsten Takt")
    return False


def inkypi_active():
    try:
        r = subprocess.run(["systemctl", "is-active", "--quiet", "inkypi.service"], timeout=10)
        return r.returncode == 0
    except Exception:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ausschaltbild für InkyPi")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--beim-ausschalten", action="store_true", help="vom systemd-Dienst (ExecStop)")
    mode.add_argument("--zeigen", action="store_true", help="sofort aufs Display (InkyPi vorher stoppen)")
    mode.add_argument("--png", metavar="DATEI", help="nur als PNG speichern")
    mode.add_argument("--probe", action="store_true", help="Prüfung bei der Installation")
    mode.add_argument("--nach-dem-start", action="store_true",
                      help="vom Dienst inkypi-ausschaltbild-start: InkyPi sofort neu zeichnen lassen")
    ap.add_argument("--size", help="z. B. 800x480 (nur mit --png; sonst aus device.json)")
    ap.add_argument("--vertical", action="store_true", help="hochkant (nur mit --png)")
    ap.add_argument("--neustart", action="store_true",
                    help="Neustartbild statt Ausschaltbild (mit --png oder --zeigen)")
    ap.add_argument("--time", help='Zeitpunkt, z. B. "2026-11-15 22:14" (nur mit --png)')
    ap.add_argument("--device", default=str(DEVICE_JSON), help="Pfad zu InkyPis device.json")
    a = ap.parse_args(argv)

    if a.png:
        if a.size:
            w, h = (int(v) for v in a.size.lower().split("x"))
            cfg = {"width": w, "height": h, "orientation": "vertical" if a.vertical else "horizontal",
                   "inverted": False, "saturation": 0.5, "timezone": "Europe/Berlin"}
        else:
            cfg = settings_of(load_device(a.device))
        when = datetime.strptime(a.time, "%Y-%m-%d %H:%M") if a.time else local_now(cfg["timezone"])
        img = build(*logical_size(cfg), when, kind="reboot" if a.neustart else "poweroff")
        eink.snap(img, 0.5).save(a.png)     # in Leserichtung, reine Farben
        print(f"gespeichert: {a.png} {img.size}")
        return 0

    if a.nach_dem_start:
        try:
            redraw_after_start(a.device)
        except Exception as e:  # nie mit Fehler enden: systemd würde sonst „failed“ melden
            log(f"Nach dem Start: Fehler: {type(e).__name__}: {e}")
        return 0

    if a.probe:
        cfg = settings_of(load_device(a.device))
        print(f"device.json: {cfg['width']}x{cfg['height']}, {cfg['orientation']}, "
              f"inverted={cfg['inverted']}, Sättigung {cfg['saturation']}, {cfg['display_type']}")
        print(f"Schrift: {find_font() or 'Standardschrift von Pillow (Jost nicht gefunden)'}")
        try:
            import inky.auto  # noqa: F401
            print("Display-Treiber (inky): vorhanden")
        except ImportError as e:
            print(f"Display-Treiber (inky) fehlt: {e}")
            return 1
        out = "/tmp/ausschaltbild-probe.png"
        build(*logical_size(cfg), local_now(cfg["timezone"])).save(out)
        print(f"Vorschau: {out}")
        return 0

    try:
        cfg = settings_of(load_device(a.device))
        if cfg["display_type"] != "inky":
            log(f"display_type = {cfg['display_type']!r}, nichts zu tun (nur Inky-Displays)")
            return 0
        kind = "reboot" if a.neustart else "poweroff"
        if a.beim_ausschalten:
            kind = current_shutdown()
            if kind is None:
                log("kein Ausschalten oder Neustart (Dienst nur gestoppt) – Display bleibt, wie es ist")
                return 0
        elif inkypi_active():
            print("InkyPi läuft noch und belegt das Display. Erst: sudo systemctl stop inkypi.service")
            return 1
        draw_now(cfg, local_now(cfg["timezone"]), kind)
        if forget_image_hash(a.device):
            log("Prüfsumme in device.json zurückgesetzt – InkyPi zeichnet nach dem Start neu")
    except Exception as e:  # nie das Herunterfahren aufhalten
        log(f"Fehler: {type(e).__name__}: {e}")
        return 0 if a.beim_ausschalten else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
