"""Kartenausschnitt für die Seite „Abfahrt“ (seit 1.66): Zuhause, Einstiegshaltestellen und Entfernung auf einen Blick.

Quelle: OpenStreetMap-Standardkacheln (https://tile.openstreetmap.org/{z}/{x}/{y}.png). Nutzungsregeln der Kachel-Server
(operations.osmfoundation.org/policies/tiles): eigener User-Agent, Kacheln behalten statt jedes Mal laden, Quellenangabe.
Deshalb: jede Kachel wird einmal geladen und 30 Tage auf dem Pi aufbewahrt (ein Ausschnitt sind 4–9 Kacheln, die Haltestellen
ändern sich selten). Fällt der Abruf aus, gilt die alte Kachel; fehlt sie ganz, gibt `build` None zurück und die Seite
zeigt die Karten ohne Kartenausschnitt.

Die Kacheln sind bunt und voller Schrift. `recolor` macht daraus ein Bild aus den Displayfarben: Wasser blau, Grünflächen
grün, Straßen schwarz (Umriss der Straße), alles andere weiß; die Schrift der Kachel fällt weg (bei 300 Pixeln Breite
wäre sie nur Gekrümel). Die Schwellen stehen oben als Zahlen, weil sie an echten Kacheln nachjustiert werden müssen:
`python kartenausschnitt.py 50.7374 7.0982 50.7323 7.0970 --out karte.png` zeigt das Ergebnis (braucht Netz).

Auf dem Bild stehen danach in einem SVG: ein Maßstab, Zuhause (schwarzer Kreis mit Haus), die Haltestellen (gelbes Schild mit
grünem H) mit Name und Fußweg, und die Quellenangabe. Das SVG hat dieselbe Größe wie das Kartenbild (Bildpunkte = Anzeige).
"""
import base64
import io
import logging
import math
import os
import time

import requests

logger = logging.getLogger(__name__)

TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
USER_AGENT = "InkyPi-Tagesdashboard (privates E-Ink-Display; Kacheln werden 30 Tage zwischengespeichert)"
TILE = 256
Z_MIN, Z_MAX = 13, 16     # 16: ein Bildpunkt ≈ 1,5 m (Bonn). Weiter hinein wäre bei 300 Punkten Breite nur eine Straßenkreuzung.
MARGIN = 46               # Rand in Bildpunkten um die äußersten Punkte (Platz für Schild und Beschriftung)
CACHE_DAYS = 30
TIMEOUT = 8
MAX_TILES = 12            # Schutz: nie mehr als so viele Kacheln für ein Bild
ATTRIBUTION = "© OpenStreetMap-Mitwirkende"

# ---- Farbschwellen der Kacheln (OSM-Carto-Standard); an echten Kacheln prüfen ------------------------------------------
BG = (242, 239, 233)      # Grundfarbe der Kachel
TEXT_LUM = 140            # dunklere Punkte = Schrift/Bahnlinie: werden weiß
CASING_LUM = (140, 205)   # neutrale Grautöne dazwischen = Straßenumriss: schwarz
NEUTRAL = 10              # so weit dürfen r, g, b bei „neutralem Grau“ auseinander liegen
WARM = 45                 # r − b darüber (gelb, orange, rosa: größere Straßen): schwarz
MIN_NEIGHBOURS = 2        # Straßenpunkte mit weniger schwarzen Nachbarn gelten als Schriftkrümel
BLACK, WHITE, BLUE, GREEN = (0, 0, 0), (255, 255, 255), (0, 130, 201), (46, 158, 63)


# ---------------------------------------------------------------------------------------------------------------------
# Web-Mercator
# ---------------------------------------------------------------------------------------------------------------------
def world_px(lat, lon, z):
    """Lage auf der Weltkarte in Bildpunkten (Kacheln von 256) bei Zoom z."""
    n = TILE * 2 ** z
    x = (lon + 180.0) / 360.0 * n
    s = math.sin(math.radians(max(-85.05, min(85.05, lat))))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def metres_per_px(lat, z):
    return 156543.03392 * math.cos(math.radians(lat)) / 2 ** z


