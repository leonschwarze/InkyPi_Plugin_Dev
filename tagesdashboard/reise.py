"""
Zugfahrten aus dem Kalender (seit 1.79): Der DB Navigator exportiert eine Reise als Kalendertermin.
Das Dashboard erkennt solche Termine, rechnet aus, ab wann die Zugkarte erscheinen soll, und zeigt
dann den Live-Status genau dieser Fahrt (bahn.py) – ohne dass man etwas in den Einstellungen ändert.

Aufbau eines Navigator-Termins (so exportiert, Beispiel mit erfundenen Zeiten):
  Titel          Köln Hbf ➞ Bruxelles Midi
  Ort            Köln Hbf
  Beschreibung   Köln Hbf ➞ Bruxelles Midi
                 11.12.2026
                 2. Klasse

                 ICE 316
                 Nach Bruxelles Midi
                 Ab 9:43 Köln Hbf, Gleis 5 D-G
                 An 11:35 Bruxelles Midi, Gleis 7
                 Dauer: 1h 52min …
Zweites Format (seit 1.85, Regionalzüge, z. B. aus der Verbindungsauskunft geteilt):
  Titel          RB48 nach Köln
  Ort            Bonn Hbf
  Beschreibung   Geplant: 11.12.2026, 08:54 bis 09:22, MEZ
                 Zug: RB48
                 Abfahrt: Bonn Hbf um 11.12.2026, 08:54
                 Ankunft: Köln Hbf um 11.12.2026, 09:22
  Hier steht das Datum in den Zeilen selbst; erkannt wird „Zug: …“ mit „Abfahrt: … um Datum, Zeit“ darunter.

Erkannt wird ein Abschnitt (erstes Format) an drei Dingen: eine Zeile mit Gattung und Nummer („ICE 316“, „RE 5“),
darunter „Ab <Zeit> <Bahnhof>“ (und meist „An <Zeit> <Bahnhof>“). Gebraucht wird nur der **erste
Abschnitt**: Das Display hängt zu Hause, gezeigt wird also der Zug, den man als Erstes nimmt. Wie der
Export mehrere Abschnitte (Umstiege) schreibt, ist nicht an einem echten Termin geprüft; die Suche
nimmt ohnehin nur den ersten Block.

Fenster: Beginn = Abfahrt − Weg zum Bahnhof − Puffer − Vorlauf, Ende = Abfahrt + Nachlauf.
Der Weg kommt aus der ÖPNV-Auskunft (Transitous, wie die Anfahrt in anfahrt.py), ersatzweise aus der
Luftlinie. Je weiter der Abfahrtsbahnhof von zu Hause, desto früher erscheint die Karte.

Datenschutz: Die Beschreibung wird nur hier gelesen; weder sie noch Titel oder Bahnhof kommen ins Log
(InkyPis Log ist im Heimnetz ohne Anmeldung abrufbar) – das Log nennt nur Zugnummer und Uhrzeit.
"""

import logging
import math
import re
import time as _time
from datetime import datetime, timedelta

try:
    from . import anfahrt
except ImportError:  # Tests importieren die Module ohne Paket
    import anfahrt

logger = logging.getLogger(__name__)

