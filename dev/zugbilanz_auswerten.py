"""Auswertung der Zugbilanz-Dateien (seit 1.120), am Mac oder in der Cloud, nicht auf dem Pi.

    python dev/zugbilanz_auswerten.py ORDNER            # ORDNER enthält tagesdashboard_zugbilanz*.json
    python dev/zugbilanz_auswerten.py --beispiel        # erfundene Daten, zum Ausprobieren (Beispiel, keine echten Züge)

Drei Stufen:
  1. Überblick: Verteilung der Verspätungen je Linie, Wochentag und Tageszeit, Ausfälle.
  2. Ursachen: Wie wuchs die Verspätung, nachdem eine Ursache oder Meldung zum ersten Mal zu sehen war?
     (Zuwachs = späterer Höchstwert minus Verspätung bei der ersten Sicht; ab MIN_URSACHE Fällen belastbar.)
  3. Prognose: Wie gut sagt die Verspätung der Züge in den 60 Minuten davor die des nächsten Zuges voraus?
     (Einfache lineare Regression gegen „immer der Mittelwert“; ab MIN_PROGNOSE Zügen.)
Nur Standardbibliothek.
"""
import argparse
import json
import math
import os
import random
import statistics as st
import sys
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta

LATE = 5                # ab so vielen Minuten „zu spät“
MIN_URSACHE = 10        # so viele Fälle braucht eine Ursache für eine Aussage
MIN_PROGNOSE = 40       # so viele Züge braucht die Prognose
WD = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def lesen(ordner):
    def laden(name):
        p = os.path.join(ordner, name)
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}
    return laden("tagesdashboard_zugbilanz.json"), laden("tagesdashboard_zugbilanz_linie.json")


def zug(key, e):
    """Linien-Eintrag -> (Zeitpunkt, Linie, Eintrag); Schlüssel „2026-12-29 07:40 RE5“."""
    d, hm, line = key.split(" ", 2)
    return datetime.fromisoformat(f"{d} {hm}"), line, e


def med(werte):
    return st.median(werte) if werte else 0


def prozent(a, b):
    return f"{100 * a / b:.0f} %" if b else "–"


def ueberblick(linie, eigen, aus):
    zuege = [zug(k, e) for k, e in linie.items()]
    aus.append(f"## 1. Überblick\n\n{len(zuege)} Züge Richtung Ausstieg an {len({z[0].date() for z in zuege})} Tagen, "
               f"{len(eigen)} Fahrten Deines Pendelzuges.\n")
    if not zuege:
        return
    je = defaultdict(list)
    for t, line, e in zuege:
        je[line].append(e)
    aus.append("Je Linie (Verspätung = letzter Stand `d`):\n")
    aus.append("| Linie | Züge | ≥ 5 min | Ausfall | Median | Höchstwert |\n|---|---|---|---|---|---|")
    for line, es in sorted(je.items(), key=lambda x: -len(x[1])):
        ds = [e["d"] for e in es if not e["c"]]
        aus.append(f"| {line} | {len(es)} | {prozent(sum(1 for d in ds if d >= LATE), len(es))} | "
                   f"{prozent(sum(1 for e in es if e['c']), len(es))} | {med(ds):.0f} | {max([e['dmax'] for e in es] or [0])} |")
    aus.append("\nJe Wochentag und Tageszeit (Anteil Züge ≥ 5 min oder ausgefallen):\n")
    zeitraum = {"vor 6": (0, 6), "6–9": (6, 9), "9–15": (9, 15), "15–19": (15, 19), "ab 19": (19, 24)}
    aus.append("| | " + " | ".join(zeitraum) + " |\n|---|" + "---|" * len(zeitraum))
    for w in range(7):
        zellen = []
        for lo, hi in zeitraum.values():
            es = [e for t, _, e in zuege if t.weekday() == w and lo <= t.hour < hi]
            zellen.append(f"{prozent(sum(1 for e in es if e['c'] or e['d'] >= LATE), len(es))} (n={len(es)})" if es else "–")
        aus.append(f"| {WD[w]} | " + " | ".join(zellen) + " |")
    aus.append("")


def ursachen(linie, eigen, aus):
    aus.append("## 2. Ursachen und ihre Wirkung\n")
    faelle = defaultdict(list)   # (Art, Text) -> [(Verspätung bei Sicht, Höchstwert, ausgefallen)]
    for key, e in linie.items():
        for w in e.get("why", []):
            faelle[(w["k"], w["text"])].append((w["d"], e["dmax"], e["c"]))
    for key, e in eigen.items():
        for w in e.get("why_log", []):
            faelle[(w["kind"] or "?", w["text"])].append((max(w["dep"], w["arr"]), max(e["dep_max"], e["arr_max"]), e["cancelled"]))
    if not faelle:
        aus.append("Noch keine Ursachen aufgezeichnet.\n")
        return
    aus.append("Zuwachs = Höchstwert minus Verspätung bei der ersten Sicht der Ursache (nie unter 0). "
               "Fälle unter %d sind nur als Hinweis zu lesen.\n" % MIN_URSACHE)
    aus.append("| Ursache | Fälle | bei Sicht (Median) | Zuwachs (Median) | Zuwachs (Mittel) | Ausfall | Belastbar |\n|---|---|---|---|---|---|---|")
    for (art, text), fs in sorted(faelle.items(), key=lambda x: -len(x[1])):
        zu = [max(0, h - d) for d, h, c in fs]
        aus.append(f"| {text} ({art}) | {len(fs)} | {med([d for d, _, _ in fs]):.0f} | {med(zu):.0f} | {st.mean(zu):.1f} | "
                   f"{prozent(sum(1 for _, _, c in fs if c), len(fs))} | {'ja' if len(fs) >= MIN_URSACHE else 'nein'} |")
    ohne = [e for e in linie.values() if not e.get("why")]
    mit = [e for e in linie.values() if e.get("why")]
    if ohne and mit:
        aus.append(f"\nZum Vergleich: Züge mit Ursache im Mittel {st.mean(e['dmax'] for e in mit):.1f} min Höchstverspätung "
                   f"(n={len(mit)}), ohne Ursache {st.mean(e['dmax'] for e in ohne):.1f} min (n={len(ohne)}).")
    aus.append("")


