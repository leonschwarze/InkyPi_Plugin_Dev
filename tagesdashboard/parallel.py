"""
Mehrere Abrufe gleichzeitig (seit 1.109).

Das Hauptbild wartet fast nur auf das Netz: Kalender, Wetter, Radar, Pollen … Nacheinander summieren sich diese
Wartezeiten, gleichzeitig zählt nur die längste. Aufgaben startet die Abrufe in Threads; abgeholt wird das Ergebnis
genau dort, wo der Abruf vorher stand:

    aufgaben.start("radar", radar.fetch, lat, lon, now)
    …
    frames = aufgaben.holen("radar")     # wartet, falls nötig; ein Fehler des Abrufs kommt hier wieder heraus

Damit bleibt der Ablauf in generate_image derselbe, auch das try/except um jede Quelle. Drei Regeln:

  * Was eine Aufgabe an status meldet (use/ok/fail), sammelt sie für sich. Erst holen() übernimmt die Meldungen,
    deshalb hängt die Statusanzeige nicht davon ab, welcher Abruf zufällig zuerst fertig ist.
  * Wird ein Ergebnis nicht gebraucht (z. B. Radar, wenn das Wetter ausfällt), holt es niemand ab: Seine Meldungen
    zählen dann nicht.
  * Höchstens MAX_THREADS Abrufe zugleich. Mehr bringt auf dem Pi nichts und kostet Speicher.
"""

import contextvars
import time as _time
from concurrent.futures import ThreadPoolExecutor

try:
    from . import status
except ImportError:  # Tests importieren die Module ohne Paket
    import status

MAX_THREADS = 5


class Aufgaben:
    """Benannte Abrufe einer Aktualisierung. ende() immer aufrufen (try/finally)."""

    def __init__(self, threads=MAX_THREADS):
        self._threads = threads
        self._pool = None
        self._laufend = {}   # Name -> Future
        self.dauer = {}      # Name -> Sekunden, für die Zeitenzeile im Journal

    def start(self, name, fn, *args, **kwargs):
        if self._pool is None:  # Bilder aus dem Zwischenspeicher brauchen keine Threads
            self._pool = ThreadPoolExecutor(max_workers=self._threads, thread_name_prefix="dashboard")
        self._laufend[name] = self._pool.submit(contextvars.copy_context().run, self._lauf, name, fn, args, kwargs)

    def _lauf(self, name, fn, args, kwargs):
        meldungen = status.sammeln()
        beginn = _time.monotonic()
        try:
            return fn(*args, **kwargs), None, meldungen
        except Exception as exc:  # reicht holen() weiter
            return None, exc, meldungen
        finally:
            self.dauer[name] = _time.monotonic() - beginn

    def gestartet(self, name):
        return name in self._laufend

    def holen(self, name):
        """Ergebnis der Aufgabe; wirft den Fehler, den der Abruf geworfen hat."""
        ergebnis, fehler, meldungen = self._laufend.pop(name).result()
        status.uebernehmen(meldungen)
        if fehler is not None:
            raise fehler
        return ergebnis

    def ende(self):
        """Nicht abgeholte Aufgaben verwerfen; auf laufende wird nicht gewartet."""
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        self._laufend.clear()


def abbilden(fn, werte, threads=4):
    """fn für jeden Wert gleichzeitig: Liste [(ergebnis, fehler)] in der Reihenfolge der Werte. fn meldet nichts an
    status; das macht der Aufrufer danach, in fester Reihenfolge."""
    werte = list(werte)

    def lauf(wert):
        try:
            return fn(wert), None
        except Exception as exc:
            return None, exc

    if len(werte) < 2:
        return [lauf(w) for w in werte]
    with ThreadPoolExecutor(max_workers=min(threads, len(werte))) as pool:
        return list(pool.map(lauf, werte))
