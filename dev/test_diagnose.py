"""Wartung „Systemdiagnose“ und Protokollseite ohne Rendern (tagesdashboard/diagnose.py, logseite.py; seit 1.119).

  python dev/test_diagnose.py

Prüft: Hardware-Balken und ihre Schwellen, Selbsttest (Dienste, Uhr, Netz, Strom, Quellen, Signatur; nie mehr
Zeilen als Platz), Anzeige-Zeiten, letzter Fehler; im Protokoll: Journal lesen (Pegel, Tracebacks, Bytes, Müll),
Filter „Warnungen/Fehler“, Umbruch, Seiten (nichts doppelt, nichts verloren), Blättern, Fehlerfälle, Tastenleisten.
"""
import json
import sys
from collections import namedtuple
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tagesdashboard import diagnose as dg, logseite as lo  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 24, 19, 10, 0, tzinfo=TZ)
Platte = namedtuple("Platte", "total used free")
fails = 0


def check(cond, msg):
    global fails
    print(("ok    " if cond else "FEHLER") + " " + msg)
    fails += not cond


# ------------------------------------------------------------------ Hardware
MEM = "MemTotal: 400000 kB\nMemFree: 1 kB\nMemAvailable: {} kB\n"


def hw(temp=50, last="0.50", mem=200000, frei=5e9):
    dateien = {"/proc/loadavg": f"{last} 0 0 1/2 3", "/proc/meminfo": MEM.format(mem)}
    return {b["name"]: b for b in dg.hardware({"temp": temp}, dateien.get, lambda: Platte(16e9, 0, frei), 4)}


b = hw()
check([b[k]["wert"] for k in ("CPU", "LAST", "RAM", "KARTE")] == ["50 °C", "0,50", "195/391 MB", b["KARTE"]["wert"]]
      and not any(x["bad"] for x in b.values()), "Hardware: Werte, nichts rot")
check(hw(temp=69.4)["CPU"]["bad"] is False and hw(temp=70)["CPU"]["bad"], "CPU ab 70 °C rot")
check(hw(last="8.0")["LAST"]["bad"] is False and hw(last="8.1")["LAST"]["bad"] and hw(last="99")["LAST"]["pct"] == 100, "Last: rot über 2 je Kern, Balken höchstens voll")
check(hw(mem=20000)["RAM"]["bad"] and hw(frei=0.9e9)["KARTE"]["bad"], "RAM fast voll und Karte unter 1 GB rot")
check(dg.hardware({}, lambda p: None, lambda: (_ for _ in ()).throw(OSError()), 4) == [], "nichts lesbar: keine Balken statt erfundener Werte")


# ------------------------------------------------------------------ Selbsttest
def dienst(unit, aktiv="active", load="loaded"):
    return f"Id={unit}\nLoadState={load}\nActiveState={aktiv}\nSubState=x"


ALLE = [u for u, _, _ in dg.DIENSTE]
WLAN = "a\nb\n wlan0: 0000 52. {}. -256 0\n"


def test(quellen=(), dienste=None, ntp="yes\n", dbm=-58, ip="192.0.2.1", volt=None, info=None, zeilen=8):
    text = "\n\n".join(dienste if dienste is not None else [dienst(u) for u in ALLE])
    run = lambda cmd, timeout=3: text if cmd[0] == "systemctl" else ntp  # noqa: E731
    read = lambda p: WLAN.format(dbm) if dbm is not None else "a\nb\n"  # noqa: E731
    return dg.selbsttest(NOW, quellen, info, volt or {"now": False, "since_boot": False}, ip, run, read, zeilen)


def such(tests, name):
    return next(((t["wert"], t["zustand"]) for t in tests if t["name"] == name), None)


t = test()
check(such(t, "inkypi.service") == ("aktiv", "ok") and such(t, "inkypi-ausschaltbild") is None, "Dienste: die zwei wichtigen immer, übrige nur bei Fehlern")
t = test(dienste=[dienst(ALLE[0]), dienst(ALLE[1], "failed"), dienst(ALLE[2], "inactive", "not-found"), dienst(ALLE[3], "inactive")])
check(such(t, "inkypi-tasten") == ("fehlgeschlagen", "fehl") and such(t, "inkypi-ausschaltbild") is None and such(t, "inkypi-update") == ("gestoppt", "fehl"),
      "ausgefallener Dienst rot, nicht installierter fehlt")