# Pfeile in Titeln: ➞ (Navigator), →, ->, >, – zwischen zwei Bahnhöfen
MAX_TEXT = 4000   # Beschreibungen kommen auch aus Einladungen anderer: Länge begrenzen (Regex-Laufzeit wächst quadratisch)
MAX_LINE = 300
ARROW = re.compile(r"\s*(?:➞|➔|→|⇒|->|=>|>)\s*")
# Zeile mit Gattung und Nummer: „ICE 316“, „RE 5“, „RB48“, „S 23“; danach höchstens Zusätze
LEG_LINE = re.compile(r"^\s*(?P<cat>[A-Za-zÄÖÜäöü]{1,5})\s?(?P<num>\d{1,5})\b(?P<rest>[^\d].*)?$")
STOP_LINE = re.compile(r"^\s*(?P<kind>Ab|An)\s+(?P<h>\d{1,2})[:.](?P<m>\d{2})\s+(?P<name>.+?)\s*$", re.I)
PLATFORM = re.compile(r",\s*Gleis\s*(?P<p>[^,]+?)\s*$", re.I)
TO_LINE = re.compile(r"^\s*Nach\s+(?P<name>.+?)\s*$", re.I)
# Wörter, die wie Gattung + Zahl aussehen, aber keine Züge sind („2. Klasse“ hat einen Punkt, „Wagen 12“ nicht)
# Zweites Format: „Zug: RB48“, „Abfahrt: Bonn Hbf um 11.12.2026, 08:54“, „Ankunft: Köln Hbf um 11.12.2026, 09:22“
LABEL_TRAIN = re.compile(r"^\s*Zug\s*:\s*(?P<cat>[A-Za-zÄÖÜäöü]{1,5})\s?(?P<num>\d{1,5})\b", re.I)
LABEL_STOP = re.compile(r"^\s*(?P<kind>Abfahrt|Ankunft)\s*:\s*(?P<name>.+?)\s+um\s+(?P<d>\d{1,2})\.(?P<mo>\d{1,2})\.(?P<y>\d{4})"
                        r"\s*,?\s*(?P<h>\d{1,2})[:.](?P<m>\d{2})(?P<rest>.*)$", re.I)
NOT_A_TRAIN = {"WAGEN", "GLEIS", "PLATZ", "SITZ", "KLASSE", "TAG", "UHR", "SEITE", "BAHNSTEIG"}

DEFAULTS = {"lead": 30, "buffer": 5, "after": 15}
FALLBACK_MIN = 60     # Weg zum Bahnhof, wenn weder Auskunft noch Standort da sind
WEG_TTL = 6 * 3600    # Wegzeit je Bahnhof so lange merken (die Auskunft wird nicht jede Runde befragt)
_WEG = {}             # (Bahnhof, Standort) -> (gültig bis, Minuten, geschätzt?)
_STORE = {"trips": [], "key": None}  # zuletzt erkannte Fahrten samt Fenster (siehe update/active)


def hm(dt):
    return f"{dt.hour}:{dt.minute:02d}"


def read_config(opt, flag):
    """Einstellungen der Kalender-Zugfahrten. None, wenn ausgeschaltet."""
    if not flag("reiseEnabled"):
        return None

    def num(key, default):
        text = str(opt(key) or "").strip()
        return int(text) if text.isdigit() else default
    return {"lead": min(num("reiseLead", DEFAULTS["lead"]), 240),
            "buffer": min(num("reiseBuffer", DEFAULTS["buffer"]), 60),
            "after": DEFAULTS["after"], "route": flag("trainRoute")}


# ----------------------------------------------------------------------
# Erkennen
# ----------------------------------------------------------------------
def _at(day, h, m, not_before=None):
    """Uhrzeit am Tag `day` (aware); liegt sie vor `not_before` (Fahrt über Mitternacht), einen Tag später."""
    dt = day.replace(hour=int(h), minute=int(m), second=0, microsecond=0)
    if not_before is not None and dt < not_before - timedelta(minutes=1):
        dt += timedelta(days=1)
    return dt


def parse(event):
    """Zugtermin -> erster Abschnitt als Dict, sonst None. Zwei Formate (siehe Kopf der Datei): Navigator-Export
    („ICE 316“ / „Ab 9:43 …“) und das Format mit „Zug:“, „Abfahrt:“, „Ankunft:“ (seit 1.85)."""
    return _parse_navigator(event) or _parse_labeled(event)


