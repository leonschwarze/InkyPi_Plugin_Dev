#!/usr/bin/env python3
"""Wertet das Kalibrierlog der Streckenlage aus (seit 1.88).

Aufruf:  python dev/streckenlage_auswerten.py [pfad/zu/tagesdashboard_streckenlage.json]

Vergleicht je Zug die Prognose des Modells (`pred`, Minuten) mit der zuletzt gemeldeten Ankunftsverspätung (`arr`)
und gibt Tabelle, mittleren Fehler (Bias), mittleren Betrag (MAE) und einen Vorschlag für CARRY_STRECKE aus.
Nur Läufe, bei denen der Zug schon Verspätung hatte, sind aussagekräftig; ohne Datenlage steht „zu wenig Daten“.
"""
import json
import statistics
import sys

MIN_N = 8


def lesen(pfad):
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def auswerten(daten, carry=0.8):
    """Gibt (zeilen, kennzahlen) zurück; Ausfälle zählen nicht in die Fehlerstatistik."""
    zeilen = []
    for key in sorted(daten):
        e = daten[key]
        fehler = None if e.get("cancelled") else e.get("pred", 0) - e.get("arr", 0)
        zeilen.append((key, e.get("verdict", ""), e.get("pred", 0), e.get("arr", 0), fehler, e.get("n", 0)))
    fehler = [z[4] for z in zeilen if z[4] is not None]
    k = {"n": len(fehler)}
    if fehler:
        k["bias"] = statistics.mean(fehler)
        k["mae"] = statistics.mean(abs(f) for f in fehler)
        # Vorschlag: Prognose skaliert mit dem Verhältnis tatsächlich/erwartet über die Läufe mit Prognose > 0
        paare = [(z[2], z[3]) for z in zeilen if z[4] is not None and z[2] > 0]
        if len(paare) >= MIN_N and sum(p for p, _ in paare):
            k["carry_vorschlag"] = round(carry * sum(a for _, a in paare) / sum(p for p, _ in paare), 2)
    return zeilen, k


def main(argv):
    pfad = argv[1] if len(argv) > 1 else "tagesdashboard_streckenlage.json"
    zeilen, k = auswerten(lesen(pfad))
    print(f"{'Zug':36} {'Lage':12} {'Prognose':>8} {'Echt':>5} {'Fehler':>7} {'Züge':>5}")
    for key, v, p, a, f, n in zeilen:
        print(f"{key:36} {v:12} {p:>8} {a:>5} {'' if f is None else f'{f:+d}':>7} {n:>5}")
    if not k["n"]:
        print("\nNoch keine auswertbaren Einträge.")
        return
    print(f"\nEinträge: {k['n']}  ·  Bias (Prognose − Echt): {k['bias']:+.1f} min  ·  MAE: {k['mae']:.1f} min")
    if "carry_vorschlag" in k:
        print(f"Vorschlag CARRY_STRECKE: {k['carry_vorschlag']} (aktuell 0.8)")
    else:
        print(f"Zu wenig Daten für einen Vorschlag (ab {MIN_N} Zügen mit Prognose > 0).")


if __name__ == "__main__":
    main(sys.argv)
