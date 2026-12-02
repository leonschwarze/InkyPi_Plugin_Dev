"""Kartenausschnitt der Seite „Abfahrt“ (seit 1.66): tagesdashboard/kartenausschnitt.py.

  python dev/test_karte.py

Prüft ohne Netz: Web-Mercator, Zoom-Wahl, Umfärbung (mit den Farben des OSM-Standardstils), Beschriftungen ohne
Überlappung, Kachel-Ablage (30 Tage, alte Kopie bei Ausfall, keine Nicht-PNG), build() mit selbstgemalten Kacheln und der
Rückfall ohne Karte. Echte Kacheln prüft das nicht – dafür `python tagesdashboard/kartenausschnitt.py <lat lon …>`.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tagesdashboard"))
sys.path.insert(0, str(ROOT / "dev"))

import kartenausschnitt as ka  # noqa: E402
import mock_osm  # noqa: E402

FAILED = []


def check(condition, name):
    print(("OK     " if condition else "FEHLER ") + name)
    if not condition:
        FAILED.append(name)


# ---- Mercator --------------------------------------------------------------------------------------------------------
check(ka.world_px(0, 0, 0) == (128.0, 128.0), "Weltmitte liegt bei 128/128 (Zoom 0)")
check(abs(ka.metres_per_px(50.73, 16) - 1.51) < 0.03, "Bonn, Zoom 16: etwa 1,5 m je Bildpunkt")
x1, y1 = ka.world_px(50.7374, 7.0982, 16)
x2, y2 = ka.world_px(50.7374, 7.1042, 16)
check(abs((x2 - x1) * ka.metres_per_px(50.7374, 16) - 6e-3 * 111320 * np.cos(np.radians(50.7374))) < 5, "Längengrad → Bildpunkte → Meter stimmt")

# ---- Ausschnitt ------------------------------------------------------------------------------------------------------
home, hbf, ros = (50.7374, 7.0982), (50.7328, 7.0955), (50.7344, 7.1022)
z, x0, y0 = ka.plan([home, hbf, ros], 300, 300)
inside = all(ka.MARGIN - 1 <= ka.world_px(*p, z)[0] - x0 <= 300 - ka.MARGIN + 1 and ka.MARGIN - 1 <= ka.world_px(*p, z)[1] - y0 <= 300 - ka.MARGIN + 1 for p in (home, hbf, ros))
check(z == 15 and inside, "Haltestellen etwa 500 m entfernt: Zoom 15, alle Punkte mit Rand im Ausschnitt")
check(ka.plan([home, (50.7360, 7.0990), (50.7365, 7.1010)], 300, 300)[0] == 16, "Haltestellen unter 300 m entfernt: Zoom 16")
z2, _, _ = ka.plan([home, (50.80, 7.20)], 300, 300)
check(ka.Z_MIN <= z2 < 16, "weit entfernte Haltestelle: es wird hinausgezoomt")
check(ka.plan([home, (51.5, 9.0)], 300, 300)[0] == ka.Z_MIN, "sehr weit: nie unter Z_MIN")
check(ka.plan([home], 300, 300)[0] == ka.Z_MAX, "ein einziger Punkt: höchster Zoom")

# ---- Umfärbung (Farben des OSM-Standardstils) -----------------------------------------------------------------------
def px(*rgb, n=6):
    return np.tile(np.array(rgb, np.uint8), (n, n, 1))

def only(rgb_arr):
    out = ka.recolor(rgb_arr)
    return {tuple(int(v) for v in c) for c in out.reshape(-1, 3)}

check(only(px(170, 211, 223)) == {ka.BLUE}, "Wasser #aad3df → Blau")
check(only(px(200, 250, 204)) == {ka.GREEN} and only(px(173, 209, 158)) == {ka.GREEN}, "Park und Wald → Grün")
check(only(px(242, 239, 233)) == {ka.WHITE} and only(px(217, 208, 201)) == {ka.WHITE}, "Grund und Gebäude → Weiß")
line = np.full((9, 9, 3), 242, np.uint8)
line[:, 4] = (187, 187, 187)   # grauer Straßenumriss, senkrecht
check(tuple(ka.recolor(line)[4, 4]) == ka.BLACK and tuple(ka.recolor(line)[4, 0]) == ka.WHITE, "grauer Straßenumriss → Schwarz")
check(only(px(252, 214, 164)) == {ka.BLACK} and only(px(247, 250, 191)) == {ka.BLACK}, "orange/gelbe Straße → Schwarz")
check(only(px(60, 60, 60)) == {ka.WHITE}, "dunkle Kachelschrift fällt weg")
dot = np.full((9, 9, 3), 242, np.uint8)
dot[4, 4] = (187, 187, 187)
check(set(map(tuple, ka.recolor(dot).reshape(-1, 3))) == {ka.WHITE}, "einzelne graue Punkte (Schriftkrümel) fallen weg")
check(all(c in {ka.WHITE, ka.BLACK, ka.BLUE, ka.GREEN} for c in only(np.random.default_rng(1).integers(0, 256, (40, 40, 3)).astype(np.uint8))), "Ergebnis nur aus Weiß, Schwarz, Blau, Grün")

# ---- Stile (seit 1.67) -----------------------------------------------------------------------------------------------
check(ka.STIL == "plan" and set(ka.STILE) == {"detail", "haupt", "ruhig", "grob", "plan"}, "Standardstil ist „plan“ (Umkreis-Plan, seit 1.69)")
mix = np.full((40, 40, 3), 242, np.uint8)
mix[:, 10] = (187, 187, 187)          # Wohnstraße (grauer Umriss)
mix[:, 25:28] = (252, 214, 164)       # größere Straße (orange)
mix[32:35, 3:6] = (170, 211, 223)      # kleiner Wasserfleck (3×3)
for st, strasse_dick in (("detail", 3), ("haupt", 5), ("ruhig", 7), ("grob", 5)):
    o = ka.recolor(mix, st)
    blk = int((o[20] == ka.BLACK).all(axis=1).sum())
    check(blk >= strasse_dick - 1 and tuple(o[20, 26]) == ka.BLACK, f"Stil {st}: größere Straße bleibt, dicker als im Original ({blk} Punkte)" if st != "detail" else "Stil detail: größere Straße bleibt")
# Stil grob: Park mit Baum-Rastermuster und Schriftkrümel -> eine ruhige Fläche bzw. nichts
park = np.full((48, 48, 3), 242, np.uint8)
park[8:40, 8:40] = (200, 250, 204)
park[10:40:5, 10:40:5] = (173, 209, 158)      # „Bäume“
park[2, 2:6] = (170, 211, 223)                # Wasserkrümel am Rand
o = ka.recolor(park, "grob")
check(tuple(o[24, 24]) == ka.GREEN and tuple(o[2, 3]) == ka.WHITE, "grob: Park bleibt Fläche, Krümel verschwinden")
spk = np.full((48, 48, 3), 242, np.uint8)
spk[::7, ::7] = (252, 214, 164)
check(not (ka.recolor(spk, "grob") == ka.BLACK).all(axis=2).any(), "grob: verstreute Straßenpunkte verschwinden")
check(tuple(ka.recolor(mix, "haupt")[20, 10]) == ka.WHITE and tuple(ka.recolor(mix, "ruhig")[20, 10]) == ka.WHITE and tuple(ka.recolor(mix, "detail")[20, 10]) == ka.BLACK, "Wohnstraße: nur im Stil detail sichtbar")
check(tuple(ka.recolor(mix, "haupt")[33, 4]) == ka.WHITE, "kleiner Wasserfleck verschwindet im schematischen Stil")
rnd = np.random.default_rng(2).integers(0, 256, (40, 40, 3)).astype(np.uint8)
check(all({tuple(int(v) for v in c) for c in ka.recolor(rnd, st).reshape(-1, 3)} <= {ka.WHITE, ka.BLACK, ka.BLUE, ka.GREEN} for st in ka.STILE), "alle Stile: nur Weiß, Schwarz, Blau, Grün")

# Stil plan (seit 1.69): nur Wasser und Park, keine Straßen, weiche Ränder
big = np.full((60, 60, 3), 242, np.uint8)
big[:, 40:] = (170, 211, 223)                 # Fluss rechts
big[10:34, 6:30] = (200, 250, 204)            # Park
big[:, 36] = (252, 214, 164)                  # größere Straße am Ufer
big[50, 4:20] = (252, 214, 164)               # weitere Straße
big[52:55, 3:6] = (170, 211, 223)             # kleiner Wasserfleck
big[40:43, 30:33] = (200, 250, 204)           # kleiner Grünfleck
o = ka.recolor(big, "plan")
check(not (o == ka.BLACK).all(axis=2).any(), "plan: keine schwarzen Punkte (keine Straßen)")
check(tuple(o[30, 52]) == ka.BLUE and tuple(o[20, 18]) == ka.GREEN, "plan: Fluss blau, Park grün")
check(tuple(o[53, 4]) == ka.WHITE and tuple(o[41, 31]) == ka.WHITE, "plan: kleine Flecken verschwinden")
# Rundung: an den Ecken des Parks fehlt etwas (Median), die Mitte der Kanten bleibt
check(tuple(o[10, 6]) == ka.WHITE and tuple(o[22, 6]) == ka.GREEN, "plan: Park-Ecken abgerundet, Kanten bleiben")

# ---- Ringe -----------------------------------------------------------------------------------------------------------
mpp = ka.metres_per_px(50.7374, 15)
rg = ka.rings((150, 150), mpp, 300, 300, [])
check([r["label"] for r in rg] == ["250 m", "500 m"], f"Ringe 250 m und 500 m bei Zoom 15 ({[r['label'] for r in rg]})")
check(all(r["x"] is not None and 2 <= r["x"] <= 298 and 2 <= r["y"] <= 298 for r in rg), "Ringbeschriftungen liegen im Bild")
# belegt der Platz oben rechts, weicht die Beschriftung aus
r0 = ka.rings((150, 150), mpp, 300, 300, [(150 + 40, 150 - 90, 150 + 110, 150 - 30)])
check(r0[0]["x"] != rg[0]["x"] or r0[0]["y"] != rg[0]["y"], "Ringbeschriftung weicht Schildern und Namen aus")
fl = ka.rings((150, 75), ka.metres_per_px(50.7, 15), 446, 149, [])
check([r["label"] for r in fl] == ["100 m", "250 m"], f"flache Karte (hochkant): kleinere Ringe, 500 m passt nicht ({[r['label'] for r in fl]})")
check(ka.rings((150, 150), ka.metres_per_px(50.7, 11), 300, 300, []) == [], "sehr kleiner Maßstab: keine Ringe")

# ---- Beschriftungen --------------------------------------------------------------------------------------------------
pts = [{"x": 100, "y": 100, "name": "Hbf", "walk_min": 5}, {"x": 120, "y": 110, "name": "Rosental", "walk_min": 5},
       {"x": 285, "y": 200, "name": "Poppelsdorfer Platz", "walk_min": 6}]
lay = ka.layout((150, 150), pts, 300, 300)
check(lay[2]["anchor"] == "end", "Haltestelle am rechten Rand: Text links vom Schild")
check(lay[0]["anchor"] == "start" and lay[0]["tx"] > pts[0]["x"], "sonst rechts vom Schild")
def box(s):
    tw = max(ka._text_w(s["name"], 17), 40)
    x1 = s["tx"] - tw if s["anchor"] == "end" else s["tx"]
    return (x1, s["ty"] - 15, x1 + tw, s["ty"] + 9)
b = [box(s) for s in lay]
check(not any(b[i][0] < b[j][2] and b[j][0] < b[i][2] and b[i][1] < b[j][3] and b[j][1] < b[i][3] for i in range(3) for j in range(i + 1, 3)), "eng stehende Haltestellen: Beschriftungen überlappen nicht")
check(all(2 <= s["ty"] and s["ty"] + 26 <= 300 for s in lay), "Beschriftungen bleiben im Bild")

# ---- Kachel-Ablage ---------------------------------------------------------------------------------------------------
PNG = mock_osm.tile_png(16, 1, 1)
class Resp:
    def __init__(self, content, status=200):
        self.content, self.status = content, status
    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))
class Sess:
    def __init__(self, *answers):
        self.answers, self.calls, self.headers = list(answers), 0, {}
    def get(self, url, timeout=None):
        self.calls += 1
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
d = tempfile.mkdtemp()
s = Sess(Resp(PNG))
check(ka.get_tile(s, d, 16, 1, 1) == PNG and s.calls == 1, "erster Abruf lädt die Kachel")
check(ka.get_tile(s, d, 16, 1, 1) == PNG and s.calls == 1, "zweiter Abruf: aus der Ablage, kein Netz")
later = time.time() + 31 * 86400
s = Sess(Resp(PNG))
check(ka.get_tile(s, d, 16, 1, 1, now=later) == PNG and s.calls == 1, "nach 30 Tagen wird neu geladen")
s = Sess(requests.ConnectionError("aus"))
check(ka.get_tile(s, d, 16, 1, 1, now=later + 40 * 86400) == PNG, "Netz fällt aus: alte Kopie gilt")
check(ka.get_tile(Sess(requests.ConnectionError("aus")), d, 16, 9, 9) is None, "Netz fällt aus und keine Kopie: None")
check(ka.get_tile(Sess(Resp(b"<html>")), d, 16, 8, 8) is None and not os.path.exists(os.path.join(d, "16_8_8.png")), "Antwort ohne PNG wird weder benutzt noch abgelegt")
check(ka.get_tile(Sess(Resp(b"", 429)), d, 16, 7, 7) is None, "HTTP 429/Fehler: None")
check(ka.USER_AGENT.startswith("InkyPi") and "python-requests" not in ka.USER_AGENT.lower(), "eigener User-Agent (Pflicht der OSM-Kachelregeln)")

# ---- build() mit selbstgemalten Kacheln ------------------------------------------------------------------------------
orig = ka.get_tile
mock_osm.install(ka)
stops = [{"name": "Hbf", "lat": hbf[0], "lon": hbf[1], "walk_min": 5}, {"name": "Rosental", "lat": ros[0], "lon": ros[1], "walk_min": 5}]
m = ka.build(home, stops, (300, 300), tempfile.mkdtemp())
check(m and m["svg"].startswith("<svg") and "data:image/png;base64," in m["svg"], "build: SVG mit Kartenbild")
check(m["attr"] == "© OpenStreetMap-Mitwirkende" and m["scale_m"] in (100, 500), "Quellenangabe wird mitgegeben")
check(m["svg"].count("stroke-dasharray=\"9 7\"") >= 1 and ">250 m<" in m["svg"] and m["scale_px"] is None, "plan: Entfernungsring mit Beschriftung, kein zusätzlicher Maßstab")
mg = ka.build(home, stops, (300, 300), tempfile.mkdtemp(), stil="grob")
check("stroke-dasharray=\"9 7\"" not in mg["svg"] and 5 < mg["scale_px"] < 300, "andere Stile: keine Ringe, Maßstab wie bisher")
check(m["svg"].count("Hbf") == 1 and m["svg"].count("Rosental") == 1 and "min<" not in m["svg"], "Haltestellen mit Namen im SVG (Fußweg steht auf der Verbindungskarte)")
stops_l = [{**st, "letter": L} for st, L in zip(stops, "AB")]
ml = ka.build(home, stops_l, (300, 300), tempfile.mkdtemp())
check(ml["svg"].count('class="wr-bl"') == 2 and ">A<" in ml["svg"] and ">B<" in ml["svg"], "Buchstaben A und B am Haltestellenschild")
check(len(mock_osm.CALLS) <= ka.MAX_TILES, f"nur wenige Kacheln ({len(mock_osm.CALLS)})")
check(ka.build(home, [], (300, 300), tempfile.mkdtemp()) is None, "ohne Haltestellen: keine Karte")
check(ka.build(home, [{"name": "X", "lat": None, "lon": None}], (300, 300), tempfile.mkdtemp()) is None, "Haltestelle ohne Koordinaten: keine Karte")
check(ka.build((None, None), stops, (300, 300), tempfile.mkdtemp()) is None, "ohne Zuhause: keine Karte")
ka.get_tile = lambda *a, **k: None
check(ka.build(home, stops, (300, 300), tempfile.mkdtemp()) is None, "fehlt eine Kachel: keine Karte, kein Absturz")
ka.get_tile = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("kaputt"))
check(ka.build(home, stops, (300, 300), tempfile.mkdtemp()) is None, "unerwarteter Fehler: keine Karte, kein Absturz")
check(ka.build(home, stops * 3 + [{"name": "Ferne", "lat": 51.5, "lon": 9.0, "walk_min": 99}], (300, 300), tempfile.mkdtemp()) is None, "zu viele Kacheln (Z_MIN, große Entfernung): keine Karte")
ka.get_tile = orig

# ---- Symbole ---------------------------------------------------------------------------------------------------------
check(all(ka.icon(k).startswith("<svg") for k in ("bus", "tram", "zug", "walk", "rad", "house")) and ka.icon("gibtsnicht") == "", "Symbole: bekannte da, unbekanntes leer")

print()
print("ALLES OK" if not FAILED else f"{len(FAILED)} Fehler")
sys.exit(1 if FAILED else 0)
