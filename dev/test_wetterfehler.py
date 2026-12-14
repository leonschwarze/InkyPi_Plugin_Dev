"""Wetter-Client: Fehlerarten und Wiederholen bei Bright-Sky-Störungen (seit 1.91).

  python dev/test_wetterfehler.py

Prüft: 5xx wird dreimal versucht und ergibt die Art "server"; 4xx wird nicht wiederholt ("client"); ein
Verbindungsfehler wird wiederholt und ergibt "netz"; die Meldungen unterscheiden sich; und die Meldung nennt bei einer
Störung nicht mehr „Internetverbindung prüfen“. Das Dashboard-Verhalten (alte Daten + Kopfhinweis) prüft test_offline.py.
"""
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "dev"
INKYPI = Path(os.environ.get("INKYPI_DIR", ROOT.parent / "InkyPi")).resolve() / "src"
sys.path.insert(0, str(DEV))
from render import link_plugins  # noqa: E402

link_plugins(INKYPI)
os.chdir(INKYPI)
sys.path.insert(0, str(INKYPI))

import mock_brightsky  # noqa: E402
from plugins.dwd_wetter import dwd_wetter as dw  # noqa: E402

T = datetime(2026, 11, 10, 15, 7, tzinfo=ZoneInfo("Europe/Berlin"))
fails = 0


def check(name, cond):
    global fails
    if not cond:
        fails += 1
    print(("ok     " if cond else "FEHLER ") + name)


def versuch(**kw):
    """Ein Aufruf von _get unter simulierter Störung; Rückgabe (WetterFehler oder None, Zahl der Anfragen)."""
    mock_brightsky.install(T, "trocken", **kw)
    import requests
    try:
        dw.DwdWetter({"id": "dwd_wetter"})._get(requests.Session(), "/weather", {"lat": 50.7, "lon": 7.1})
    except dw.WetterFehler as exc:
        return exc, len(mock_brightsky.CALLS)
    return None, len(mock_brightsky.CALLS)


exc, n = versuch(status=502)
check("502: Art „server“, Status 502", exc is not None and exc.kind == "server" and exc.status == 502)
check("502: drei Versuche", n == 3)
check("502: Meldung nennt den Dienst, nicht das Netz", "gestört" in str(exc) and "Internetverbindung" not in str(exc))

exc, n = versuch(status=500)
check("500: Art „server“, drei Versuche", exc is not None and exc.kind == "server" and n == 3)

exc, n = versuch(status=400)
check("400: Art „client“, nur ein Versuch", exc is not None and exc.kind == "client" and n == 1)
check("400: Meldung nennt die Ablehnung", "lehnt" in str(exc))

exc, n = versuch(fail=True)
check("Verbindungsfehler: Art „netz“, drei Versuche", exc is not None and exc.kind == "netz" and n == 3)
check("Verbindungsfehler: Meldung rät zur Internetverbindung", "Internetverbindung" in str(exc))

exc, n = versuch()
check("gesund: kein Fehler, ein Versuch", exc is None and n == 1)

print("ALLES OK" if not fails else f"{fails} FEHLER")
sys.exit(1 if fails else 0)