def _parse_labeled(event):
    """Format „Zug: RB48 / Abfahrt: Bonn Hbf um 11.12.2026, 08:54 / Ankunft: Köln Hbf um …“; nur der erste Zug."""
    text = str(event.get("description") or "")
    if not text or event.get("all_day"):
        return None
    lines = [ln.strip()[:MAX_LINE] for ln in text[:MAX_TEXT].replace("\r", "").split("\n")]
    start = None
    for i, line in enumerate(lines):
        m = LABEL_TRAIN.match(line)
        if m and m.group("cat").upper() not in NOT_A_TRAIN:
            start = (i, m)
            break
    if start is None:
        return None
    i, m = start
    stops = {}
    for nxt in lines[i + 1:]:
        if LABEL_TRAIN.match(nxt):  # nächster Zug (Umstieg) – zählt nicht mehr
            break
        st = LABEL_STOP.match(nxt)
        if st and st.group("kind").capitalize() not in stops:
            stops[st.group("kind").capitalize()] = st
    if "Abfahrt" not in stops:
        return None
    tz = event["start"].tzinfo

    def when(st):
        return datetime(int(st.group("y")), int(st.group("mo")), int(st.group("d")), int(st.group("h")), int(st.group("m")),
                        tzinfo=tz)

    def where(st):
        name, platform = st.group("name"), ""
        pm = re.search(r"Gleis\s*(?P<p>[^,]+?)\s*$", st.group("rest") or "", re.I)
        if pm:
            platform = pm.group("p").strip()
        return name.strip(), platform
    try:
        dep = when(stops["Abfahrt"])
        arr = when(stops["Ankunft"]) if "Ankunft" in stops else None
    except ValueError:  # unmögliches Datum
        return None
    if abs((dep - event["start"]).total_seconds()) > 12 * 3600:
        return None
    if arr is not None and arr < dep:
        arr += timedelta(days=1)
    station, platform = where(stops["Abfahrt"])
    target, arr_platform = where(stops["Ankunft"]) if "Ankunft" in stops else ("", "")
    cat, num = m.group("cat").upper(), m.group("num")
    return {"cat": cat, "num": num, "label": f"{cat} {num}", "station": station, "target": target,
            "dep": dep, "arr": arr, "platform": platform, "arr_platform": arr_platform}


def _parse_navigator(event):
    """Navigator-Termin -> erster Abschnitt als Dict, sonst None.

    {"cat": "ICE", "num": "316", "label": "ICE 316", "station": "Köln Hbf", "target": "Bruxelles Midi",
     "dep": datetime, "arr": datetime | None, "platform": "5 D-G", "arr_platform": "7"}
    Ohne Zugzeile oder ohne „Ab …“ ist es kein Navigator-Termin (z. B. „Nachtzug nach Wien“ von Hand)."""
    text = str(event.get("description") or "")
    if not text or event.get("all_day"):
        return None
    lines = [ln.strip()[:MAX_LINE] for ln in text[:MAX_TEXT].replace("\r", "").split("\n")]
    leg = None
    for i, line in enumerate(lines):
        m = LEG_LINE.match(line)
        if not m or m.group("cat").upper() in NOT_A_TRAIN:
            continue
        # Die Zugzeile steht über „Nach …“/„Ab …“; ohne „Ab …“ in den nächsten Zeilen ist es etwas anderes
        stops = {}
        target = ""
        for nxt in lines[i + 1:i + 6]:
            to = TO_LINE.match(nxt)
            st = STOP_LINE.match(nxt)
            if to and not target:
                target = to.group("name")
            elif st:
                kind = st.group("kind").capitalize()
                if kind in stops:
                    break
                name, platform = st.group("name"), ""
                pm = PLATFORM.search(name)
                if pm:
                    name, platform = name[:pm.start()].strip(), pm.group("p").strip()
                stops[kind] = (int(st.group("h")), int(st.group("m")), name, platform)
        if "Ab" not in stops:
            continue
        leg = (m.group("cat").upper(), m.group("num"), target, stops)
        break
    if leg is None:
        return None
    cat, num, target, stops = leg
    h, mi, station, platform = stops["Ab"]
    day = event["start"]
    dep = _at(day, h, mi)
    # Der Termin beginnt mit der Abfahrt; weicht die Zeit mehr als einen Tag ab, stimmt etwas nicht
    if abs((dep - event["start"]).total_seconds()) > 12 * 3600:
        return None
    arr, arr_platform = None, ""
    if "An" in stops:
        ah, am, aname, arr_platform = stops["An"]
        arr = _at(dep, ah, am, not_before=dep)
        target = target or aname
    return {"cat": cat, "num": num, "label": f"{cat} {num}", "station": station, "target": target,
            "dep": dep, "arr": arr, "platform": platform, "arr_platform": arr_platform}


