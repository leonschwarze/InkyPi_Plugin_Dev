#!/usr/bin/env python3
"""IRIS-Tafel für Plan B am Mac prüfen (nur Standardbibliothek, kein Schlüssel nötig).

  python3 iris_pruefen.py                 # Bonn Hbf, Richtung Düsseldorf Hbf, jetzt
  python3 iris_pruefen.py "Köln Hbf" "Düsseldorf Hbf"

Zeigt die Züge der letzten 75 Minuten und der nächsten 2 Stunden ab dem Startbahnhof in Richtung Ziel mit
Soll, Ist und Verspätung – genau das, was planb.preceding_from_iris auswertet. Zeigt der Lauf keine Züge oder nie
eine Ist-Zeit (ct), taugt IRIS als Quelle für den Vorgänger-Auslöser nicht.
"""
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

BASE = "https://iris.noncd.db.de/iris-tts/timetable"
start = sys.argv[1] if len(sys.argv) > 1 else "Bonn Hbf"
ziel = sys.argv[2] if len(sys.argv) > 2 else "Düsseldorf Hbf"


def get(path):
    req = urllib.request.Request(f"{BASE}/{path}", headers={"Accept": "application/xml"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()


def short(n):
    return n.replace(" Hbf", "").strip().lower()


eva = ET.fromstring(get("station/" + urllib.parse.quote(start))).find("station").get("eva")
now = datetime.now()
changes = {s.get("id"): s.find("dp").get("ct") for s in ET.fromstring(get("fchg/" + eva)).iter("s")
           if s.find("dp") is not None and s.find("dp").get("ct")}
print(f"{start} (EVA {eva}), Richtung {ziel}, {len(changes)} Änderungen in fchg\n")
rows = {}
for h in (-2, -1, 0, 1, 2):
    slot = (now + timedelta(hours=h)).strftime("%y%m%d%H")
    try:
        root = ET.fromstring(get(f"plan/{eva}/{slot[:6]}/{slot[6:]}"))
    except Exception as exc:
        print("Stunde", slot, "nicht lesbar:", exc)
        continue
    for s in root.iter("s"):
        dp, tl = s.find("dp"), s.find("tl")
        if dp is None or not dp.get("pt"):
            continue
        if short(ziel) not in [short(p) for p in (dp.get("ppth") or "").split("|")]:
            continue
        pt = datetime.strptime(dp.get("pt"), "%y%m%d%H%M")
        ct = changes.get(s.get("id"))
        late = round((datetime.strptime(ct, "%y%m%d%H%M") - pt).total_seconds() / 60) if ct else None
        rows[s.get("id")] = (pt, f"{tl.get('c', '')}{dp.get('l') or tl.get('n', '')}", ct and ct[-4:], late)
for pt, line, ct, late in sorted(rows.values()):
    mark = "" if late is None else (f"  +{late}" + ("   <-- Auslöser (>= 15)" if late >= 15 else ""))
    print(f"{pt:%H:%M}  {line:<8} Ist {ct[:2] + ':' + ct[2:] if ct else '—':<6}{mark}")
if not rows:
    print("Keine Züge in Richtung Ziel gefunden – Name des Zielbahnhofs prüfen.")
