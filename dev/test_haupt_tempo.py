"""Tempo des Hauptbilds (seit 1.109): Abrufe laufen gleichzeitig (tagesdashboard/parallel.py).

  python dev/test_haupt_tempo.py

Rendert dieselben Lagen mit simulierter Netzverzögerung (LATENZ je Anfrage) einmal nacheinander und einmal gleichzeitig
und prüft: gleiches Bild, gleiche Statusanzeige, gleich viele Anfragen, kürzere Datenphase. Dazu ohne Rendern:
Reihenfolge und Fehler in Aufgaben, der große VRR-Feed wird nur einmal geladen. Die Zahlen zeigen nur, wie viel
Wartezeit wegfällt; wie lange der Pi wirklich braucht, steht dort im Journal (grep "Dashboard: Zeiten")."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DEV = Path(__file__).resolve().parent
LATENZ = 0.25
LAGEN = {
    "tag": ["--time", "2026-11-10 15:07", "--radar", "schauer", "--air", "schlecht"],
    "morgen": ["--time", "2026-11-10 07:42", "--train", "stark", "--planb", "beide"],
    "nacht": ["--time", "2026-11-10 23:40", "--pegel", "normal", "--polar", "kp7"],
    "ausfall": ["--time", "2026-11-11 07:20", "--news", "keine", "--radar", "down", "--pollen", "ausfall"],
}


def lauf(art, out, argv):
    """Ein Rendern in diesem Prozess, mit Verzögerung; schreibt zeiten.json."""
    sys.path.insert(0, str(DEV))
    import mock_apt
    import render
    import requests
    install, innen, zahl, werte = mock_apt.install, threading.local(), [], {}

    def bremse(fn):
        def langsam(*a, **k):
            if getattr(innen, "an", False):  # get ruft request auf: nur einmal warten
                return fn(*a, **k)
            innen.an = True
            try:
                zahl.append(1)
                time.sleep(LATENZ)
                return fn(*a, **k)
            finally:
                innen.an = False
        return langsam

    def danach(*a, **k):  # mock_apt ist die letzte Attrappe: ab hier wird jede Anfrage gebremst
        install(*a, **k)
        for name in ("get", "post", "request"):
            setattr(requests.Session, name, bremse(getattr(requests.Session, name)))
        td = sys.modules["plugins.tagesdashboard.tagesdashboard"]
        if art == "nacheinander":
            par = td.parallel

            class Sofort(par.Aufgaben):
                def start(self, name, fn, *args, **kwargs):
                    super().start(name, fn, *args, **kwargs)
                    self._laufend[name].exception()  # warten, bis sie fertig ist
            par.Aufgaben = Sofort
            einzeln = par.abbilden
            par.abbilden = lambda fn, liste, threads=4: einzeln(fn, liste, threads=1)
        basis = td.Tagesdashboard.render_image

        def bild(self, dims, html, css, params):
            werte.update(daten=time.monotonic() - werte["start"], anfragen=len(zahl), status=params.get("status"),
                         quellen=list(td.status._used))
            return basis(self, dims, html, css, params)
        td.Tagesdashboard.render_image = bild
        start = td.Tagesdashboard.generate_image

        def messen(self, *args):
            werte["start"] = time.monotonic()
            return start(self, *args)
        td.Tagesdashboard.generate_image = messen

    mock_apt.install = danach
    sys.argv = ["render.py", "tagesdashboard", "--sizes", "800x480", "--out", out,
                "--inkypi", os.environ.get("INKYPI_DIR", str(DEV.parent.parent / "InkyPi")), *argv]
    render.main()
    werte.pop("start")
    Path(out, "zeiten.json").write_text(json.dumps(werte))


FAILED = []


def check(ok, name):
    print(("ok     " if ok else "FEHLER ") + name)
    if not ok:
        FAILED.append(name)


def rendern(name, art):
    out = tempfile.mkdtemp(prefix=f"tempo-{name}-")
    r = subprocess.run([sys.executable, __file__, "--lauf", art, out, *LAGEN[name]], capture_output=True, text=True,
                       env=dict(os.environ, TMPDIR=out))
    if r.returncode:
        print(r.stdout[-500:], r.stderr[-2000:])
        return None
    png = next(Path(out).glob("*.png")).read_bytes()
    return dict(json.loads(Path(out, "zeiten.json").read_text()), png=png)


def bilder():
    arten = [(n, a) for n in LAGEN for a in ("nacheinander", "gleichzeitig")]
    with ThreadPoolExecutor(3) as pool:
        res = dict(zip(arten, pool.map(lambda x: rendern(*x), arten)))
    for name in LAGEN:
        alt, neu = res[(name, "nacheinander")], res[(name, "gleichzeitig")]
        if not alt or not neu:
            check(False, f"{name}: Rendern")
            continue
        print(f"       {name}: {alt['anfragen']} Anfragen, Datenphase {alt['daten']:.1f} s → {neu['daten']:.1f} s")
        check(alt["png"] == neu["png"], f"{name}: gleiches Bild")
        check(alt["status"] == neu["status"] and alt["quellen"] == neu["quellen"], f"{name}: gleiche Statusanzeige")
        check(alt["anfragen"] == neu["anfragen"], f"{name}: gleich viele Anfragen ({neu['anfragen']})")
        check(neu["daten"] < alt["daten"] * 0.75, f"{name}: Datenphase mindestens ein Viertel kürzer")


def bausteine():
    sys.path.insert(0, str(DEV.parent / "tagesdashboard"))
    import parallel
    import sperrung
    import status
    import strecke
    status.reset()
    jobs = parallel.Aufgaben()

    def quelle(name, dauer, fehler=None):
        status.use(name)
        time.sleep(dauer)
        if fehler:
            status.fail(name, fehler)
            raise fehler
        status.ok(name)
        return name.lower()

    jobs.start("a", quelle, "A", 0.2)
    jobs.start("b", quelle, "B", 0.0, RuntimeError("weg"))
    jobs.start("c", quelle, "C", 0.0, RuntimeError("ungenutzt"))
    check(jobs.holen("a") == "a", "Ergebnis kommt an")
    try:
        jobs.holen("b")
        check(False, "Fehler kommt bei holen() heraus")
    except RuntimeError as exc:
        check(str(exc) == "weg", "Fehler kommt bei holen() heraus")
    jobs.ende()
    check([e[:2] for e in status._events] == [("A", "use"), ("A", "ok"), ("B", "use"), ("B", "fail")],
          "Meldungen in Abholreihenfolge, nicht Abgeholtes zählt nicht")
    check(parallel.abbilden(lambda x: 6 // x, [3, 0, 2])[0] == (2, None)
          and isinstance(parallel.abbilden(lambda x: 6 // x, [3, 0, 2])[1][1], ZeroDivisionError),
          "abbilden: Reihenfolge bleibt, Fehler je Wert")

    class Feed:
        zahl = 0
        status_code, content = 200, b"{}"

        def get(self, *a, **k):
            Feed.zahl += 1
            time.sleep(0.2)
            return self

        def json(self):
            return {"infos": {"current": []}}
    status.reset()
    a = threading.Thread(target=sperrung.fetch, args=(Feed(), {"RE5"}))
    a.start()
    time.sleep(0.05)
    msgs = strecke.fetch(Feed(), "RE5")
    a.join()
    check(Feed.zahl == 1 and msgs == [], "VRR-Feed: Sperrung und Strecke teilen einen Abruf")
    check((strecke.NAME, "ok", "") in status._events, "VRR-Feed: Strecke meldet trotzdem „ok“")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--lauf"]:
        lauf(sys.argv[2], sys.argv[3], sys.argv[4:])
    else:
        bausteine()
        bilder()
        print(f"\n{len(FAILED)} Fehler" if FAILED else "\nalles in Ordnung")
        sys.exit(bool(FAILED))