def plan(points, w, h):
    """Zoom und Ausschnitt so wählen, dass alle Punkte (lat, lon) mit Rand in w×h passen.
    -> (z, x0, y0): linke obere Ecke des Ausschnitts in Weltbildpunkten bei Zoom z."""
    for z in range(Z_MAX, Z_MIN - 1, -1):
        xy = [world_px(lat, lon, z) for lat, lon in points]
        xs, ys = [p[0] for p in xy], [p[1] for p in xy]
        if max(xs) - min(xs) <= w - 2 * MARGIN and max(ys) - min(ys) <= h - 2 * MARGIN:
            break
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return z, cx - w / 2, cy - h / 2


# ---------------------------------------------------------------------------------------------------------------------
# Kacheln holen und merken
# ---------------------------------------------------------------------------------------------------------------------
def _tile_file(cache_dir, z, x, y):
    return os.path.join(cache_dir, f"{z}_{x}_{y}.png")


def get_tile(session, cache_dir, z, x, y, now=None):
    """Kachel als PNG-Bytes oder None. Frische Kopie im Ordner > Abruf > alte Kopie."""
    now = time.time() if now is None else now
    path = _tile_file(cache_dir, z, x, y)
    old = None
    try:
        with open(path, "rb") as f:
            old = f.read()
        if now - os.path.getmtime(path) < CACHE_DAYS * 86400:
            return old
    except OSError:
        pass
    try:
        r = session.get(TILE_URL.format(z=z, x=x, y=y), timeout=TIMEOUT)
        r.raise_for_status()
        if r.content[:4] != b"\x89PNG":
            raise ValueError("keine PNG-Kachel")
        try:
            os.makedirs(cache_dir, exist_ok=True)
            tmp = path + ".tmp"
            with open(tmp, "wb") as f:
                f.write(r.content)
            os.replace(tmp, path)
        except OSError as exc:  # Ablage kaputt: Kachel trotzdem benutzen
            logger.warning("Kachel %s/%s/%s nicht gespeichert (%s)", z, x, y, exc)
        return r.content
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Kachel %s/%s/%s nicht abrufbar (%s)%s", z, x, y, exc, " – alte Kopie" if old else "")
        return old


# ---------------------------------------------------------------------------------------------------------------------
# Farben
# ---------------------------------------------------------------------------------------------------------------------
STILE = ("detail", "haupt", "ruhig", "grob", "plan")
STIL = "plan"   # seit 1.69: Umkreis-Plan – nur Wasser und große Grünflächen als weiche Formen, keine Straßen; Ringe und Haltestellen setzt das SVG
                # (1.66 zeigte alle Straßen = "detail", 1.67 "haupt", 1.68 "grob": Hauptstraßen, aber auf echten Kacheln zerrissen)
PLAN_MIN = 11      # Stil "plan": Flächen schmaler als so viele Bildpunkte verschwinden (Öffnung: erst schrumpfen, dann wachsen)
PLAN_ROUND = 7     # Stil "plan": Mehrheitsfilter danach, rundet die Ecken ab
CELL = 8        # Stil "grob": Flächen werden in Zellen dieser Größe entschieden (kleinere Flecken verschwinden)