check(such(test(ntp="no"), "Zeitserver") == ("nicht abgeglichen", "fehl") and such(test(ntp=None), "Zeitserver") is None, "Uhr: unklare Antwort → keine Zeile")
check(such(test(dbm=-70), "WLAN")[1] == "ok" and such(test(dbm=-71), "WLAN")[1] == "warn", "WLAN schwächer als −70 dBm: Warnung")
check(such(test(dbm=None), "Netzwerk") == ("192.0.2.1", "ok") and such(test(ip=None), "Netzwerk") == ("keine Verbindung", "fehl"), "Kabelnetz zeigt die Adresse, ohne Netz rot")
check(such(test(volt={"now": True, "since_boot": True}), "Stromversorgung")[1] == "fehl"
      and such(test(volt={"now": False, "since_boot": True}), "Stromversorgung")[1] == "warn", "Unterspannung jetzt = Fehler, seit Start = Warnung")
inst = {"eingerichtet": True, "installiert": {"version": "1.119"}, "fremd": False, "plugin": "1.119"}
check(such(test(info=inst), "Signatur") == ("v1.119 gültig", "ok") and such(test(info=dict(inst, fremd=True)), "Signatur")[1] == "warn"
      and such(test(), "Signatur") == ("nicht eingerichtet", "offen"), "Signatur: gültig, fremd, nicht eingerichtet")
namen = ["Wetter", "UV-Index", "Kalender", "Radar", "Pollen", "Nachrichten", "Luftsensoren", "Zug"]
for anzahl in range(len(namen) + 1):
    for weg in range(anzahl + 1):
        q = [(n, NOW - timedelta(hours=1) if i < weg else None) for i, n in enumerate(namen[:anzahl])]
        for zeilen in (8, 12):
            t = test(q, zeilen=zeilen)
            if len(t) > zeilen or (weg and not any(x["zustand"] == "fehl" for x in t)) or t[-1]["name"] != "Signatur":
                check(False, f"Selbsttest mit {anzahl} Quellen, {weg} weg, Platz {zeilen}: {[x['name'] for x in t]}")
check(True, "Selbsttest: in keiner Mischung zu viele Zeilen, Ausfälle nie verschluckt")
check(such(test([("Kalender", NOW.replace(hour=16, minute=58)), ("Wetter", None)]), "Kalender") == ("seit 16:58", "fehl"), "ausgefallene Quelle mit Beginn")

# ------------------------------------------------------------------ Anzeige und letzter Fehler
z = {r["name"]: r["wert"] for r in dg.bild(NOW, {"at": NOW - timedelta(minutes=12), "next": NOW + timedelta(minutes=18), "every": 30}, (NOW.replace(hour=23, minute=0).time(), None),
                                            4 * 86400 + 5 * 3600 + 480, lambda c, timeout=3: "6.12.47+rpt-rpi-v8\n")}
check(z == {"zuletzt": "18:58", "nächstes Bild": "≈ 19:28", "Takt": "30 min", "Nachtbild": "23:00", "Laufzeit": "4 d 05:08", "Kernel": "6.12.47"}, f"Anzeige: {z}")
check(dg.bild(NOW, {}, run=lambda c, timeout=3: None) == [{"name": "zuletzt", "wert": "–", "art": ""}], "Anzeige: nichts bekannt → Strich")
zeile = "2026-11-24T18:28:00+0100 raspi python[812]: 18:28:00 - ERROR - plugins.x.zielort - Zielort: weg\n"
check(dg.letzter_fehler(NOW, lambda c, timeout=3: zeile) == {"wann": "18:28", "text": "Zielort: weg"}, "letzter Fehler ohne Vorspann")
check(dg.letzter_fehler(NOW, lambda c, timeout=3: None if "-g" in c else "x")["wann"] is None, "kein Treffer, Journal lesbar: „Kein Fehler“")
check(dg.letzter_fehler(NOW, lambda c, timeout=3: None) is None, "Journal nicht lesbar: keine Behauptung")
check([t["title"] for t in dg.tasten(True)][1] == "Protokoll" and [t["title"] for t in dg.tasten(False)][1] == "Wetter groß", "Tastenleiste folgt dem Tasten-Dienst")
check([dg.tasten(True, x)[2]["title"] for x in (True, False)] == ["Telemetrie", "Abfahrt"], "C Telemetrie erst ab Tasten-Dienst 1.7")


# ------------------------------------------------------------------ Protokoll: Lesen
def j(sek, msg, wer="python"):
    return json.dumps({"__REALTIME_TIMESTAMP": str(int((NOW.timestamp() + sek) * 1e6)), "SYSLOG_IDENTIFIER": wer, "MESSAGE": msg})


ROH = "\n".join([
    j(0, "19:00:00 - INFO - a.b - Radar: trocken"), "kein json", j(1, None), j(1, "   "), '{"MESSAGE": "ohne Zeit"}',
    j(2, "19:00:02 - WARNING - a - Wetterdienst antwortet nicht"),
    j(3, "19:00:03 - ERROR - a - Zielort: weg"), j(4, "Traceback (most recent call last):"), j(5, '  File "x.py", line 1, in f'),
    j(5, "Taste D: gedrückt", "tasten"), j(6, "requests.exceptions.ReadTimeout: zu langsam"),
    j(7, "19:00:07 - INFO - a - weiter"), j(8, list("Größe – ok".encode())), j(9, "InkyPi nicht erreichbar: OSError: x", "tasten"),
    j(10, "19:00:10 - INFO - a - Error steht hier nur im Text")])