def first_on(events, day):
    """Erste Zugfahrt am Kalendertag `day` (date) oder None. Ohne Netz und ohne Fenster – für den Chip im Nachtbild
    und in der Wochenvorschau (seit 1.81); dort zählt nur der erste Zug des Tages."""
    best = None
    for ev in events or []:
        trip = parse(ev)
        if trip and trip["dep"].date() == day and (best is None or trip["dep"] < best["dep"]):
            best = dict(trip, event=ev)  # event: der Rohtermin, damit die Terminzeile ausgeblendet werden kann
    return best


def departures_after(events, day, now):
    """Abfahrten der Kalenderfahrten am Tag `day`, die nach `now` liegen (sortiert). Ohne Netz. Das Urlaubsbild
    wartet damit, bis der Zug abgefahren ist (seit 1.108)."""
    deps = []
    for ev in events or []:
        trip = parse(ev)
        if trip and trip["dep"].date() == day and trip["dep"] > now:
            deps.append(trip["dep"])
    return sorted(deps)


# ----------------------------------------------------------------------
# Weg zum Bahnhof und Fenster
# ----------------------------------------------------------------------
def estimate(a, b):
    """Weg zum Bahnhof aus der Luftlinie, wenn die Auskunft nicht antwortet: ein Umweg von 30 %, im Schnitt
    45 km/h (Bus/Bahn mit Warten) plus 15 min bis zur Haltestelle und zum Gleis. Bonn–Köln: etwa 58 min.
    (anfahrt.estimate rechnet mit 14 km/h für Stadtbusse – für den Weg nach Köln viel zu lang.)"""
    return math.ceil(anfahrt.distance_km(a, b) * 1.3 / 45 * 60) + 15


def walk_minutes(station, home, arrive, tz, now, session=None):
    """(Minuten, geschätzt?) von zu Hause zum Bahnhof, Ankunft spätestens `arrive`.
    Zuerst die ÖPNV-Auskunft (anfahrt.transit: späteste Verbindung, die rechtzeitig ankommt), sonst
    Luftlinie, sonst ein fester Wert. Je Bahnhof und Standort 6 Stunden gemerkt."""
    if not home or home[0] is None or home[1] is None:
        return FALLBACK_MIN, True
    key = (station.lower(), round(home[0], 3), round(home[1], 3))
    hit = _WEG.get(key)
    if hit and hit[0] > _time.time():
        return hit[1], hit[2]
    minutes, guessed = FALLBACK_MIN, True
    try:
        sess = anfahrt._session(session)
        # anfahrt.resolve schreibt bei Misserfolg den gesuchten Ort ins Log; hier wäre das der Bahnhof einer
        # Reise (InkyPis Log ist im Heimnetz ohne Anmeldung abrufbar) – deshalb für diesen einen Aufruf stumm
        was, anfahrt.logger.disabled = anfahrt.logger.disabled, True
        try:
            pos = anfahrt.resolve(sess, station, {"places": [], "home": home})
        finally:
            anfahrt.logger.disabled = was
        if pos is not None:
            guessed_min = estimate(home, pos)
            minutes, guessed = guessed_min, True
            try:
                best = anfahrt.transit(sess, home, pos, arrive, tz, now)
            except Exception as exc:  # Auskunft aus: Luftlinie genügt für ein Fenster
                logger.info("Reise: ÖPNV-Auskunft nicht erreichbar (%s) – Weg aus der Luftlinie geschätzt", exc)
                best = None
            if best:
                asked = max(1, math.ceil((arrive - best["depart"]).total_seconds() / 60))
                if anfahrt.plausible(asked, home, pos):
                    minutes, guessed = asked, False
                else:  # z. B. Wartezeit oder falscher Treffer: lieber die Luftlinie als ein Weg von Stunden
                    logger.info("Reise: ÖPNV-Auskunft %d min für %.0f km Luftlinie unglaubwürdig – Schätzung",
                                asked, anfahrt.distance_km(home, pos))
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.info("Reise: Weg zum Bahnhof nicht berechenbar (%s)", exc)
    _WEG[key] = (_time.time() + (WEG_TTL if not guessed else 900), minutes, guessed)
    return minutes, guessed


