"""Ruhiges Bild (seit 1.57, Taste C): Tageskunst – jeden Tag ein anderes Muster aus Formen und Farben.

Das Datum bestimmt alles: vier der fünf Gestaltungsfarben (Rot, Gelb, Blau, Grün, Schwarz) und Weiß als seltener
Akzent, dazu für jedes Feld der Raster-Kachel eine Form (Viertelkreis, Halbkreis, Kreis, Ring, Streifen, Dreieck),
ihre Farben und ihre Drehung. Derselbe Tag ergibt immer dasselbe Bild (der Zufall hängt nur am Datum), der nächste
Tag ein anderes. Es gibt keine leeren Felder; benachbarte Felder haben nie dieselbe Grundfarbe, damit die Flächen
nicht ineinander übergehen.

Gezeichnet wird nur mit den Displayfarben als Vollflächen – keine Verläufe, kein Grau –, damit das Einrasten
(eink.py) nichts verändern muss. Die Wetterkarte (Datum, Symbol, Temperatur) liegt als HTML darüber, nicht in
dieser Grafik.

  svg(day, width, height)   die Grafik als SVG-Text
  palette(day)              die fünf Farben des Tages (vier Grundfarben + Weiß)
  TILE                      Kantenlänge eines Feldes bei 800 Pixeln Breite (160)
"""
import random
from datetime import date

RED, YELLOW, BLUE, GREEN, BLACK, WHITE = "#E3001B", "#FFE500", "#0082C9", "#2E9E3F", "#000000", "#FFFFFF"
TILE = 160            # Feldgröße in Pixeln bei 800×480 (5 × 3 Felder); bei anderen Breiten wird sie angepasst
KINDS = ["viertel", "halb", "kreis", "ring", "streifen", "dreieck", "viertel", "halb", "kreis"]
SALT = (97, 13)       # aus dem Datum wird day.toordinal() * 97 + 13 – nur damit Nachbartage nicht ähnlich beginnen


def _rng(day):
    return random.Random(day.toordinal() * SALT[0] + SALT[1])


def palette(day):
    """Vier Grundfarben (Reihenfolge = Rolle) und Weiß als Akzent – stabil für denselben Tag."""
    colors = [RED, YELLOW, BLUE, GREEN, BLACK]
    _rng(day).shuffle(colors)
    return colors[:4] + [WHITE]


def grid(width, height):
    """(Spalten, Zeilen, Feldgröße): Die Breite wird in ganze Felder geteilt, die Höhe hat so viele Zeilen,
    wie sie braucht (die letzte Zeile wird abgeschnitten, z. B. bei 1600×1200)."""
    cols = max(1, round(width / TILE))
    size = width / cols
    rows = max(1, -(-int(round(height * 100)) // int(round(size * 100))))
    return cols, rows, size


def _tile(kind, s, bg, a, a2, rot):
    """Ein Feld in seinem eigenen Koordinatensystem 0…s, gedreht um die Mitte."""
    head = (f'<g transform="rotate({rot} {s / 2:.2f} {s / 2:.2f})">'
            f'<rect width="{s:.2f}" height="{s:.2f}" fill="{bg}"/>')
    if kind == "viertel":
        body = (f'<path d="M0,0 H{s:.2f} A{s:.2f},{s:.2f} 0 0 1 0,{s:.2f} Z" fill="{a}"/>'
                f'<path d="M0,0 H{s / 2:.2f} A{s / 2:.2f},{s / 2:.2f} 0 0 1 0,{s / 2:.2f} Z" fill="{a2}"/>')
    elif kind == "halb":
        body = (f'<path d="M0,{s:.2f} A{s / 2:.2f},{s / 2:.2f} 0 0 1 {s:.2f},{s:.2f} Z" fill="{a}"/>'
                f'<path d="M{s / 4:.2f},{s:.2f} A{s / 4:.2f},{s / 4:.2f} 0 0 1 {s * .75:.2f},{s:.2f} Z" fill="{a2}"/>')
    elif kind == "kreis":
        body = (f'<circle cx="{s / 2:.2f}" cy="{s / 2:.2f}" r="{s * .40:.2f}" fill="{a}"/>'
                f'<circle cx="{s / 2:.2f}" cy="{s / 2:.2f}" r="{s * .20:.2f}" fill="{a2}"/>')
    elif kind == "ring":
        body = (f'<circle cx="{s / 2:.2f}" cy="{s / 2:.2f}" r="{s * .42:.2f}" fill="{a}"/>'
                f'<circle cx="{s / 2:.2f}" cy="{s / 2:.2f}" r="{s * .22:.2f}" fill="{bg}"/>'
                f'<circle cx="{s / 2:.2f}" cy="{s / 2:.2f}" r="{s * .09:.2f}" fill="{a2}"/>')
    elif kind == "streifen":
        body = "".join(f'<rect x="0" y="{s * (.08 + .3 * n):.2f}" width="{s:.2f}" height="{s * .17:.2f}" fill="{a}"/>'
                       for n in range(3))
    else:  # dreieck
        body = (f'<path d="M0,0 L{s:.2f},{s:.2f} L0,{s:.2f} Z" fill="{a}"/>'
                f'<path d="M0,{s * .45:.2f} L{s * .55:.2f},{s:.2f} L0,{s:.2f} Z" fill="{a2}"/>')
    return head + body + "</g>"


def svg(day, width, height):
    """Das Tagesbild als SVG-Text (viewBox = Pixel). `day` ist ein datetime.date."""
    pal = palette(day)
    base = pal[:4]
    rnd = _rng(day)
    rnd.shuffle([0] * 5)          # den Zufallsstrom hinter palette() fortsetzen (palette mischt 5 Farben)
    cols, rows, s = grid(width, height)
    out = [f'<svg class="ru-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
           f'preserveAspectRatio="xMidYMid slice" shape-rendering="geometricPrecision" aria-hidden="true">',
           f'<rect width="{width}" height="{height}" fill="{base[0]}"/>']
    seen = {}
    for j in range(rows):
        for i in range(cols):
            bgs = [c for c in base if c not in (seen.get((i - 1, j)), seen.get((i, j - 1)))]
            bg = rnd.choice(bgs)
            seen[(i, j)] = bg
            others = [c for c in pal if c != bg]
            a = rnd.choice(others if rnd.random() < .85 else [WHITE])
            a2 = rnd.choice([c for c in pal if c not in (a, bg)])
            kind = rnd.choice(KINDS)
            rot = rnd.choice((0, 90, 180, 270))
            out.append(f'<g transform="translate({i * s:.2f},{j * s:.2f})">{_tile(kind, s, bg, a, a2, rot)}</g>')
    out.append("</svg>")
    return "".join(out)
