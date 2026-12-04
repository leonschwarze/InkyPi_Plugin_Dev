"""Farbwandlung (shared/eink.py, schnelle Fassung seit 1.73) liefert Pixel für Pixel dasselbe wie die Referenz.

  python dev/test_eink_gleich.py

Die schnelle Fassung rechnet je verschiedenem Farbwert statt je Pixel. Dieser Test hält das Ergebnis fest: Testbilder mit
Kantenglättung, Grauflächen, Orange, Verläufen und Rauschen gegen dev/eink_referenz.py (das alte Verfahren je Pixel)."""
import importlib.util
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
FAILED = []


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


neu = load("eink_neu", ROOT / "shared" / "eink.py")
alt = load("eink_referenz", ROOT / "dev" / "eink_referenz.py")


def check(condition, name):
    print(("OK     " if condition else "FEHLER ") + name)
    if not condition:
        FAILED.append(name)


def vergleich(name, rgb):
    a, n = alt.classify(rgb), neu.classify(rgb)
    check(np.array_equal(a, n), f"{name}: identisch ({int((a != n).sum())} Pixel anders)")


def dashboard_aehnlich(w, h, ss=3):
    """Gezeichnet in dreifacher Größe und verkleinert: Kantenglättung wie bei Chromium."""
    im = Image.new("RGB", (w * ss, h * ss), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([10 * ss, 10 * ss, (w // 2) * ss, 60 * ss], fill=(227, 0, 27))
    d.rectangle([(w // 2) * ss, 10 * ss, (w - 10) * ss, 60 * ss], fill=(233, 50, 45))        # Nextcloud-Rot
    d.ellipse([30 * ss, 80 * ss, 130 * ss, 180 * ss], fill=(255, 140, 0))                      # Orange
    d.ellipse([150 * ss, 80 * ss, 250 * ss, 180 * ss], outline=(0, 130, 201), width=4 * ss)
    d.rectangle([10 * ss, 200 * ss, (w - 10) * ss, 260 * ss], fill=(200, 200, 200))             # Grauflächen
    d.rectangle([10 * ss, 270 * ss, (w - 10) * ss, 320 * ss], fill=(90, 90, 90))
    d.polygon([(300 * ss, 90 * ss), (420 * ss, 200 * ss), (330 * ss, 190 * ss)], fill=(255, 226, 122))
    for i in range(0, 300, 7):
        d.line([(i * ss, 330 * ss), ((i * 2) % w * ss, h * ss - 5)], fill=(0, 0, 0), width=ss)
    return np.asarray(im.resize((w, h), Image.LANCZOS))


vergleich("Dashboard-ähnlich 800x480", dashboard_aehnlich(800, 480))
vergleich("Dashboard-ähnlich 480x800", dashboard_aehnlich(480, 800))
rng = np.random.default_rng(7)
vergleich("Zufallsrauschen 120x80", rng.integers(0, 256, (80, 120, 3), dtype=np.uint8))
g = np.zeros((200, 300, 3), np.uint8)
g[..., 0] = np.linspace(0, 255, 300)[None, :]
g[..., 1] = 255 - g[..., 0]
g[..., 2] = np.linspace(0, 255, 200)[:, None]
vergleich("Farbverlauf", g)
vergleich("einfarbig weiß", np.full((50, 70, 3), 255, np.uint8))
vergleich("ein Pixel", np.array([[[200, 30, 30]]], np.uint8))
vergleich("Breite/Höhe nicht durch 4 teilbar", dashboard_aehnlich(803, 481))

img = dashboard_aehnlich(800, 480)
t = time.perf_counter(); alt.classify(img); t_alt = time.perf_counter() - t
t = time.perf_counter(); neu.classify(img); t_neu = time.perf_counter() - t
print(f"Zeit je Bild: Referenz {t_alt:.2f} s, schnelle Fassung {t_neu:.2f} s")
check(t_neu < t_alt, "schnelle Fassung ist nicht langsamer als die Referenz")

print("\nALLES OK" if not FAILED else f"\n{len(FAILED)} Fehler.")
sys.exit(1 if FAILED else 0)