def recolor(rgb, stil="detail"):
    """RGB-Feld (H×W×3, uint8) einer Kachel -> Feld nur aus Weiß, Schwarz, Blau, Grün.
    stil: "detail" = alle Straßen als Umriss; "haupt" = nur größere Straßen (gelb/orange/rosa gefüllt), dicker, Flächen geglättet;
    "ruhig" = nur Wasser, Grün und die größten Straßen, stark geglättet; "grob" = Wasser, große Grünflächen, Hauptstraßen in Zellen;
    "plan" = nur Wasser und Grünflächen, weich gerundet, keine Straßen (seit 1.69)."""
    import numpy as np
    a = rgb.astype(np.int32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    lum = (299 * r + 587 * g + 114 * b) // 1000
    out = np.empty(rgb.shape, np.uint8)
    out[:] = WHITE
    water = (b > g + 4) & (b > r + 25) & (lum > 120)
    green = (g > r + 10) & (g > b + 10) & (lum > 120)
    neutral = (abs(r - g) < NEUTRAL) & (abs(g - b) < NEUTRAL) & (lum >= CASING_LUM[0]) & (lum <= CASING_LUM[1])
    warm = ((r - b) > WARM) & (lum > TEXT_LUM) & ~green & ~water
    if stil == "plan":   # keine Straßen: Rhein und größere Parks als ruhige, runde Flächen
        water, green = _plan_area(water), _plan_area(green)
        green &= ~water
        road = np.zeros_like(water)
    elif stil == "grob":
        water, green = _blocks(water, 0.40), _blocks(green, 0.45)
        green &= ~water
        road = _grow(_shrink(warm & ~water, 3), 5)   # Erosion entfernt Striche unter 3 Punkten Breite, Dilation macht die Hauptstraßen kräftig
    elif stil == "detail":
        road = _despeckle((neutral | warm) & ~water & ~green)
    else:
        big = 5 if stil == "haupt" else 9
        water, green = _smooth(water, big), _smooth(green, big)
        road = _grow(_smooth(warm & ~water & ~green, 3), 3 if stil == "haupt" else 5)
        if stil == "ruhig":   # nur lange, zusammenhängende Straßen: kleine Reste verschwinden
            road = _smooth(road, 5)
    out[green] = GREEN
    out[water] = BLUE
    out[road & ~water] = BLACK
    return out


def _blocks(mask, share):
    """Fläche in Zellen (CELL Punkte) entscheiden: Zelle ist „voll“, wenn mehr als `share` ihrer Punkte gesetzt sind; dann einzelne
    Zellen entfernen (Median 3) und die Ränder abrunden (Median 5). Aus Baum-Symbolen, Spielplätzen und Schriftresten werden so
    wenige, ruhige Flächen."""
    import numpy as np
    from PIL import Image, ImageFilter
    hh, ww = mask.shape
    ch, cw = -(-hh // CELL), -(-ww // CELL)
    pad = np.zeros((ch * CELL, cw * CELL), bool)
    pad[:hh, :ww] = mask
    frac = pad.reshape(ch, CELL, cw, CELL).mean(axis=(1, 3))
    grid = Image.fromarray(((frac > share) * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(3))
    big = grid.resize((cw * CELL, ch * CELL), Image.NEAREST).filter(ImageFilter.MedianFilter(5))
    return np.asarray(big)[:hh, :ww] > 127


def _plan_area(mask):
    """Fläche für den Umkreis-Plan: erst die Lücken schließen (Baum-Symbole, Schriftreste im Park), dann alles Schmale entfernen
    (Öffnung mit PLAN_MIN Punkten – große Flächen behalten ihre Größe, anders als bei einem reinen Mehrheitsfilter), dann die Ecken runden."""
    return _smooth(_grow(_shrink(_smooth(mask, 5), PLAN_MIN), PLAN_MIN), PLAN_ROUND)


def _shrink(mask, size):
    """Linien um (size−1)/2 Punkte verdünnen: dünne Reste (Schrift, Gebäudekanten) fallen weg."""
    import numpy as np
    from PIL import Image, ImageFilter
    im = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(size))
    return np.asarray(im) > 127


def _smooth(mask, size):
    """Mehrheitsfilter: rundet Flächen ab und entfernt kleine Flecken (Hausumrisse, Spielplätze, Schriftreste)."""
    import numpy as np
    from PIL import Image, ImageFilter
    im = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(size))
    return np.asarray(im) > 127


def _grow(mask, size):
    """Linien um (size−1)/2 Punkte verdicken."""
    import numpy as np
    from PIL import Image, ImageFilter
    im = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(size))
    return np.asarray(im) > 127


def _despeckle(mask):
    """Einzelne Punkte und kurze Krümel (Reste der Kachelschrift) entfernen: ein Straßenpunkt braucht mindestens
    MIN_NEIGHBOURS Nachbarn unter den acht um ihn herum."""
    import numpy as np
    p = np.pad(mask, 1).astype(np.uint8)
    n = sum(p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy, dx) != (0, 0))
    return mask & (n >= MIN_NEIGHBOURS)


