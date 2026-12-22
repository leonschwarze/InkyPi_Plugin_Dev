"""Geschenkte Minuten (seit 1.115): Ist der Zug sicher verspätet, rückt auch die Zeit zum Losgehen nach hinten.

Die Zugkarte nennt dann „Los erst 7:57 statt 7:43“. Die Zeit zum Losgehen ist
    Abfahrt − Weg zum Bahnhof − Puffer.
Beim festen Pendelzug fährt Leon im Regelfall mit dem Rad (Transitous, Radroute; ersatzweise Luftlinie), bei
Kalenderfahrten gilt der Weg, der schon fürs Zugfenster berechnet wurde (reise.py).

Sicherheit gegen „der Zug holt wieder auf“: Es zählt nur eine Verspätung ab `MIN_DELAY` Minuten, und von ihr
bleiben `SAFETY` Minuten als Reserve unberührt. Das Bild wird im Zugfenster nur etwa alle fünf Minuten neu
gezeichnet; holt der Zug auf, springt die Zeit beim nächsten Zeichnen zurück. Deshalb steht eine Uhrzeit auf der
Karte, kein Minutenzähler. Bei Ausfall, Teilausfall und abgefahrenem Zug gibt es keinen Hinweis.
"""
import logging
import time as _time
from datetime import timedelta

try:
    from . import anfahrt
except ImportError:  # pragma: no cover (Tests laden die Module einzeln)
    import anfahrt

logger = logging.getLogger(__name__)

MIN_DELAY = 6          # Minuten: erst ab dieser Verspätung (Verspätungen von 1–5 min ändern oft noch)
SAFETY = 3             # Minuten Reserve, die nie verschenkt werden
MIN_GIFT = 3           # Minuten: kleinere Gewinne sind keine Zeile wert
BUFFER_MIN = 5         # Puffer vor der Abfahrt (wie die Kalenderfahrten, reise.DEFAULTS["buffer"])
WEG_TTL = 6 * 3600     # Radweg je Bahnhof und Standort so lange merken
GUESS_TTL = 900
_WEG = {}


def hm(dt):
    return f"{dt.hour}:{dt.minute:02d}"


def bike_to_station(station, home, arrive, tz, session=None):
    """(Minuten, geschätzt?) mit dem Rad von zu Hause zum Bahnhof; None, wenn Bahnhof oder Standort fehlen.
    Der Bahnhofsname steht nicht im Log (wie bei reise.walk_minutes)."""
    if not station or not home or home[0] is None or home[1] is None:
        return None
    key = (station.lower(), round(home[0], 3), round(home[1], 3))
    hit = _WEG.get(key)
    if hit and hit[0] > _time.time():
        return hit[1], hit[2]
    try:
        sess = anfahrt._session(session)
        was, anfahrt.logger.disabled = anfahrt.logger.disabled, True
        try:
            pos = anfahrt.resolve(sess, station, {"places": [], "home": home})
        finally:
            anfahrt.logger.disabled = was
        if pos is None:
            return None
        minutes, guessed = anfahrt.bike_minutes(sess, home, pos, arrive, tz)
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.info("Geschenkte Minuten: Weg zum Bahnhof nicht berechenbar (%s)", exc)
        return None
    _WEG[key] = (_time.time() + (GUESS_TTL if guessed else WEG_TTL), minutes, guessed)
    return minutes, guessed


def hint(train, planned_dt, walk_min, now, buffer=BUFFER_MIN):
    """Hinweis oder None. `train` = Ergebnis von bahn.load (state, delay, actual), `planned_dt` die planmäßige
    Abfahrt, `walk_min` der Weg zum Bahnhof in Minuten.

    {"go": neue Zeit, "was": bisherige Zeit, "gift": Minuten, "now": jetzt schon Zeit zu gehen?}"""
    if not train or walk_min is None:
        return None
    if train.get("state") not in ("late", "slight"):   # ok, ausgefallen, abgefahren, unbekannt: nichts verschieben
        return None
    delay = int(train.get("delay") or 0)
    if delay < MIN_DELAY:
        return None
    gift = delay - SAFETY
    if gift < MIN_GIFT:
        return None
    was = planned_dt - timedelta(minutes=walk_min + buffer)
    go = was + timedelta(minutes=gift)
    if now >= planned_dt + timedelta(minutes=delay):   # Zug sollte schon weg sein
        return None
    return {"go": go, "was": was, "gift": gift, "now": now >= go}


def text(h):
    """Zeile für die Zugkarte: „Los erst 7:57 statt 7:43“ bzw. „Los jetzt · sonst 7:43“ (nie als Zähler)."""
    if h["now"]:
        return f"Los jetzt · sonst {hm(h['was'])}"
    return f"Los erst {hm(h['go'])} statt {hm(h['was'])}"


def boundaries(h):
    """Ab dieser Zeit ist der Hinweis überholt (für den Bild-Cache)."""
    return [h["go"]] if h and not h["now"] else []