def prognose(linie, aus):
    aus.append("## 3. Prognose aus den Zügen davor\n")
    zuege = sorted((zug(k, e) for k, e in linie.items() if not e["c"]), key=lambda z: z[0])
    xs, ys = [], []
    for i, (t, line, e) in enumerate(zuege):
        davor = [x[2]["d"] for x in zuege[:i] if timedelta(0) < t - x[0] <= timedelta(minutes=60)]
        if len(davor) >= 2:
            xs.append(st.mean(davor))
            ys.append(e["d"])
    if len(xs) < MIN_PROGNOSE:
        aus.append(f"Zu wenig Daten ({len(xs)} Züge mit mindestens zwei Vorgängern, nötig {MIN_PROGNOSE}).\n")
        return
    mx, my = st.mean(xs), st.mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    a = my - b * mx
    mae_reg = st.mean(abs(y - (a + b * x)) for x, y in zip(xs, ys))
    mae_med = st.mean(abs(y - med(ys)) for y in ys)
    syy = sum((y - my) ** 2 for y in ys)
    r = (sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)) if sxx and syy else 0.0
    aus.append(f"{len(xs)} Züge. Modell: Verspätung ≈ {a:.1f} + {b:.2f} × (Mittel der Vorgänger der letzten 60 min), Korrelation r = {r:.2f}.\n"
               f"Mittlerer Fehler: Modell {mae_reg:.1f} min, einfach „immer der Median“ {mae_med:.1f} min. "
               f"{'Das Modell hilft.' if mae_reg < 0.9 * mae_med else 'Das Modell hilft kaum.'}\n")


def beispiel(ordner, tage=40, seed=7):
    """Erfundene, aber in sich stimmige Daten (Ursache „Defekt an einem Signal“ lässt die Verspätung um ~10 min wachsen)."""
    rnd = random.Random(seed)
    linie, eigen = {}, {}
    start = datetime(2026, 11, 1)
    for tag in range(tage):
        day = start + timedelta(days=tag)
        stoerung = rnd.random() < 0.25
        for hour in range(5, 23):
            for minute, line in ((4, "RE5"), (34, "RB48")):
                t = day.replace(hour=hour, minute=minute)
                base = rnd.choice([0, 0, 0, 1, 2, 3]) + (rnd.randint(6, 16) if stoerung and 7 <= hour <= 10 else 0)
                why = []
                if stoerung and 7 <= hour <= 10 and rnd.random() < 0.6:
                    base += 10
                    why = [{"t": f"{hour:02d}:00", "k": "d", "c": "34", "text": "Defekt an einem Signal", "d": max(0, base - 10)}]
                cancelled = rnd.random() < 0.01
                e = {"d": base, "dmax": base + rnd.randint(0, 3), "c": cancelled, "fern": False, "wd": t.weekday()}
                if why:
                    e["why"] = why
                linie[f"{t:%Y-%m-%d %H:%M} {line}"] = e
        if day.weekday() == 1:
            plan = day.replace(hour=8, minute=4)
            eigen[f"{plan:%Y-%m-%d} RE5 08:04"] = {"wd": 1, "dep": 3, "arr": 5, "dep_max": 4, "arr_max": 6, "cancelled": False,
                                                    "why_log": []}
    os.makedirs(ordner, exist_ok=True)
    json.dump(eigen, open(os.path.join(ordner, "tagesdashboard_zugbilanz.json"), "w"), ensure_ascii=False)
    json.dump(linie, open(os.path.join(ordner, "tagesdashboard_zugbilanz_linie.json"), "w"), ensure_ascii=False)


def auswerten(ordner):
    eigen, linie = lesen(ordner)
    aus = ["# Zugbilanz-Auswertung\n"]
    if not eigen and not linie:
        return "Keine Dateien gefunden (tagesdashboard_zugbilanz.json / …_linie.json) in " + ordner
    ueberblick(linie, eigen, aus)
    ursachen(linie, eigen, aus)
    prognose(linie, aus)
    return "\n".join(aus)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ordner", nargs="?", default=".")
    ap.add_argument("--beispiel", action="store_true", help="mit erfundenen Daten ausprobieren")
    a = ap.parse_args()
    ordner = a.ordner
    if a.beispiel:
        ordner = tempfile.mkdtemp()
        beispiel(ordner)
        print("(Beispieldaten, erfunden – keine echten Züge)\n")
    print(auswerten(ordner))