# ---------------------------------------------------------------------------------------------------------------------
# Bild und Zeichnung
# ---------------------------------------------------------------------------------------------------------------------
def base_image(session, cache_dir, z, x0, y0, w, h, stil=STIL):
    """Zusammengesetzter, umgefärbter Ausschnitt (PIL-Bild w×h) oder None, wenn eine Kachel ganz fehlt."""
    from PIL import Image
    import numpy as np
    tx0, ty0 = int(x0 // TILE), int(y0 // TILE)
    tx1, ty1 = int((x0 + w - 1) // TILE), int((y0 + h - 1) // TILE)
    if (tx1 - tx0 + 1) * (ty1 - ty0 + 1) > MAX_TILES:
        return None
    canvas = Image.new("RGB", ((tx1 - tx0 + 1) * TILE, (ty1 - ty0 + 1) * TILE), BG)
    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            raw = get_tile(session, cache_dir, z, tx, ty)
            if raw is None:
                return None
            canvas.paste(Image.open(io.BytesIO(raw)).convert("RGB"), ((tx - tx0) * TILE, (ty - ty0) * TILE))
    ox, oy = int(round(x0 - tx0 * TILE)), int(round(y0 - ty0 * TILE))
    crop = canvas.crop((ox, oy, ox + w, oy + h))
    return Image.fromarray(recolor(np.asarray(crop), stil), "RGB")


def _png_uri(img):
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _text_w(text, px):
    return len(text) * px * 0.52 + 4   # Jost SemiBold, grob: reicht für das Ausweichen der Beschriftungen


def layout(home_xy, stops, w, h):
    """Beschriftungen platzieren: rechts vom Schild, am rechten Rand links; bei Überlappung nach unten/oben ausweichen.
    stops: [{x, y, name, walk_min}] -> dieselben Einträge mit tx, ty (Textanfang/-grundlinie), anchor."""
    boxes = [(home_xy[0] - 17, home_xy[1] - 17, home_xy[0] + 17, home_xy[1] + 17)]
    placed = []
    for s in stops:
        tw = max(_text_w(s["name"], 17), 40)
        left = s["x"] + 19 + tw > w - 3
        x1 = s["x"] - 19 - tw if left else s["x"] + 19
        for dy in (0, 30, -30, 60, -60):
            y1 = min(max(s["y"] - 10 + dy, 2), h - 28)
            box = (x1, y1, x1 + tw, y1 + 24)
            if not any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in boxes):
                break
        boxes.append(box)
        boxes.append((s["x"] - 15, s["y"] - 15, s["x"] + 15, s["y"] + 15))
        placed.append({**s, "tx": (x1 + tw if left else x1), "ty": box[1] + 15, "anchor": "end" if left else "start"})
    return placed


RING_M = (100, 250, 500, 1000, 2000)   # mögliche Entfernungsringe um das Zuhause (Meter)


def rings(home_xy, mpp, w, h, boxes):
    """Entfernungsringe (höchstens zwei): die Radien aus RING_M, die als Kreis gut ins Bild passen (nicht winzig, nicht größer als
    drei Viertel der kleineren Bildseite). Jeder Ring bekommt eine Beschriftung auf dem Kreis: erst oben rechts, sonst unten rechts,
    oben links, unten links – an der ersten Stelle, die im Bild liegt und kein Schild, keinen Namen und keine andere Beschriftung berührt.
    -> [{r, label, x, y}] (x, y = Mitte des Textes)"""
    lo, hi = 0.18 * min(w, h), 0.75 * min(w, h)
    chosen = [m for m in RING_M if lo <= m / mpp <= hi][:2]
    out, taken = [], list(boxes)
    for m in chosen:
        r = m / mpp
        label = f"{m} m"
        tw, th = _text_w(label, 15) + 6, 20
        spot = None
        for ang in (-45, 45, -135, 135, -20, 20, -160, 160, -70, 70):
            x = home_xy[0] + r * math.cos(math.radians(ang))
            y = home_xy[1] + r * math.sin(math.radians(ang))
            box = (x - tw / 2, y - th / 2, x + tw / 2, y + th / 2)
            if box[0] < 2 or box[1] < 2 or box[2] > w - 2 or box[3] > h - 2:
                continue
            if any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in taken):
                continue
            spot = (x, y, box)
            break
        out.append({"r": r, "label": label, "x": spot[0] if spot else None, "y": spot[1] if spot else None})
        if spot:
            taken.append(spot[2])
    return out


