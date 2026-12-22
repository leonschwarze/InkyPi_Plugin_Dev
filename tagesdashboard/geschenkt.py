"""Geschenkte Minuten (seit 1.115): Ist der Zug sicher verspätet, rückt auch die Zeit zum Losgehen nach hinten.

Die Zugkarte nennt dann „Los erst 7:57 statt 7:43“. Die Zeit zum Losgehen ist
    Abfahrt − Weg zum Bahnhof − Puffer.
Beim festen Pendelzug fährt Leon im Regelfall mit dem Rad (Transitous, Radroute; ersatzweise Luftlinie). Bei
Regen, Regenrisiko, Sturm oder Glätte auf dem Weg (anfahrt.bike_problem, wie bei der Anfahrt) geht er zu Fuß: Die Bus-
verbindung zum Bahnhof läuft über staubelastete Straßen und gilt als weniger verlässlich. Ist der Fußweg länger als
`WALK_LONG` Minuten, gilt doch der ÖPNV-Weg (reise.walk_minutes). Bei Kalenderfahrten gilt der Weg, der schon fürs
Zugfenster berechnet wurde (reise.py).

Sicherheit gegen „der Zug holt wieder auf“: Es zählt nur eine Verspätung ab `MIN_DELAY` Minuten, und von ihr
bleiben `SAFETY` Minuten als Reserve unberührt. Das Bild wird im Zugfenster nur etwa alle fünf Minuten neu
gezeichnet; holt der Zug auf, springt die Zeit beim nächsten Zeichnen zurück. Deshalb steht eine Uhrzeit auf der
Karte, kein Minutenzähler. Bei Ausfall, Teilausfall und abgefahrenem Zug gibt es keinen Hinweis, ebenso wenig, sobald der Zug auch mit sofortigem
Losgehen nicht mehr sicher zu schaffen ist (Weg + `MARGIN_MIN` nach der Abfahrt).
"""
import logging
import math
import time as _time
from datetime import timedelta

try:
    from . import anfahrt, reise
except ImportError:  # pragma: no cover (Tests laden die Module einzeln)
    import anfahrt
    import reise

logger = logging.getLogger(__name__)

MIN_DELAY = 6          # Minuten: erst ab dieser Verspätung (Verspätungen von 1–5 min ändern oft noch)
SAFETY = 3             # Minuten Reserve, die nie verschenkt werden
MIN_GIFT = 3           # Minuten: kleinere Gewinne sind keine Zeile wert
WALK_LONG = 35         # Minuten: ein längerer Fußweg bei Regen lohnt nicht, dann gilt der ÖPNV-Weg
WALK_KMH = 4.5         # Schätzung des Fußwegs aus der Luftlinie (Umweg 30 %)
MARGIN_MIN = 2         # Minuten: „Los jetzt“ nur, solange man mit dieser Reserve noch vor der Abfahrt am Bahnhof ist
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


def walk_to_station(sess, home, pos, arrive, tz):
    """(Minuten, geschätzt?) zu Fuß von a nach b: Transitous (directModes=WALK), sonst Luftlinie."""
    est = max(2, math.ceil(anfahrt.distance_km(home, pos) * 1.3 / WALK_KMH * 60))
    key = ("fuss", anfahrt._key(home), anfahrt._key(pos))
    hit = _WEG.get(key)
    if hit and hit[0] > _time.time():
        return hit[1], hit[2]
    params = {"fromPlace": anfahrt._key(home), "toPlace": anfahrt._key(pos), "time": anfahrt._utc(arrive),
              "arriveBy": "true", "directModes": "WALK", "transitModes": "", "maxDirectTime": 5400,
              "detailedLegs": "false"}
    try:
        data = anfahrt._plan(sess, params)
        walks = [int(it["duration"]) for it in data.get("direct") or []
                 if any(l.get("mode") == "WALK" for l in it.get("legs") or []) and it.get("duration") is not None]
        if walks:
            minutes = math.ceil(min(walks) / 60)
            _WEG[key] = (_time.time() + WEG_TTL, minutes, False)
            return minutes, False
    except Exception as exc:  # Auskunft aus: Luftlinie genügt
        logger.info("Geschenkte Minuten: Fußweg nicht abgefragt (%s) – Schätzung", exc)
    return est, True


def to_station(station, home, planned_dep, tz, now, records, rain_prob=30, session=None, buffer=None):
    """Weg zum Bahnhof für den festen Pendelzug: (Minuten, Art „Rad“/„zu Fuß“/„ÖPNV“, geschätzt?) oder None.
    Rad im Regelfall; bei Regen, Regenrisiko, Sturm oder Glätte zu Fuß, bei einem Fußweg über `WALK_LONG` ÖPNV."""
    buffer = BUFFER_MIN if buffer is None else buffer
    bike = bike_to_station(station, home, planned_dep - timedelta(minutes=buffer), tz, session)
    if bike is None:
        return None
    start = planned_dep - timedelta(minutes=bike[0] + buffer)
    problem = anfahrt.bike_problem(records, start, planned_dep, rain_prob) if records else None
    if not problem or problem["kind"] == "unbekannt":
        return bike[0], "Rad", bike[1]
    try:
        sess = anfahrt._session(session)
        was, anfahrt.logger.disabled = anfahrt.logger.disabled, True
        try:
            pos = anfahrt.resolve(sess, station, {"places": [], "home": home})
        finally:
            anfahrt.logger.disabled = was
        if pos is not None:
            walk, guessed = walk_to_station(sess, home, pos, planned_dep - timedelta(minutes=buffer), tz)
            if walk <= WALK_LONG:
                return walk, "zu Fuß", guessed
            bus, guessed = reise.walk_minutes(station, home, planned_dep - timedelta(minutes=buffer), tz, now, sess)
            return bus, "ÖPNV", guessed
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.info("Geschenkte Minuten: Fußweg nicht berechenbar (%s)", exc)
    return bike[0], "Rad", bike[1]


def hint(train, planned_dt, walk_min, now, buffer=BUFFER_MIN, how="Rad"):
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
    actual = planned_dt + timedelta(minutes=delay)
    if now + timedelta(minutes=walk_min + MARGIN_MIN) > actual:
        return None   # auch mit „Los jetzt“ wäre der Zug nicht mehr sicher zu schaffen: gar kein grüner Hinweis
    return {"go": go, "was": was, "gift": gift, "now": now >= go, "how": how}


def text(h):
    """Zeile für die Zugkarte: „Los erst 7:57 statt 7:43“ bzw. „Los jetzt · sonst 7:43“ (nie als Zähler)."""
    how = f" · {h['how']}" if h.get("how") and h["how"] != "Rad" else ""   # Rad ist der Regelfall, nur Abweichungen nennen
    if h["now"]:
        return f"Los jetzt · sonst {hm(h['was'])}{how}"
    return f"Los erst {hm(h['go'])} statt {hm(h['was'])}{how}"


def boundaries(h):
    """Ab dieser Zeit ist der Hinweis überholt (für den Bild-Cache)."""
    return [h["go"]] if h and not h["now"] else []
