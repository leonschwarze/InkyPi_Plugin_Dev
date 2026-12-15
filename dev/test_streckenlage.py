"""Streckenlage-Modell (seit 1.84) ohne Rendern.

  python dev/test_streckenlage.py

Prüft: Urteile (ruhig, unklar, einzelzug, linie, streckenweit) mit Gegenproben an den Schwellen, die Prognose
(Streckenverspätung, Mitschleppen in der Linie, Blockade), die Gewichtung nach Nähe, die Leseregeln für
OpenBoards (Richtung über Via-Halte, journeyId, Echtzeit) und IRIS (Richtung über den Laufweg, fchg), das
Ausweichen auf IRIS, wenn OpenBoards zu wenig liefert, den Auslöser in Plan B und: kein Netzfehler bis ins Bild.
Der Abend vom 10.12.2026 (echte IRIS-Daten: RE 5 +37/+38, IC +76) ist als Fall nachgebaut.
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parent.parent
DEV = REPO / "dev"
inkypi_src = Path(os.environ.get("INKYPI_DIR", REPO.parent / "InkyPi")).resolve() / "src"
sys.path.insert(0, str(DEV))
from render import link_plugins  # noqa: E402

link_plugins(inkypi_src)
sys.path.insert(0, str(inkypi_src))
sys.path.insert(0, str(REPO / "tagesdashboard"))

import mock_openboards  # noqa: E402
import planb  # noqa: E402
import status  # noqa: E402
import streckenlage as sl  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
PT = datetime(2026, 11, 10, 8, 4, tzinfo=TZ)   # Pendelzug RE 5
NOW = datetime(2026, 11, 10, 7, 42, tzinfo=TZ)
fails = 0


def check(name, got, want):
    global fails
    if got != want:
        fails += 1
        print(f"FEHLER {name}: {got!r} != {want!r}")
    else:
        print(f"ok     {name}")


def ob(minute, delay=0, line="RE5", long=False, cancelled=False, known=True, hour=7):
    """Beobachtung eines anderen Zuges um hour:minute."""
    ids = {sl._norm(line), "NX" + sl._norm(line)}
    return {"planned": datetime(2026, 11, 10, hour, minute, tzinfo=TZ), "delay": delay, "cancelled": cancelled,
            "line": line, "ids": ids, "long": long, "known": known, "source": "test"}


def verdict(obs, own=None):
    return sl.assess(obs, "RE5", PT, own)


# ---- unklar / ruhig ----------------------------------------------------------------
r = verdict([ob(34, 40)])
check("unklar: nur ein Zug mit Ist-Zeit", (r["verdict"], r["trigger"]), ("unklar", False))
r = verdict([ob(34, 40), ob(50, 0, "RE1", known=False)])
check("unklar: unbekannte Ist-Zeit zählt nicht", r["verdict"], "unklar")
r = verdict([ob(4), ob(19, 0, "ICE523", long=True), ob(34)])
check("ruhig: alle pünktlich", (r["verdict"], r["expected"], r["trigger"]), ("ruhig", 0, False))
r = verdict([ob(4, 9), ob(19, 6, "RE1"), ob(34)])
check("Gegenprobe: +9 liegt unter der Betroffenheitsschwelle (10)", r["verdict"], "ruhig")
r = verdict([ob(4, 10), ob(19, 0, "RE1"), ob(34)])
check("+10 ist betroffen (ein Zug: Linie)", r["verdict"], "linie")

# ---- einzelzug ---------------------------------------------------------------------
r = verdict([ob(4), ob(19, 45, "ICE523", long=True), ob(34, 0), ob(50, 0, "RE1")])
check("ein ICE +45, Rest pünktlich: Einzelzug, keine Prognose", (r["verdict"], r["expected"], r["trigger"]),
      ("einzelzug", 0, False))
r = verdict([ob(4), ob(19, 45, "ICE523", long=True), ob(34, 0)], own={"delay": 22})
check("eigener Zug +22 neben dem einen ICE: Etikett Einzelfall", r["tag"], "Einzelfall")
r = verdict([ob(4), ob(19), ob(34)], own={"delay": 22})
check("alle anderen pünktlich, eigener Zug +22: Einzelfall", (r["verdict"], r["tag"]), ("ruhig", "Einzelfall"))
r = verdict([ob(4), ob(19), ob(34)], own={"delay": 4})
check("Gegenprobe: eigener Zug +4: kein Etikett", r["tag"], "")
r = verdict([ob(4), ob(19), ob(34)], own={"cancelled": True})
check("eigener Zug fällt aus, Rest pünktlich: Einzelfall", r["tag"], "Einzelfall")
# Blockade: ein fremder Zug dicht davor mit großer Verspätung bremst
r = verdict([ob(4), ob(50, 40, "RE1", hour=7), ob(40, 0, "RE1"), ob(55, 0, "RE1")])
check("Blockade: Zug 14 min davor +40: halbe Prognose, löst aus", (r["verdict"], r["expected"], r["trigger"], r["text"]),
      ("einzelzug", 20, True, "Zug davor +40"))
r = verdict([ob(4), ob(50, 19, "RE1"), ob(40, 0, "RE1"), ob(55, 0, "RE1")])
check("Gegenprobe: Zug davor nur +19: keine Blockade", (r["expected"], r["trigger"]), (0, False))
r = verdict([ob(4), ob(35, 40, "RE1"), ob(40, 0, "RE1"), ob(55, 0, "RE1")])
check("Gegenprobe: Zug 29 min davor (> 25): keine Blockade", (r["expected"], r["trigger"]), (0, False))

# ---- linie -------------------------------------------------------------------------
r = verdict([ob(4), ob(19, 0, "ICE523", long=True), ob(34, 22, "RE5"), ob(50, 0, "RE1")])
check("RE 5 um 7:34 +22 (30 min davor), Rest pünktlich: Linie, 18 min, löst aus",
      (r["verdict"], r["expected"], r["trigger"], r["text"]), ("linie", 18, True, "Vorgänger RE5 +22"))
r = verdict([ob(4), ob(19, 0, "ICE523", long=True), ob(34, 18, "RE5"), ob(50, 0, "RE1")])
check("Gegenprobe: +18 dicht davor: 14 min, noch kein Auslöser", (r["expected"], r["trigger"]), (14, False))
r = verdict([ob(4, 0, "RE5", hour=6), ob(19, 0, "ICE523", long=True, hour=6), ob(4, 30, "RE5", hour=6), ob(50, 0, "RE1", hour=7)])
check("Vorgänger der Linie 120 min davor (6:04) +30: Umlauf, mit Puffer (30-5)*0.8 = 20", (r["verdict"], r["expected"]), ("linie", 20))
r = verdict([ob(4, 30, "RE5", hour=5), ob(19, 0, "ICE523", long=True, hour=7), ob(34, 0, "RE5")])
check("Gegenprobe: Vorgänger 3 Stunden davor (5:04) zählt nicht als Umlauf", r["expected"], 0)
# ein Zug der Linie NACH dem Pendelzug sagt nichts über den Pendelzug
r = verdict([ob(4), ob(19), ob(34), ob(34, 40, "RE5", hour=8)])
check("Zug der Linie danach +40: kein Mitschleppen", r["expected"], 0)

# ---- streckenweit ------------------------------------------------------------------
r = verdict([ob(4, 18), ob(19, 30, "ICE523", long=True), ob(34, 24), ob(50, 20, "RE1")])
check("vier Züge +18..+30: streckenweit", (r["verdict"], r["affected"], r["n"]), ("streckenweit", 4, 4))
check("Prognose = gewichteter Median × 0,8, löst aus", (r["trigger"], 14 <= r["expected"] <= 24), (True, True))
check("Text nennt Anzahl und Median", r["text"].startswith("Strecke: 4 von 4 Zügen +"), True)
r = verdict([ob(4, 0), ob(19, 0, "ICE523", long=True), ob(34, 15), ob(50, 15, "RE1"), ob(55, 0, "RE1"), ob(40, 0, "RE5"), ob(45, 0, "RE1")])
check("zwei Linien betroffen: streckenweit, auch wenn die Mehrheit läuft",
      r["verdict"], "streckenweit")
r = verdict([ob(4, 0), ob(10, 0, "RE1"), ob(19, 0, "ICE523", long=True), ob(34, 15, "RE5"), ob(40, 15, "RE5"), ob(50, 0, "RE1"),
             ob(55, 0, "RE1"), ob(58, 0, "RE1")])
check("Gegenprobe: zwei RE-5-Züge, Rest läuft: kein streckenweit (nur eine Linie, kleiner Anteil)",
      r["verdict"], "linie")
r = verdict([ob(4, 0), ob(34, 30, "RE5", cancelled=True), ob(19, 0, "ICE523", long=True), ob(50, 25, "RE1")])
check("ein ausgefallener Zug zählt wie +30", (r["verdict"], r["affected"]), ("streckenweit", 2))
# Gewichtung: der Zug dicht am Pendelzug entscheidet mehr als einer weit weg
near = verdict([ob(4, 0, hour=6), ob(34, 40, "RE1", hour=7), ob(40, 40, "RE1"), ob(25, 40, "RE1"), ob(20, 0, "ICE523", long=True, hour=6)])
check("Gewicht: nahe betroffene Züge heben den Anteil", near["verdict"], "streckenweit")

# ---- der Abend vom 10.12.2026 (IRIS, Bonn -> Düsseldorf) -----------------------------
EVE = datetime(2026, 12, 10, 21, 34, tzinfo=TZ)
def ev(h, m, delay, line="NXRE5", long=False):
    return {"planned": datetime(2026, 12, 10, h, m, tzinfo=TZ), "delay": delay, "cancelled": False, "line": line,
            "ids": {sl._norm(line), "RE5"} if "RE5" in line else {sl._norm(line)}, "long": long, "known": True, "source": "IRIS"}
r = sl.assess([ev(20, 4, 37), ev(20, 44, 76, "IC2349", True), ev(21, 4, 38)], "RE5", EVE)
check("10.12.: RE 5 +37/+38 und IC +76: streckenweit, löst aus", (r["verdict"], r["trigger"]), ("streckenweit", True))

# ---- OpenBoards lesen ----------------------------------------------------------------
BONN, DUS, KOELN = mock_openboards.BONN, mock_openboards.DUS, mock_openboards.KOELN


def entry(minute, delay=0, line="RE5", cat="NX", journey="j", via=(KOELN, DUS), dest="8000191", cancelled=False,
          timetype="REAL", hour=7, number=28526):
    sched = datetime(2026, 11, 10, hour, minute, tzinfo=TZ)
    e = {"journeyId": f"{journey}-{hour}{minute}", "evaNumber": BONN, "timeSchedule": sched.isoformat(),
         "time": (sched + timedelta(minutes=delay)).isoformat(), "timeType": timetype, "platformSchedule": {"name": "1"},
         "platform": {"name": "1"}, "journeyInfo": {"destination": {"evaNumber": dest}},
         "transport": {"category": cat, "journeyNumber": number, "journeyDescription": line, "line": {"name": line},
                       "via": [{"evaNumber": v} for v in via]}}
    if cancelled:
        e["cancelled"] = True
    return e


def board(*entries):
    return {"departures": list(entries), "stopPlaces": mock_openboards._stops(), "messages": {}}


obs = sl.observations_openboards([board(
    entry(34, 22),                                                    # RE 5 +22, über Köln und Düsseldorf
    entry(40, 5, "RE5", via=("8000191",), dest="8000191"),           # Gegenrichtung (Koblenz): zählt nicht
    entry(50, 0, "ICE523", cat="ICE", via=(DUS,), dest="8000085"),    # ICE endet in Düsseldorf: Ziel = Ausstieg
    entry(55, 0, "RE1", cancelled=True),                              # gestrichen
    entry(59, 0, "RE1", timetype="PREVIEW", hour=8),                 # Zukunft ohne Echtzeit: unbekannt
)], DUS, PT, NOW, TZ)
by = {(o["line"], o["planned"].strftime("%H:%M")): o for o in obs}
check("OpenBoards: 4 Züge in Richtung Düsseldorf (Gegenrichtung fällt heraus)", sorted(k[1] for k in by),
      ["07:34", "07:50", "07:55", "08:59"])
check("RE 5 +22 mit Echtzeit", (by[("RE5", "07:34")]["delay"], by[("RE5", "07:34")]["known"]), (22, True))
check("ICE als Fernverkehr, Ziel direkt Düsseldorf", (by[("ICE523", "07:50")]["long"], by[("ICE523", "07:50")]["delay"]), (True, 0))
check("gestrichener Zug", (by[("RE1", "07:55")]["cancelled"], by[("RE1", "07:55")]["delay"]), (True, 0))
check("Zukunft ohne Echtzeit ist unbekannt", by[("RE1", "08:59")]["known"], False)
check("Linie wird über idents gefunden", "RE5" in by[("RE5", "07:34")]["ids"], True)
dup = sl.observations_openboards([board(entry(34, 22)), board(entry(34, 22))], DUS, PT, NOW, TZ)
check("dasselbe Fenster doppelt: eine Beobachtung", len(dup), 1)
cut = sl.observations_openboards([board(entry(34, 22, via=tuple(str(i) for i in range(30))))], DUS, PT, NOW, TZ)
check("Via-Liste voll (30), Ziel nicht darin: Richtung unbekannt, nicht gezählt", cut, [])

# ---- IRIS lesen ----------------------------------------------------------------------
PLAN = """<timetable>
<s id="-1-2611100704-6"><tl c="NX"/><dp pt="2611100704" l="RE5" ppth="Köln Hbf|Düsseldorf Hbf"/></s>
<s id="-2-2611100719-7"><tl c="ICE" n="523"/><dp pt="2611100719" l="" ppth="Köln Hbf|Düsseldorf Hbf|Duisburg Hbf"/></s>
<s id="-3-2611100734-6"><tl c="NX" n="10416"/><dp pt="2611100734" l="RE5" ppth="Köln Hbf|Düsseldorf Hbf"/></s>
<s id="-4-2611100804-6"><tl c="NX" n="10418"/><dp pt="2611100804" l="RE5" ppth="Köln Hbf|Düsseldorf Hbf"/></s>
<s id="-5-2611100740-6"><tl c="NX" n="10500"/><dp pt="2611100740" l="RE5" ppth="Remagen|Koblenz Hbf"/></s>
<s id="-6-2611100550-6"><tl c="NX" n="10300"/><dp pt="2611100550" l="RE5" ppth="Köln Hbf|Düsseldorf Hbf"/></s>
<s id="-7-2611100900-6"><tl c="NX" n="10600"/><dp pt="2611100900" l="RE1" ppth="Köln Hbf|Düsseldorf Hbf"/></s>
<s id="-8-2611100750-6"><tl c="NX" n="10700"/><dp pt="2611100750" l="RE1" ppth="Köln Hbf|Düsseldorf Hbf"/></s>
</timetable>""".encode()
CHG = b"""<timetable><s id="-3-2611100734-6"><dp ct="2611100756"/></s><s id="-2-2611100719-7"><dp cs="c"/></s>
<s id="-8-2611100750-6"><dp ct="2611100810"/></s></timetable>"""
o = sl.observations_iris([PLAN], CHG, PT, "Düsseldorf Hbf", NOW, TZ)
by = {(x["line"], x["planned"].strftime("%H:%M")): x for x in o}
check("IRIS: Richtung über den Laufweg; zu früh (5:50), zu spät (9:00) und Gegenrichtung fallen heraus",
      sorted(k[1] for k in by), ["07:04", "07:19", "07:34", "07:50", "08:04"])
check("IRIS: +22 aus fchg", by[("RE5", "07:34")]["delay"], 22)
check("IRIS: Ausfall (cs=c)", (by[("ICE523", "07:19")]["cancelled"], by[("ICE523", "07:19")]["long"]), (True, True))
check("IRIS: schon abgefahren ohne Änderung = pünktlich und bekannt", (by[("RE5", "07:04")]["delay"], by[("RE5", "07:04")]["known"]),
      (0, True))
check("IRIS: kommender Zug mit Ist-Zeit ist bekannt, ohne Ist-Zeit nicht",
      (by[("RE1", "07:50")]["known"], by[("RE5", "08:04")]["known"]), (True, False))
check("IRIS: Linie über l und Kategorie+Nummer", {"RE5", "NXRE5", "NX10416"} <= by[("RE5", "07:34")]["ids"], True)
check("IRIS ohne fchg: alles pünktlich", {x["delay"] for x in sl.observations_iris([PLAN], None, PT, "Düsseldorf Hbf", NOW, TZ)}, {0})

# ---- sammeln, ausweichen, Fehler -----------------------------------------------------
CFG = {"station": "Bonn Hbf", "target": "Düsseldorf Hbf", "cat": "RE", "num": "5"}
calls = {"ob": 0, "iris": 0}


def many(n):
    return [{"planned": PT - timedelta(minutes=10 * (i + 1)), "delay": 0, "cancelled": False, "line": "RE1",
             "ids": {"RE1"}, "long": False, "known": True, "source": "OpenBoards"} for i in range(n)]


def fake_ob(n=None, err=None):
    def f(*a, **k):
        calls["ob"] += 1
        if err:
            raise err
        return many(n)
    return f


def fake_iris(extra=3, err=None):
    def f(*a, **k):
        calls["iris"] += 1
        if err:
            raise err
        return [dict(o, source="IRIS", line="X%d" % i) for i, o in enumerate(many(extra))]
    return f


orig_ob, orig_iris = sl._from_openboards, sl._from_iris
try:
    sl._from_openboards, sl._from_iris = fake_ob(4), fake_iris()
    res = sl.collect(None, CFG, PT, NOW, TZ, "id", "key")
    check("OpenBoards liefert genug: IRIS wird nicht gefragt", (len(res), calls["ob"], calls["iris"]), (4, 1, 0))
    calls.update(ob=0, iris=0)
    sl._from_openboards = fake_ob(1)
    res = sl.collect(None, CFG, PT, NOW, TZ, "id", "key")
    check("OpenBoards liefert zu wenig: IRIS ergänzt", (calls["iris"], len(res)), (1, 4))
    calls.update(ob=0, iris=0)
    sl._from_openboards = fake_ob(err=RuntimeError("OpenBoards HTTP 403"))
    res = sl.collect(None, CFG, PT, NOW, TZ, "id", "key")
    check("OpenBoards-Fehler: IRIS übernimmt", (calls["iris"], len(res)), (1, 3))
    calls.update(ob=0, iris=0)
    res = sl.collect(None, CFG, PT, NOW, TZ, None, None)
    check("ohne Schlüssel gleich IRIS", (calls["ob"], calls["iris"]), (0, 1))
    sl._from_iris = fake_iris(err=RuntimeError("IRIS nicht abrufbar"))
    res = sl.collect(None, CFG, PT, NOW, TZ, None, None)
    check("beide Quellen weg: leere Liste, kein Fehler", res, [])
    # load(): eigener Zug wird ausgeschlossen, Fehler werden „unklar“
    status.reset() if hasattr(status, "reset") else None
    sl._from_openboards = lambda *a, **k: [ob(4), ob(19), ob(34, 22), dict(ob(4), planned=PT, delay=30)]
    r = sl.load(None, CFG, PT, NOW, TZ, {"state": "late", "delay": 0}, "id", "key")
    check("load: der Pendelzug selbst (8:04, RE 5) zählt nicht als anderer Zug", (r["verdict"], r["n"]), ("linie", 3))
    sl._from_openboards = fake_ob(err=ValueError("kaputt"))
    sl._from_iris = fake_iris(err=ValueError("kaputt"))
    r = sl.load(None, CFG, PT, NOW, TZ, {"state": "late"}, "id", "key")
    check("load: alles kaputt -> unklar, ohne Auslöser", (r["verdict"], r["trigger"]), ("unklar", False))
    sl._from_openboards = lambda *a, **k: 1 / 0
    r = sl.load(None, CFG, PT, NOW, TZ, {"state": "late"}, "id", "key")
    check("load: unerwarteter Fehler im Modell wird abgefangen", r["verdict"], "unklar")
    check("load ohne Ausstieg: unklar", sl.load(None, {"station": "Bonn Hbf"}, PT, NOW, TZ, {}, "i", "k")["verdict"], "unklar")
finally:
    sl._from_openboards, sl._from_iris = orig_ob, orig_iris

# ---- Anbindung an Plan B ------------------------------------------------------------
def tr(**kw):
    base = {"label": "RE 5", "state": "ok", "delay": 0, "alerts": [], "arrival": {"name": "Düsseldorf", "planned": "8:58",
            "actual": "8:58", "delay": 0, "cancelled": False}}
    base.update(kw)
    return base


lage = sl.assess([ob(4), ob(19, 0, "ICE523", long=True), ob(34, 22), ob(50, 0, "RE1")], "RE5", PT)
check("Plan B: pünktlicher RE 5, Lage Linie +22: Auslöser Vorgänger", planb.reasons(tr(), lage), ["Vorgänger RE5 +22"])
lage = sl.assess([ob(4), ob(19), ob(34)], "RE5", PT)
check("Gegenprobe: ruhige Lage, pünktlicher Zug: nichts", planb.reasons(tr(), lage), [])
check("Gegenprobe: ohne Lage nichts", planb.reasons(tr(), None), [])

# ---- seit 1.98: gekoppelte Fernzüge zählen einmal, Fernzug + leicht später Regionalzug ist keine Streckenlage ----
unb = [ob(30, 0, "RE1"), ob(40, 0, "RE5")]
r = verdict(unb + [ob(46, 68, "ICE1022", long=True), ob(46, 68, "ICE2812", long=True), ob(21, 12, "RE1")])
check("gekoppelte ICE (gleiche Minute, gleiche Verspätung) zählen einmal", r["n"], 4)
check("ICE + RE 1 +12: nicht streckenweit", r["verdict"], "einzelzug")
r = verdict(unb + [ob(46, 68, "ICE1022", long=True), ob(46, 68, "ICE2812", long=True)])
check("Gegenprobe: zwei Regionalzüge auf zwei Linien bleiben streckenweit",
      verdict([ob(20, 30, "RE1"), ob(30, 30, "RB27"), ob(40, 0, "RE5")])["verdict"], "streckenweit")
check("gekoppelte RE (nicht Fernverkehr) werden nicht zusammengelegt",
      verdict([ob(30, 20, "RE1"), ob(30, 20, "RE9"), ob(40, 0, "RE5")])["affected"], 2)


print("\nAlles in Ordnung" if not fails else f"\n{fails} Prüfung(en) fehlgeschlagen")
sys.exit(1 if fails else 0)
