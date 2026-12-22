"""Ruhiges Bild (Taste C, seit 1.57): Tageskunst und Seitenrangfolge im Hilfsbild.

  python dev/test_tageskunst.py

Geprüft wird:
  * dasselbe Datum ergibt dieselbe Grafik, Nachbartage ergeben andere (Zufall hängt nur am Datum)
  * Palette: vier verschiedene Grundfarben plus Weiß, nur Displayfarben
  * Raster: Feldzahl für 800×480, 480×800, 1600×1200, 600×448; keine zwei benachbarten Felder mit gleicher Grundfarbe
  * die Grafik enthält nur Displayfarben (keine Verläufe, kein Grau)
  * hilfsbild.pruefen: „ruhig“ aus der Zustandsdatei, Rangfolge hilfe > wetter > ruhig, nachts nichts, danach einmal frisch
"""
import json
import re
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tagesdashboard"))
import hilfsbild  # noqa: E402
import tageskunst as tk  # noqa: E402

fails = 0


def check(cond, msg):
    global fails
    print(("ok    " if cond else "FEHLER") + " " + msg)
    if not cond:
        fails += 1


DISPLAY = {tk.RED, tk.YELLOW, tk.BLUE, tk.GREEN, tk.BLACK, tk.WHITE}
d = date(2026, 11, 29)

# ---------------------------------------------------------------- Determinismus
check(tk.svg(d, 800, 480) == tk.svg(d, 800, 480), "gleiches Datum -> gleiche Grafik")
check(all(tk.svg(d + timedelta(days=i), 800, 480) != tk.svg(d, 800, 480) for i in range(1, 15)), "die nächsten 14 Tage sehen anders aus")
check(tk.svg(d, 800, 480) != tk.svg(d, 480, 800), "hochkant ist ein eigenes Bild")

# ---------------------------------------------------------------- Palette
for i in range(60):
    p = tk.palette(d + timedelta(days=i))
    if len(set(p[:4])) != 4 or p[4] != tk.WHITE or not set(p) <= DISPLAY:
        check(False, f"Palette {d + timedelta(days=i)}: {p}")
        break
else:
    check(True, "60 Tage: vier verschiedene Grundfarben + Weiß, alles Displayfarben")
check(len({tuple(tk.palette(d + timedelta(days=i))[:4]) for i in range(60)}) > 5, "die Paletten wechseln wirklich (mehr als 5 verschiedene in 60 Tagen)")

# ---------------------------------------------------------------- Raster
check(tk.grid(800, 480) == (5, 3, 160), "Raster 800×480: 5×3 Felder à 160")
check(tk.grid(480, 800) == (3, 5, 160), "Raster 480×800: 3×5 Felder")
check(tk.grid(1600, 1200)[:2] == (10, 8), "Raster 1600×1200: 10×8 (letzte Zeile angeschnitten)")
check(tk.grid(600, 448) == (4, 3, 150), "Raster 600×448: 4×3 Felder à 150")

# ---------------------------------------------------------------- Farben der Grafik
for w, h in ((800, 480), (480, 800), (1600, 1200), (600, 448)):
    svg = tk.svg(d, w, h)
    farben = {c.upper() for c in re.findall(r'#[0-9A-Fa-f]{6}', svg)}
    check(svg.startswith("<svg") and f'viewBox="0 0 {w} {h}"' in svg, f"{w}×{h}: SVG mit passender viewBox")
    check(farben <= DISPLAY, f"{w}×{h}: nur Displayfarben ({sorted(farben - DISPLAY) or 'ok'})")
    check("gradient" not in svg.lower() and "opacity" not in svg.lower(), f"{w}×{h}: keine Verläufe, keine Transparenz")