# Symbole (Linienstil, 20×20); `currentColor` übernimmt die Textfarbe
_ICONS = {
    "bus": '<rect x="3" y="2.5" width="14" height="12.5" rx="2.6"/><path d="M3 9H17"/><circle cx="6.6" cy="17.2" r="1.3" fill="currentColor"/><circle cx="13.4" cy="17.2" r="1.3" fill="currentColor"/>',
    "tram": '<rect x="4" y="3.5" width="12" height="12" rx="2.6"/><path d="M4 10H16M7.5 1.2H12.5M10 1.2V3.5M6.5 18.3L8 15.5M13.5 18.3L12 15.5"/>',
    "zug": '<rect x="4" y="2.5" width="12" height="12.5" rx="3"/><path d="M4 9H16M7 17.6L8.4 15M13 17.6L11.6 15"/><circle cx="7.4" cy="12" r="0.9" fill="currentColor"/><circle cx="12.6" cy="12" r="0.9" fill="currentColor"/>',
    "walk": '<circle cx="10.5" cy="3.6" r="1.7" fill="currentColor"/><path d="M10.5 6.4V12M10.5 8.2L7 10.4M10.5 8.2L14 10.2M10.5 12L7.4 17.4M10.5 12L13.6 17.4"/>',
    "rad": '<circle cx="5" cy="13.5" r="3.4"/><circle cx="15" cy="13.5" r="3.4"/><path d="M5 13.5L8.5 6.5H12.2L15 13.5M8.5 6.5L10.4 13.5H5M11.4 4.6H13.8"/>',
    "house": '<path d="M2.6 10.2L10 3.4L17.4 10.2M4.6 8.6V17H15.4V8.6"/><path d="M8.4 17V12.2H11.6V17"/>',
}


def icon(name, size="1.05em", color="currentColor", width=1.8):
    """Kleines Linien-Symbol als SVG-Text (Größe in em, damit es mit der Schrift mitwächst)."""
    body = _ICONS.get(name)
    if not body:
        return ""
    return (f'<svg class="wr-ic" width="{size}" height="{size}" viewBox="0 0 20 20" fill="none" stroke="{color}" '
            f'stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{body}</svg>')


def _esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _h_sign(x, y, r=15):
    """Haltestellenschild: gelbe Scheibe, grüner Rand, grünes H."""
    k = r / 12.0
    return (f'<g transform="translate({x:.1f} {y:.1f}) scale({k:.3f})"><circle r="10.4" fill="#FFC400" stroke="#2E9E3F" stroke-width="2.2"/>'
            '<path d="M-3.7 -5.2V5.2M3.7 -5.2V5.2M-3.7 0H3.7" fill="none" stroke="#2E9E3F" stroke-width="2.6" stroke-linecap="round"/></g>')


def svg(m):
    """Fertiges SVG: Kartenbild + Zuhause + Haltestellen (Maßstab und Quellenangabe setzt die Seite als HTML darüber, damit
    sie nie abgeschnitten werden). Das SVG wird nicht skaliert, nur mittig beschnitten: Bildpunkte der Kachel = Bildpunkte des Displays."""
    w, h = m["w"], m["h"]
    hx, hy = m["home"]
    parts = [f'<image href="{m["src"]}" x="0" y="0" width="{w}" height="{h}" image-rendering="pixelated"/>']
    for rg in m.get("rings") or []:   # gestrichelte Entfernungsringe um das Zuhause (Stil "plan")
        parts.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="{rg["r"]:.1f}" fill="none" stroke="#000" stroke-width="2.4" stroke-dasharray="9 7"/>')
        if rg["x"] is not None:
            parts.append(f'<text x="{rg["x"]:.1f}" y="{rg["y"] + 5:.1f}" text-anchor="middle" class="wr-mt wr-mt2">{_esc(rg["label"])}</text>')
    for s in m["stops"]:   # gepunktete Luftlinie Zuhause → Haltestelle
        parts.append(f'<path d="M{hx:.1f} {hy:.1f}L{s["x"]:.1f} {s["y"]:.1f}" stroke="#000" stroke-width="3" stroke-dasharray="1 6" '
                     'stroke-linecap="round" fill="none"/>')
    for s in m["stops"]:
        parts.append(_h_sign(s["x"], s["y"]))
        if s.get("letter"):   # schwarzer Kreis mit Buchstabe oben rechts am Schild; derselbe Buchstabe steht auf der Verbindungskarte
            parts.append(f'<g transform="translate({s["x"] + 9:.1f} {s["y"] - 25:.1f})"><circle cx="9" cy="9" r="10" fill="#000" stroke="#fff" stroke-width="2"/>'
                         f'<text x="9" y="14.7" text-anchor="middle" class="wr-bl">{_esc(s["letter"])}</text></g>')
        parts.append(f'<text x="{s["tx"]:.1f}" y="{s["ty"] + 3:.1f}" text-anchor="{s["anchor"]}" class="wr-mt">{_esc(s["name"])}</text>')
    parts.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="15" fill="#000"/>'
                 f'<g transform="translate({hx - 10:.1f} {hy - 10:.1f})" color="#fff">{icon("house", "20", "#fff", 1.8)}</g>')
    return (f'<svg class="wr-map" width="{w}" height="{h}" viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg">'
            + "".join(parts) + "</svg>")