z = lo.lesen(run=lambda c, timeout=3: ROH)
check([x["stufe"] for x in z] == ["INFO", "WARNING", "ERROR", "ERROR", "ERROR", "INFO", "ERROR", "INFO", "INFO", "WARNING", "INFO"],
      f"Pegel, Traceback bis zur nächsten Zeile mit Pegel, Tasten-Dienst dazwischen unberührt ({[x['stufe'] for x in z]})")
check([x["text"] for x in z if x["kern"]] == ["Wetterdienst antwortet nicht", "Zielort: weg", "requests.exceptions.ReadTimeout: zu langsam",
                                              "InkyPi nicht erreichbar: OSError: x"], "Filter: Warnungen, Fehler, vom Traceback nur die Ausnahme")
check(z[8]["text"] == "Größe – ok", "Zeilen als Bytes werden gelesen")
befehle = []
lo.lesen(1234.9, lambda c, timeout=3: befehle.append(c) or ROH)
check("@1234" in befehle[0] and str(lo.MAX_ZEILEN) in befehle[0], "gelesen wird bis zum Öffnen, mit Obergrenze")
check(lo.lesen(run=lambda c, timeout=3: None) is None and lo.lesen(run=lambda c, timeout=3: None if "json" in c else "x") == [], "nicht lesbar ≠ leer")

# ------------------------------------------------------------------ Umbruch, Seiten
check(lo.umbrechen("kurz", 20, 2) == ["kurz"], "Umbruch: kurz bleibt")
u = lo.umbrechen("eins zwei drei vier fuenf sechs sieben acht neun", 20, 2)
check(len(u) == 2 and all(len(x) <= 20 for x in u) and u[1].endswith("…"), f"Umbruch: zwei Zeilen, Rest „…“ ({u})")
check(all(len(x) <= 20 for x in lo.umbrechen("x" * 95, 20, 3)) and lo.umbrechen("a\n   b", 20, 2) == ["a b"], "ein langes Wort wird hart getrennt, Umbrüche werden Leerzeichen")
eintraege = [{"t": NOW.timestamp() - 1000 + i, "stufe": "INFO", "text": f"Nr {i} " + "wort " * (i % 23), "kern": i % 7 == 0} for i in range(400)]
for dims in ((800, 480), (480, 800), (600, 448), (1600, 1200)):
    breite, hoehe = lo.raster(dims)
    alle = lo.seiten(eintraege, breite, hoehe, 3)
    folge = [e["t"] for s in reversed(alle) for e, _ in s]
    check(folge == [e["t"] for e in eintraege] and all(sum(len(x) for _, x in s) <= hoehe for s in alle),
          f"{dims}: {breite} Zeichen × {hoehe} Zeilen, {len(alle)} Seiten – nichts doppelt, verloren oder zu hoch")
js = "\n".join(j(-1000 + i, f"19:00:00 - {'ERROR' if i % 50 == 0 else 'INFO'} - a - Nr {i}") for i in range(300))
bauen = lambda seite, filt="alle", roh=js: lo.build(NOW, {"filter": filt, "seite": seite, "ab": None}, (800, 480), lambda c, timeout=3: roh)  # noqa: E731
eins = bauen(1)
n = eins["seiten"]
check(eins["zeilen"][-1]["teile"] == ["Nr 299"] and bauen(n)["zeilen"][0]["teile"] == ["Nr 0"], "Seite 1 endet mit der neuesten Zeile, die letzte beginnt mit der ältesten")
check(bauen(n + 1)["seite"] == 1 and bauen(n)["tasten"][2]["title"] == "Neueste" and eins["tasten"][2]["title"] == "Ältere", "nach der ältesten Seite wieder von vorn, Taste C sagt es")
f = bauen(1, "warn")
check(len(f["zeilen"]) == 6 and {x["wort"] for x in f["zeilen"]} == {"ERROR"} and f["tasten"][1]["sub"] == "alles zeigen", "Filter: nur Fehler, Taste B zeigt den Rückweg")
check("Keine Warnungen" in bauen(1, "warn", j(0, "19:00:00 - INFO - a - x"))["leer"] and bauen(1, roh=None)["leer"] == "Journal nicht lesbar.", "leer und nicht lesbar stehen als Text da")
check(lo.build(NOW, {}, (800, 480), lambda c, timeout=3: 1 / 0)["leer"] == "Journal nicht lesbar.", "Fehler beim Lesen werfen nie")

print()
print("Alles ok." if not fails else f"{fails} Fehler.")
sys.exit(1 if fails else 0)
