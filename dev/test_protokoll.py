"""Ausführliches Protokoll (seit 1.105) ohne Rendern: Schalter, Präfix „Warum“, Anfahrt-Begründungen, keine Termintitel.

  python dev/test_protokoll.py
"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tagesdashboard"))
import protokoll  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print(("ok   " if ok else "FEHLER ") + name)


class Sammler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.zeilen = []

    def emit(self, record):
        self.zeilen.append(record.getMessage())


log = logging.getLogger("test_protokoll")
log.setLevel(logging.INFO)
h = Sammler()
log.addHandler(h)

protokoll.set_on(False)
protokoll.warum(log, "Karte %s: %d", "Radar", 3)
check("aus: nichts im Journal", h.zeilen == [])
protokoll.set_on(True)
protokoll.warum(log, "Karte %s: %d", "Radar", 3)
check("an: Zeile mit Präfix „Warum“", h.zeilen == ["Warum Karte Radar: 3"])
protokoll.set_on(False)
check("wieder aus", not protokoll.on())

# Anfahrt: Begründung ohne Titel und Adresse (nutzt den Aufbau von test_anfahrt_rad.py)
import runpy  # noqa: E402
import io  # noqa: E402
import contextlib  # noqa: E402

anf = logging.getLogger("anfahrt")
h2 = Sammler()
anf.addHandler(h2)
anf.setLevel(logging.INFO)
protokoll.set_on(True)
sys.argv = ["x"]
with contextlib.redirect_stdout(io.StringIO()):
    try:
        runpy.run_path(str(Path(__file__).resolve().parent / "test_anfahrt_rad.py"), run_name="x")
    except SystemExit:
        pass
protokoll.set_on(False)
warum = [z for z in h2.zeilen if z.startswith("Warum Anfahrt")]
check("Anfahrt schreibt Begründungen", any("Rad –" in z for z in warum) and any("ÖPNV –" in z for z in warum))
check("… mit Grund und Radwegen", any("Radwege" in z and "Grenze" in z for z in warum))
sys.exit(1 if fails else 0)
