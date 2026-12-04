"""Seite „Abfahrt“ (intern „weiter“, seit 1.64, Taste C kurz): wann es für mich wohin weitergeht und wie ich von zu Hause zu
2–3 festen Haltestellen komme.

Teil 1 „Wann es weitergeht“: die nächsten Termine mit Ort und der Aufbruchzeit aus der Anfahrt (anfahrt.plan liefert
dafür `legs`). Teil 2 „Nach <Haltestelle>“: Verbindungen von zu Hause (Wetter-Ort) **zu** den Haltestellen, ab jetzt
(Transitous, arriveBy=false). Die Haltestelle ist also das Ziel, nicht der Abfahrtsort.

Nie ein Netzfehler bis ins Bild: Fällt eine Abfrage aus, steht die Karte mit „nicht abrufbar“ da.
"""
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import requests

try:
    from . import anfahrt, status
except ImportError:  # Tests importieren die Module ohne Paket
    import anfahrt
    import status

logger = logging.getLogger(__name__)

NAME = "Weiter"
MAX_STOPS = 3
LETTERS = "ABCD"   # Buchstaben der Haltestellen auf der Karte (so viele zeigt kartenausschnitt.build höchstens)
PER_STOP = 2   # Verbindungen je Haltestelle (seit 1.66 zwei: die Karte links daneben braucht den Platz)
DEFAULT_STOPS = "Bonn Hbf, Juridicum Bonn, Poppelsdorfer Platz"
BUS_MODES = {"BUS", "COACH"}
TRAM_MODES = {"TRAM", "SUBWAY", "METRO", "FUNICULAR", "CABLE_CAR", "SUBURBAN"}
SAMPLE = ""   # nur dev/render.py setzt hier „Beispieldaten: …“ (gelbe Fußzeile); sonst leer


def parse_stops(text):
    """'Bonn Hbf, Juridicum Bonn = Juridicum, Bonn' -> [(Anzeigename, Suchtext)], höchstens MAX_STOPS.
    Getrennt wird bei Komma, Semikolon oder Zeilenumbruch; „Name = Suchtext“ gilt für schwer zu findende Orte
    (dann ohne Komma im Suchtext, sonst zerfällt er – Koordinaten „lat; lon“ gehen)."""
    out = []
    for part in str(text or "").replace("\n", ",").replace(";", ",").split(","):
        name, sep, query = part.partition("=")
        name, query = name.strip(), query.strip()
        if name:
            out.append((name, query if sep and query else name))
    return out[:MAX_STOPS]


def _chip(leg):
    short = str(leg.get("routeShortName") or leg.get("displayName") or "").strip()
    return short or anfahrt.line_name(leg)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _walk_minutes(it, dep, start):
    """Fußweg bis zur Haltestelle in Minuten: Summe der Fußabschnitte vor der ersten Fahrt (MOTIS: `duration` in Sekunden),
    sonst der Abstand von Aufbruch zu Abfahrt."""
    secs = 0
    for leg in it.get("legs") or []:
        if leg.get("mode") in anfahrt.TRANSIT_MODES:
            break
        if leg.get("mode") == "WALK" and _num(leg.get("duration")):
            secs += leg["duration"]
    if secs <= 0:
        secs = max(0, (dep - start).total_seconds())
    return max(1, round(secs / 60)) if secs > 0 else 0


def departures(session, home, pos, now, tz):
    """Die nächsten Verbindungen von `home` nach `pos`, ab `now`: [{start, los, dep, arr, chip, kind, veh, stop, pos, walk_min,
    chg, delay, rt, walk}]. `dep` ist die Abfahrt an der Haltestelle, `los` der Aufbruch von zu Hause (dep − Fußweg)."""
    params = {"fromPlace": anfahrt._key(home), "toPlace": anfahrt._key(pos), "time": anfahrt._utc(now),
              "arriveBy": "false", "directModes": "WALK", "maxDirectTime": 1800, "numItineraries": 5,
              "detailedLegs": "false"}
    data = anfahrt._plan(session, params)
    out = []
    for it in data.get("itineraries") or []:
        try:
            start, end = anfahrt._ts(it["startTime"], tz), anfahrt._ts(it["endTime"], tz)
        except (KeyError, ValueError):
            continue
        rides = [leg for leg in it.get("legs") or [] if leg.get("mode") in anfahrt.TRANSIT_MODES]
        if not rides or start < now - timedelta(minutes=1):
            continue
        first = rides[0]
        if first.get("cancelled"):
            continue
        try:
            dep = anfahrt._ts(first["startTime"], tz)
            plan_dep = anfahrt._ts(first.get("scheduledStartTime") or first["startTime"], tz)
        except (KeyError, ValueError):
            continue
        walk_min = _walk_minutes(it, dep, start)
        frm = first.get("from") or {}
        mode = first.get("mode")
        out.append({"start": start, "los": dep - timedelta(minutes=walk_min), "dep": dep, "arr": end, "chip": _chip(first),
                    "stop": anfahrt._short_stop(frm.get("name")), "walk_min": walk_min,
                    "pos": (frm["lat"], frm["lon"]) if _num(frm.get("lat")) and _num(frm.get("lon")) else None,
                    "kind": "bus" if mode in BUS_MODES else "bahn",
                    "veh": "bus" if mode in BUS_MODES else ("tram" if mode in TRAM_MODES else "zug"),
                    "chg": int(it.get("transfers") or 0), "rt": bool(first.get("realTime")),
                    "delay": round((dep - plan_dep).total_seconds() / 60), "walk": False})
    out.sort(key=lambda o: o["start"])
    if not out:  # nichts fährt: ist es ein kurzer Fußweg?
        for it in data.get("direct") or []:
            if it.get("duration") is not None:
                out.append({"start": now, "los": now, "dep": now, "arr": now + timedelta(seconds=int(it["duration"])),
                            "chip": "zu Fuß", "stop": "", "pos": None, "walk_min": 0, "kind": "rad", "veh": "walk", "chg": 0,
                            "rt": False, "delay": 0, "walk": True})
                break
    return out[:PER_STOP]