# ---------------------------------------------------------------- benachbarte Grundfarben
# Jedes Feld ist eine Gruppe translate(x,y) -> rotate -> <rect> in Grundfarbe. (Das allererste <rect> des Bildes ist nur
# die Rückfläche und zählt nicht.) Wir lesen die Grundfarbe in Reihenfolge der Felder.
for tag in range(30):
    day = d + timedelta(days=tag)
    svg = tk.svg(day, 800, 480)
    grund = re.findall(r'<g transform="translate\([\d.]+,[\d.]+\)"><g transform="rotate[^>]*><rect[^>]*fill="(#[0-9A-Fa-f]{6})"', svg)
    cols, rows, _ = tk.grid(800, 480)
    if len(grund) != cols * rows:
        check(False, f"{day}: weniger Grundflächen als Felder ({len(grund)})")
        break
    g = [[grund[r * cols + c].upper() for c in range(cols)] for r in range(rows)]
    if any(g[r][c] == g[r][c - 1] for r in range(rows) for c in range(1, cols)) or \
       any(g[r][c] == g[r - 1][c] for r in range(1, rows) for c in range(cols)):
        check(False, f"{day}: gleiche Grundfarbe bei Nachbarfeldern")
        break
else:
    check(True, "30 Tage: nie zwei Nachbarfelder mit gleicher Grundfarbe")

# ---------------------------------------------------------------- Seiten im Hilfsbild
tz = ZoneInfo("Europe/Berlin")
now = datetime(2026, 11, 29, 14, 0, tzinfo=tz)
tmp = Path(tempfile.mkdtemp(prefix="ruhig-"))
f = tmp / hilfsbild.STATE_FILE


def schreibe(**kw):
    f.write_text(json.dumps({"v": 1, **kw}))


hilfsbild.reset()
schreibe()
check(hilfsbild.pruefen(str(f), now) == (None, False), "leere Zustandsdatei: normales Bild")
hilfsbild.reset()
schreibe(neu=1, ruhig_bis=now.timestamp() + 100)
check(hilfsbild.pruefen(str(f), now) == ("ruhig", True), "ruhig_bis in der Zukunft: ruhiges Bild, frisch beim neuen Zähler")
check(hilfsbild.pruefen(str(f), now + timedelta(seconds=50)) == ("ruhig", False), "danach weiter ruhig, nicht mehr frisch")
check(hilfsbild.pruefen(str(f), now + timedelta(seconds=200)) == (None, True), "abgelaufen: normales Bild, einmal frisch")
check(hilfsbild.pruefen(str(f), now + timedelta(seconds=260)) == (None, False), "danach wieder aus dem Cache")
hilfsbild.reset()
schreibe(neu=1, ruhig_bis=now.timestamp() + 100, wetter_bis=now.timestamp() + 100)
check(hilfsbild.pruefen(str(f), now)[0] == "wetter", "Wetterseite geht vor dem ruhigen Bild")
hilfsbild.reset()
schreibe(neu=1, ruhig_bis=now.timestamp() + 100, wetter_bis=now.timestamp() + 100, hilfe_bis=now.timestamp() + 100)
check(hilfsbild.pruefen(str(f), now)[0] == "hilfe", "Hilfsbild geht vor allem")
hilfsbild.reset()
schreibe(neu=1, ruhig_bis=now.timestamp() + 100)
check(hilfsbild.pruefen(str(f), now, night=True)[0] is None, "nachts: kein ruhiges Bild")
check(hilfsbild.RUHIG_SEKUNDEN >= 365 * 86400, "RUHIG_SEKUNDEN: praktisch ohne Ende (seit 1.58)")
leiste = (Path(hilfsbild.__file__).parent / "diagnose.py").read_text(encoding="utf-8")
check('("C", "Abfahrt", "5 s: Ruhiges Bild", False)' in leiste, "Wartung nennt Taste C lang „Ruhiges Bild“ (seit 1.64; kurz ist „Abfahrt“)")

print(f"\n{'ALLES OK' if not fails else f'{fails} FEHLER'}")
sys.exit(1 if fails else 0)