def window(trip, minutes, cfg):
    """(Beginn, Ende) der Zugkarte. Beginn = Abfahrt − Weg − Puffer − Vorlauf, Ende = Abfahrt + Nachlauf."""
    start = trip["dep"] - timedelta(minutes=minutes + cfg["buffer"] + cfg["lead"])
    return start, trip["dep"] + timedelta(minutes=cfg["after"])


def update(events, now, tz, home, cfg, session=None):
    """Fahrten aus den Terminen lesen, Fenster berechnen und für die nächsten Runden merken.
    Gemerkt wird, weil die Cache-Entscheidung am Anfang eines Laufs fällt, bevor der Kalender geladen ist."""
    found = []
    for ev in events or []:
        trip = parse(ev)
        if trip is None or trip["dep"] + timedelta(minutes=cfg["after"]) < now:
            continue
        if trip["dep"] - now > timedelta(days=2):
            continue
        minutes, guessed = walk_minutes(trip["station"], home, trip["dep"] - timedelta(minutes=cfg["buffer"]),
                                        tz, now, session)
        start, end = window(trip, minutes, cfg)
        found.append(dict(trip, walk=minutes, guessed=guessed, start=start, end=end))
    found.sort(key=lambda t: t["dep"])
    _STORE.update(trips=found, key=now.isoformat())
    for t in found:
        logger.info("Reise: %s um %s – Karte ab %s (Weg %d min%s)", t["label"], hm(t["dep"]), hm(t["start"]),
                    t["walk"], ", geschätzt" if t["guessed"] else "")
    return found


def forget():
    _STORE.update(trips=[], key=None)


def active(now):
    """Die Fahrt, deren Fenster jetzt offen ist (bei mehreren die mit der früheren Abfahrt), sonst None."""
    for t in _STORE["trips"]:
        if t["start"] <= now <= t["end"]:
            return t
    return None


def next_start(now):
    """Beginn des nächsten Fensters nach `now` (für den Bild-Cache) oder None."""
    starts = [t["start"] for t in _STORE["trips"] if t["start"] > now]
    return min(starts) if starts else None


def bahn_config(trip, cfg):
    """Die Fahrt als Einstellung für bahn.load. `dep_dt` trägt das Datum (die feste Zugeinstellung kennt
    nur eine Uhrzeit für heute); `soft_target`: Liegt der Ausstieg im Ausland und kennt die Bahn-Auskunft ihn
    nicht, ist das kein Ausfall der Quelle (keine Statusanzeige)."""
    return {"station": trip["station"], "cat": trip["cat"], "num": trip["num"], "label": trip["label"],
            "dep": trip["dep"].time().replace(tzinfo=None), "dep_dt": trip["dep"], "start": None, "end": None,
            "days": [], "target": trip["target"], "alerts": True, "route": cfg.get("route", True),
            "soft_target": True}