def _stop_card(session, name, query, home, cfg, now, tz):
    """Eine Karte: Haltestelle suchen, Verbindungen holen. Ein Fehler betrifft nur diese Karte."""
    card = {"name": name, "deps": [], "error": None}
    try:
        pos = anfahrt.resolve(session, query, cfg)
        if not pos:
            card["error"] = "nicht gefunden"
        else:
            card["deps"] = [_fmt(d) for d in departures(session, home, pos, now, tz)]
            last = None
            for d in card["deps"]:  # Einstiegshaltestelle nur zeigen, wenn sie sich ändert (sonst steht sie einmal oben)
                d["show_stop"], last = d["stop"] != last, d["stop"]
            if not card["deps"]:
                card["error"] = "keine Verbindung"
            status.ok(NAME)
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.warning("Weiter: %s nicht abrufbar (%s)", name, exc)
        status.fail(NAME, f"{name}: {exc}")
        card["error"] = "nicht abrufbar"
    return card


def stop_cards(stops, home, now, tz, session=None):
    """Karten für die Haltestellen. Ein Fehler betrifft nur seine Karte.

    Seit 1.71 werden alle Haltestellen gleichzeitig abgefragt (statt nacheinander): Die Wartezeit auf das Netz
    ist dann die der langsamsten Haltestelle, nicht die Summe. Die Reihenfolge der Karten bleibt gleich.
    Jeder Abruf bekommt seine eigene Sitzung (requests.Session ist nicht für gleichzeitige Nutzung gedacht)."""
    if not stops or not home:
        return []
    status.use(NAME)
    cfg = {"places": [], "home": home}
    if len(stops) == 1:
        return [_stop_card(anfahrt._session(session), stops[0][0], stops[0][1], home, cfg, now, tz)]
    with ThreadPoolExecutor(max_workers=len(stops)) as pool:
        futures = [pool.submit(_stop_card, anfahrt._session(None), name, query, home, dict(cfg), now, tz)
                   for name, query in stops]
        return [f.result() for f in futures]  # in der Reihenfolge der Haltestellen


def _fmt(d):
    delay = d["delay"] if d["rt"] and d["delay"] > 0 else 0
    return {"dep": anfahrt.hm(d["dep"]), "los": anfahrt.hm(d["los"]), "arr": anfahrt.hm(d["arr"]), "chip": d["chip"],
            "kind": d["kind"], "veh": d["veh"], "stop": d["stop"], "pos": d["pos"], "walk_min": d["walk_min"],
            "chg": d["chg"], "delay": delay, "walk": d["walk"]}


def map_stops(cards):
    """Einstiegshaltestellen für den Kartenausschnitt: je Haltestelle (Name + Lage) einmal, mit Fußweg und Buchstabe (A, B, C …):
    [{name, lat, lon, walk_min, letter}]. Setzt den Buchstaben auch in jede Verbindung (`d["letter"]`), damit Karte und Verbindungskarte
    dieselbe Haltestelle meinen – auch wenn zwei Haltestellen gleich heißen. Mehr als LETTERS Haltestellen: der Rest bleibt ohne Buchstaben."""
    out, seen = [], {}
    for card in cards or []:
        for d in card.get("deps") or []:
            d["letter"] = None
            if not d.get("pos") or not d.get("stop"):
                continue
            key = (d["stop"], round(d["pos"][0], 4), round(d["pos"][1], 4))
            if key not in seen and len(out) < len(LETTERS):
                seen[key] = LETTERS[len(out)]
                out.append({"name": d["stop"], "lat": d["pos"][0], "lon": d["pos"][1], "walk_min": d["walk_min"], "letter": seen[key]})
            d["letter"] = seen.get(key)
    return out


def steps(legs, now, tz, limit=3):
    """Teil 1 aus anfahrt.plan(...)["legs"]: nächste Wege mit Aufbruchzeit."""
    out = []
    today = now.date()
    for leg in sorted(legs or [], key=lambda x: x["depart"]):
        if leg["arrive"] < now:
            continue
        ev = leg["ev"]
        start = ev["start"].astimezone(tz)
        when = anfahrt.hm(start) if start.date() == today else (
            "morgen " + anfahrt.hm(start) if start.date() == today + timedelta(days=1)
            else f"{('Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So')[start.weekday()]} {anfahrt.hm(start)}")
        how = leg["how"]
        out.append({"go": ("ca. " if leg.get("approx") else "") + anfahrt.hm(leg["depart"]), "title": ev.get("title") or "",
                    "when": when, "place": str(ev.get("location") or "").split(",")[0].strip(), "how": how,
                    "kind": "rad" if how == "Rad" else ("bus" if how.startswith("Bus") else "bahn"),
                    "veh": "rad" if how == "Rad" else ("bus" if how.startswith("Bus") else "zug"),
                    "word": leg.get("word", "Los")})
        if len(out) >= limit:
            break
    return out