def build(home, stops, size, cache_dir, session=None, stil=STIL):
    """Kartenausschnitt für Zuhause `home` (lat, lon) und `stops` [{name, lat, lon, walk_min}] in `size` = (w, h) Bildpunkten.
    -> {"svg": …} oder None (keine Punkte, Kachel fehlt, Fehler). Wirft nie."""
    try:
        stops = [s for s in stops if s.get("lat") is not None and s.get("lon") is not None][:4]
        if not stops or None in home:
            return None
        w, h = int(size[0]), int(size[1])
        session = session or requests.Session()
        if str(session.headers.get("User-Agent") or "").lower().startswith("python-requests"):
            session.headers["User-Agent"] = USER_AGENT
        z, x0, y0 = plan([home] + [(s["lat"], s["lon"]) for s in stops], w, h)
        img = base_image(session, cache_dir, z, x0, y0, w, h, stil)
        if img is None:
            return None
        place = lambda lat, lon: tuple(v - o for v, o in zip(world_px(lat, lon, z), (x0, y0)))  # noqa: E731
        hxy = place(*home)
        pts = [{"x": place(s["lat"], s["lon"])[0], "y": place(s["lat"], s["lon"])[1], "name": s["name"], "walk_min": s.get("walk_min"), "letter": s.get("letter")}
               for s in stops]
        mpp = metres_per_px(home[0], z)
        scale_m = 100 if 100 / mpp < w / 3 else 500
        placed = layout(hxy, pts, w, h)
        ring_list = []
        if stil == "plan":
            boxes = [(hxy[0] - 17, hxy[1] - 17, hxy[0] + 17, hxy[1] + 17)]
            for p in placed:   # Platz von Schild, Buchstabe und Namen freihalten (grob: Name 24 Punkte hoch, Breite wie in layout)
                tw = max(_text_w(p["name"], 17), 40)
                x1 = p["tx"] - tw if p["anchor"] == "end" else p["tx"]
                boxes += [(p["x"] - 19, p["y"] - 34, p["x"] + 30, p["y"] + 19), (x1, p["ty"] - 15, x1 + tw, p["ty"] + 9)]
            ring_list = rings(hxy, mpp, w, h, boxes)
        m = {"src": _png_uri(img), "w": w, "h": h, "home": hxy, "stops": placed, "rings": ring_list,
             "scale_px": round(scale_m / mpp), "scale_m": scale_m, "zoom": z}
        # Mit Ringen steht die Entfernung am Ring: kein zusätzlicher Maßstab
        return {"svg": svg(m), "zoom": z, "scale_px": (None if ring_list else m["scale_px"]), "scale_m": scale_m,
                "attr": ATTRIBUTION}
    except Exception:  # Zusatz: ohne Karte steht die Seite trotzdem
        logger.exception("Kartenausschnitt nicht erzeugt")
        return None


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Kartenausschnitt einmal mit echten Kacheln erzeugen (zum Einstellen der Farbschwellen)")
    ap.add_argument("coords", nargs="+", type=float, help="lat lon des Zuhauses, dann je Haltestelle lat lon")
    ap.add_argument("--out", default="karte.png")
    ap.add_argument("--size", default="300x300")
    ap.add_argument("--cache", default="kartenkacheln")
    ap.add_argument("--stil", default=STIL, choices=STILE)
    a = ap.parse_args()
    ll = list(zip(a.coords[::2], a.coords[1::2]))
    sw, sh = (int(v) for v in a.size.split("x"))
    sess = requests.Session()
    sess.headers["User-Agent"] = USER_AGENT
    zz, xx, yy = plan(ll, sw, sh)
    im = base_image(sess, a.cache, zz, xx, yy, sw, sh, a.stil)
    if im is None:
        raise SystemExit("Kacheln nicht abrufbar")
    im.save(a.out)
    print(f"{a.out}: Zoom {zz}, {sw}×{sh} Bildpunkte")
