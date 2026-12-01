"""OSM-Kacheln simulieren (nie echtes Netz): kartenausschnitt.get_tile liefert selbstgemalte Kacheln in den Farben des
OSM-Standardstils (Grund #f2efe9, Wasser #aad3df, Park #c8facc, Straßen weiß mit grauem Umriss, größere gelb/orange,
Gebäude #d9d0c9, graue Schrift). Es sind KEINE echten Karten – sie prüfen nur Zuschnitt, Lage der Zeichen und die
Umfärbung; die Farbschwellen selbst müssen an echten Kacheln mit `python kartenausschnitt.py …` nachgestellt werden."""
import io
import random

from PIL import Image, ImageDraw

BG, WATER, PARK, BUILD, CASE = (242, 239, 233), (170, 211, 223), (200, 250, 204), (217, 208, 201), (187, 187, 187)
CALLS = []


def tile_png(z, x, y):
    rnd = random.Random(f"{z}/{x}/{y}")
    im = Image.new("RGB", (256, 256), BG)
    d = ImageDraw.Draw(im)
    if x % 3 == 0:  # ein „Fluss“ quer durch jede dritte Spalte
        d.polygon([(150, 0), (256, 0), (256, 256), (200, 256), (170, 120)], fill=WATER)
    if (x + y) % 2 == 0:
        d.rectangle((10, 20, 100, 90), fill=PARK)
    for _ in range(14):  # Gebäude mit Umriss
        gx, gy = rnd.randrange(0, 230), rnd.randrange(0, 230)
        d.rectangle((gx, gy, gx + rnd.randrange(8, 24), gy + rnd.randrange(8, 20)), fill=BUILD, outline=(196, 183, 169))
    for k in range(3):  # Wohnstraßen: weißer Kern, grauer Umriss
        yy = 40 + 80 * k + rnd.randrange(-6, 6)
        d.line([(0, yy), (256, yy + 10)], fill=CASE, width=7)
        d.line([(0, yy), (256, yy + 10)], fill=(255, 255, 255), width=5)
    d.line([(90, 0), (110, 256)], fill=(230, 160, 80), width=9)  # Hauptstraße (orange Umriss, gelbe Füllung)
    d.line([(90, 0), (110, 256)], fill=(247, 250, 191), width=6)
    d.text((40, 120), "Strasse", fill=(60, 60, 60))  # Schrift
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def install(ka, ausfall=False):
    """ka: das Modul kartenausschnitt, so wie das Plugin es geladen hat (render.py: plugins.tagesdashboard.kartenausschnitt)."""
    def fake(session, cache_dir, z, x, y, now=None):
        CALLS.append((z, x, y))
        return None if ausfall else tile_png(z, x, y)
    ka.get_tile = fake
