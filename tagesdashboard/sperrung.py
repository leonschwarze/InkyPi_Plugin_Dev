"""
Sperrungen auf dem Weg des Zuges, schon am Vorabend (seit 1.93).

Anlass: Im Januar 2027 ist der Kölner Hbf zehn Tage gesperrt. Solche Sperrungen stehen oft lange vorher als
„Vorankündigung“ im Feed der Verbundauskunft oder als Meldung der Bahn selbst – beides filtert strecke.py für die
Zugkarte absichtlich weg (Vorankündigungen gelten noch nicht, Bahn-Meldungen zeigt der Störungsmonitor schon).
Dieses Modul liest denselben Feed noch einmal, aber nur nach Sperrungen, und zwar mit strengen Filtern:

  1. Pendeltag: Geprüft wird nur ein Zug, den das Dashboard ohnehin zeigt – der feste Pendelzug an einem seiner
     Wochentage oder eine Zugfahrt aus dem Kalender (reise.py). Beide werden gleich behandelt.
  2. Zeit: Die Meldung gilt irgendwann in [Abfahrt − 1 h, Ankunft + 30 min].
  3. Ort: Ein BAHNHOF auf dem Weg des Zuges wird genannt (Laufweg aus IRIS, sonst die Rheinstrecke). Eine bloße Stadt
     („Köln“) genügt nicht – strenger als strecke.py.
  4. Art: Sperrung, Vollsperrung, Haltausfall, Umleitung oder Ersatzverkehr. Aufzug, Rolltreppe, Bahnsteigdach,
     einzelne Gleise und Reinigung zählen nicht.
  5. Verkehr: Nicht nur S-Bahn (reine S-Bahn-Meldungen betreffen den Regionalzug nicht).
  6. Quellen: Auch „Vorankündigung“ und Meldungen der Bahn (DBProd) werden hier ausgewertet.
  7. Doppelte Meldungen derselben Sperrung werden zusammengelegt.
  8. Jede Entscheidung steht im Journal („Sperrung gezeigt, weil …“ / „Sperrung verworfen, weil …“; mit
     `journalctl … | grep Sperrung` zu lesen, je Meldung und Grund nur einmal).

Rückfall: Die Einstellung „Bekannte Sperrung“ (Bahnhof; von – bis) wird wie eine Meldung durch dieselben Filter
geschickt – für den Fall, dass die Sperrung nie im Feed erscheint.

Anzeige: ab 18 Uhr am Vorabend bis zur Abfahrt zeigt das Dashboard die Plan-B-Karte mit dem Titel „Vorabend: Köln Hbf
gesperrt“; am Morgen heißt sie „Köln Hbf gesperrt“. Im Nachtbild steht ein Hinweis. Die Verbindungen kommen aus
planb.py; Verbindungen, die über den gesperrten Bahnhof führen, werden dort aussortiert.

Datenschutz: Das Journal nennt nur Meldungs-Nummern, Titel öffentlicher Meldungen und Bahnhöfe der Strecke – keine
Adressen, keine Termintitel.
"""

import json
import logging
import os
import re
import tempfile
import time as _time
from datetime import datetime, time, timedelta, timezone

import requests

try:
    from . import bahn, reise, status, strecke
except ImportError:  # Tests importieren die Module ohne Paket
    import bahn
    import reise
    import status
    import strecke

logger = logging.getLogger(__name__)

NAME = "Sperrung"            # Name in der Statusanzeige
CACHE_SECONDS = 1800         # Sperrungen sind lange vorher bekannt: halbe Stunde reicht (der Feed ist 3–4 MB groß)
NOTICE_HOUR = 18             # Vorabend-Hinweis ab dieser Uhrzeit
LEAD = timedelta(hours=1)    # Meldung zählt, wenn sie ab einer Stunde vor der Abfahrt …
TAIL = timedelta(minutes=30)  # … bis eine halbe Stunde nach der Ankunft gilt
AFTER_DEP = timedelta(minutes=5)  # nach der Abfahrt endet der Hinweis (dann gilt Plan B wie immer)
DEFAULT_TRIP = timedelta(minutes=90)  # Fahrzeit, wenn die Ankunft unbekannt ist
PREVIEW_MIN = 90             # Verbindungen werden ab so vielen Minuten vor der Abfahrt gesucht (nie vor „jetzt“)

# Rheinstrecke als Rückfall, wenn IRIS den Laufweg (für morgen) noch nicht liefert; nur für Fahrten, deren Einstieg
# und Ausstieg beide darin stehen
CORRIDOR = ["Koblenz Hbf", "Andernach", "Brohl", "Sinzig", "Remagen", "Bonn-Bad Godesberg", "Bonn Hbf", "Köln Hbf",
            "Köln Messe/Deutz", "Köln-Mülheim", "Leverkusen Mitte", "Düsseldorf Hbf"]

TYPE = re.compile(r"Vollsperrung|Sperrung|gesperrt|Haltausfall|Halt\s+entf[äa]llt|Ausfall\s+des\s+Halts|Umleitung|"
                  r"umgeleitet|Ersatzverkehr|Schienenersatz|\bSEV\b", re.I)
STRONG = re.compile(r"Vollsperrung|Haltausfall|Halt\s+entf[äa]llt|Umleitung|umgeleitet|Ersatzverkehr|Schienenersatz|"
                    r"\bSEV\b|Hbf\s+(?:ist\s+)?(?:voll\s*)?gesperrt", re.I)
EXCLUDE = re.compile(r"Aufzug|Aufzüge|Fahrstuhl|Rolltreppe|Bahnsteigdach|Reinigung|Gleis(?:e)?\s+\d+|Bahnsteig\s+\d+|"
                     r"Fahrkartenautomat|WC|Toilette|Parkplatz|Parkhaus|Zugang", re.I)
REGIONAL = re.compile(r"\bRE\s?\d|\bRB\s?\d|Regional|Fernverkehr|\bICE\b|\bIC\b|Zugverkehr|alle\s+Züge", re.I)

_cache = {"at": None, "msgs": None}
_logged = set()              # (Meldungs-Nummer, Entscheidung): jede Entscheidung nur einmal ins Journal
_ROUTES = {}                 # (Einstieg, Linie, Abfahrt) -> (Laufweg, Ausstieg-Position) oder None


# ----------------------------------------------------------------------
# Abruf (der ganze Feed, nur Sperrungen bleiben übrig)
# ----------------------------------------------------------------------
def select(data):
    """Aus der Antwort der Auskunft alle Meldungen, in denen Sperr-Wörter vorkommen – ohne Rücksicht auf Linie,
    Anbieter und „Vorankündigung“ (das entscheidet erst `evaluate`)."""
    out = []
    for info in ((data or {}).get("infos") or {}).get("current") or []:
        if not isinstance(info, dict):
            continue
        m = strecke.slim(info)
        if TYPE.search(f"{m['title']} {strecke.norm(m['text'])}"):
            out.append(m)
    return out


def fetch(session=None, lines=()):
    """Sperr-Meldungen aus dem Feed, 30 Minuten im Speicher. None, wenn die Auskunft nicht antwortet.
    lines: Linienschlüssel, für die strecke.py denselben Feed gleich mit auswertet (seit 1.109)."""
    status.use(NAME)
    with strecke.FEED_LOCK:
        if _cache["at"] is not None and _time.monotonic() - _cache["at"] < CACHE_SECONDS:
            return _cache["msgs"]
        msgs = None
        try:
            r = (session or requests.Session()).get(strecke.URL, params=strecke.PARAMS, headers=strecke.HEADERS,
                                                    timeout=strecke.TIMEOUT)
            if r.status_code == 200:
                data = r.json()
                msgs = select(data)
                strecke.remember(data, lines)
                logger.info("Sperrung: %d Meldungen mit Sperr-Wörtern im Feed (%d kB)", len(msgs), len(r.content) // 1024)
                status.ok(NAME)
            else:
                logger.warning("Sperrung: VRR-Auskunft antwortet mit HTTP %s", r.status_code)
                status.fail(NAME, f"HTTP {r.status_code}")
        except (requests.RequestException, ValueError) as exc:
            logger.warning("Sperrung: VRR-Auskunft nicht erreichbar (%s)", type(exc).__name__)
            status.fail(NAME, type(exc).__name__)
        _cache.update(at=_time.monotonic(), msgs=msgs)
        return msgs


# ----------------------------------------------------------------------
# Eigener Eintrag („Bekannte Sperrung“)
# ----------------------------------------------------------------------
MANUAL = re.compile(
    r"^\s*(?P<name>[^;,|]+?)\s*[;,|]\s*(?P<a>\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2}))(?:\s+(?P<ah>\d{1,2}[:.]\d{2}))?"
    r"\s*(?:–|—|-|bis)\s*(?P<b>\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2}))(?:\s+(?P<bh>\d{1,2}[:.]\d{2}))?\s*$")


def _date(text, hhmm, tz, end):
    d, m, y = text.split(".")
    y = int(y) + (2000 if len(y) == 2 else 0)
    t = bahn.parse_hhmm(hhmm) if hhmm else (time(23, 59) if end else time(0, 0))
    if t is None:
        return None
    try:
        return datetime(y, int(m), int(d), t.hour, t.minute, tzinfo=tz)
    except ValueError:
        return None


def parse_manual(text, tz):
    """Zeilen „Köln Hbf; 8.1.2027 21:00 – 19.1.2027 21:00“ -> Meldungen wie aus dem Feed (Anbieter „manuell“).
    Fehlerhafte Zeilen fallen weg (Log ohne Inhalt)."""
    out = []
    for i, line in enumerate((text or "").splitlines()):
        if not line.strip():
            continue
        m = MANUAL.match(line)
        a = _date(m["a"], m["ah"], tz, False) if m else None
        b = _date(m["b"], m["bh"], tz, True) if m else None
        if not (m and a and b and a < b):
            logger.info("Sperrung: Zeile %d der bekannten Sperrungen nicht lesbar (Form: Bahnhof; von – bis)", i + 1)
            continue
        name = m["name"].strip()
        out.append({"id": f"manuell-{i + 1}", "provider": "manuell", "title": f"Vollsperrung {name}",
                    "text": f"Vollsperrung {name} (selbst eingetragen)", "created": None,
                    "validity": [(a, b)], "lines": []})
    return out


# ----------------------------------------------------------------------
# Laufweg
# ----------------------------------------------------------------------
def corridor_route(cfg):
    """Rheinstrecke als Laufweg, wenn Einstieg und Ausstieg beide darin stehen und der Einstieg davor liegt."""
    try:
        shorts = [strecke.short(n).lower() for n in CORRIDOR]
        a = shorts.index(strecke.short(cfg["station"]).lower())
        b = shorts.index(strecke.short(cfg.get("target") or "").lower())
    except ValueError:
        return None
    if b <= a:
        return None
    route = CORRIDOR[:b + 1] + CORRIDOR[b + 1:b + 2]   # ein Halt hinter dem Ausstieg gibt „hinter dem Ausstieg“ Sinn
    return route, b


def route_for(cfg, dep, session=None):
    """(Laufweg, Position des Ausstiegs) für die Fahrt `cfg` mit Abfahrt `dep`, oder None.

    Zuerst der Laufweg aus dem Sollfahrplan der Bahn (IRIS, reicht etwa einen Tag voraus), sonst die Rheinstrecke."""
    if not cfg.get("target"):
        return None
    key = (cfg["station"], cfg["cat"], cfg["num"], dep.strftime("%y%m%d%H%M"))
    if key in _ROUTES:
        return _ROUTES[key]
    found = None
    try:
        sess = session or requests.Session()
        srcs = bahn.sources()
        eva, _ = bahn.station(sess, srcs, cfg["station"])
        pt = key[3]
        plan = bahn.find_planned(bahn.fetch(sess, srcs, f"plan/{eva}/{pt[:6]}/{pt[6:8]}"), cfg["cat"], cfg["num"], pt)
        if plan:
            found = strecke.route_of(plan, cfg["station"], cfg["target"])
    except Exception as exc:  # Zusatz: ohne Fahrplan gilt der Rückfall
        logger.info("Sperrung: Laufweg aus dem Fahrplan nicht verfügbar (%s)", type(exc).__name__)
    if found is None:
        found = corridor_route(cfg)
    _ROUTES[key] = found
    return found


# ----------------------------------------------------------------------
# Filter
# ----------------------------------------------------------------------
def _say(mid, verdict, reason, title):
    """Eine Entscheidung ins Journal – jede nur einmal (sonst füllt der Fünf-Minuten-Takt das Journal)."""
    key = (mid, verdict, reason)
    if key in _logged:
        return
    _logged.add(key)
    logger.info("Sperrung %s, weil %s: %s [%s]", verdict, reason, (title or "")[:80], mid)


def _overlaps(msg, lo, hi):
    return any((a is None or a <= hi) and (b is None or b >= lo) for a, b in (msg["validity"] or [(None, None)]))


ADJECTIVES = [(re.compile(r"\bKölner\b"), "Köln"), (re.compile(r"\bDüsseldorfer\b"), "Düsseldorf"),
              (re.compile(r"\bBonner\b"), "Bonn"), (re.compile(r"\bLeverkusener\b"), "Leverkusen")]


def _plain(text):
    """Text ohne HTML, mit „Hbf“ statt „Hauptbahnhof“ und „Köln“ statt „Kölner“ (so steht der Bahnhof im Laufweg)."""
    text = strecke.norm(text)
    for pat, name in ADJECTIVES:
        text = pat.sub(name, text)
    return text


def _stations(text, route, target_index):
    """Indizes der Bahnhöfe im Laufweg (bis zum Ausstieg), die `text` nennt; None, wenn nur Städte oder nichts."""
    found = strecke.places(text, route, target_index)
    if not found:
        return None, False
    hits = sorted(i for i in found[0] if i <= target_index)
    return (hits or None), bool(found[1])


def judge(msg, route, target_index, dep, arr):
    """Prüft eine Meldung gegen alle Filter. -> (True, Bahnhöfe, Grund, genau) oder (False, [], Grund, False).

    `genau`: Die Bahnhöfe stehen im Titel (oder in den Sätzen mit dem Sperr-Wort) – dann sind genau sie gesperrt. Sonst
    zählen alle Bahnhöfe im Text, auch solche, an denen Züge nur enden; das ist vorsichtig (mehr Verbindungen fallen
    heraus), aber nie falsch gefährlich."""
    title, body = _plain(msg["title"]), _plain(msg["text"])
    head = f"{title} {body[:200]}"
    if not TYPE.search(f"{title} {body}"):
        return False, [], "keine Sperr-Art", False
    if EXCLUDE.search(title) or (EXCLUDE.search(body[:200]) and not STRONG.search(head)):
        return False, [], "Aufzug, Gleis, Bahnsteig oder Ähnliches statt einer Sperrung", False
    lo, hi = dep - LEAD, (arr or dep + DEFAULT_TRIP) + TAIL
    if not _overlaps(msg, lo, hi):
        return False, [], "gilt nicht zur Fahrtzeit", False
    hits, only_city = _stations(title, route, target_index)
    exact = bool(hits)
    if not hits:
        closing = " ".join(x for x in re.split(r"(?<=[.!?])\s+", body) if TYPE.search(x))
        hits, only_city = _stations(closing, route, target_index) if closing else (None, False)
        exact = bool(hits)
    if not hits:
        return False, [], ("nur eine Stadt, kein Bahnhof der Strecke" if only_city
                           else "kein Bahnhof auf dem Weg des Zuges genannt"), False
    lines = msg.get("lines") or []
    if lines and all(l.startswith("S") for l in lines) and not REGIONAL.search(f"{title} {body}"):
        return False, [], "nur S-Bahn", False
    if re.search(r"\bS-Bahn\b", f"{title} {body[:120]}") and not REGIONAL.search(f"{title} {body}"):
        return False, [], "nur S-Bahn", False
    return True, [route[i] for i in hits], "Bahnhof der Strecke, Sperr-Art, gilt zur Fahrtzeit", exact


def evaluate(msgs, cfg, route, target_index, dep, arr=None):
    """Alle Meldungen (und der eigene Eintrag) durch die Filter; gleiche Sperrungen werden zusammengelegt.

    Gleich heißt: gleiches Ende (Tag) und mindestens ein gemeinsamer Bahnhof. Bei der Zusammenlegung gilt die genauere
    Meldung (Bahnhof im Titel) – die der Bahn nennt im Text oft auch Halte, an denen Züge nur enden.
    -> {"stations": [...], "title", "end", "ids": [...], "source"} für die Sperrung, die am längsten gilt, oder None."""
    kept = []
    for msg in msgs or []:
        ok, stations, reason, exact = judge(msg, route, target_index, dep, arr)
        mentions = any(strecke.city(n).lower() in f"{msg['title']} {msg['text']}".lower() for n in route)
        if not ok:
            if mentions:  # nur Meldungen, die überhaupt einen Ort der Strecke berühren, ins Journal
                _say(msg["id"], "verworfen", reason, msg["title"])
            continue
        end = max((b for a, b in msg["validity"] if b), default=None)
        begin = min((a for a, b in msg["validity"] if a), default=None)
        twin = next((k for k in kept if (k["end"].date() if k["end"] else None) == (end.date() if end else None)
                     and set(k["stations"]) & set(stations)), None)
        if twin:
            twin["ids"].append(msg["id"])
            if exact and not twin["exact"]:  # die genauere Meldung bestimmt die gesperrten Bahnhöfe
                twin.update(stations=stations, exact=True, title=strecke.norm(msg["title"]), source=msg["provider"])
            if begin and (twin.get("begin") is None or begin < twin["begin"]):
                twin["begin"] = begin
            _say(msg["id"], "verworfen", "doppelt (gleiche Sperrung, andere Meldung)", msg["title"])
            continue
        _say(msg["id"], "gezeigt", reason, msg["title"])
        kept.append({"stations": stations, "title": strecke.norm(msg["title"]), "end": end, "ids": [msg["id"]],
                     "source": msg["provider"], "exact": exact, "begin": begin})
    if not kept:
        return None
    # mehrere verschiedene Sperrungen: die, die am längsten gilt (die Karte nennt nur eine)
    return max(kept, key=lambda k: (k["end"] or datetime.max.replace(tzinfo=timezone.utc)))


# ----------------------------------------------------------------------
# Welcher Zug, und was zeigt die Karte?
# ----------------------------------------------------------------------
def notice_start(dep):
    """Beginn des Hinweises für die Abfahrt `dep`: 18 Uhr am Vorabend."""
    return datetime.combine(dep.date() - timedelta(days=1), time(NOTICE_HOUR), tzinfo=dep.tzinfo)


def next_notice(now):
    """Nächste Zeit „18 Uhr“ nach `now` (für den Bild-Cache: ab dann kann der Hinweis erscheinen)."""
    t = datetime.combine(now.date(), time(NOTICE_HOUR), tzinfo=now.tzinfo)
    return t if t > now else t + timedelta(days=1)


def candidates(now, tz, train_cfg, trip_on, reise_cfg):
    """Züge, für die jetzt ein Hinweis gelten kann: [(Abfahrt, Einstellung, Quelle)], früheste Abfahrt zuerst.

    Der feste Pendelzug (nur an seinen Wochentagen) und die erste Kalenderfahrt des Tages werden gleich behandelt;
    es zählt allein, ob die Abfahrt zwischen „18 Uhr am Vorabend“ und „kurz nach der Abfahrt“ liegt."""
    out = []
    for offset in (0, 1):
        day = now.date() + timedelta(days=offset)
        if train_cfg and day.weekday() in train_cfg["days"]:
            dep = datetime.combine(day, train_cfg["dep"], tzinfo=tz)
            out.append((dep, dict(train_cfg, dep_dt=dep), "fest"))
        trip = trip_on(day) if trip_on else None
        if trip and reise_cfg:
            out.append((trip["dep"], reise.bahn_config(trip, reise_cfg), "kalender"))
    return sorted((c for c in out if notice_start(c[0]) <= now <= c[0] + AFTER_DEP), key=lambda c: c[0])


def find(now, tz, train_cfg, trip_on, reise_cfg, known="", session=None):
    """Die erste Fahrt mit einer Sperrung. -> {"dep", "cfg", "source", "evening", "closure", "route"} oder None.

    Wirft nie einen Fehler (Zusatzfunktion)."""
    try:
        cands = candidates(now, tz, train_cfg, trip_on, reise_cfg)
        if not cands:
            return None
        msgs = fetch(session, {strecke.line_key(c["cat"], c["num"]) for _, c, _ in cands if c.get("route")})
        manual = parse_manual(known, tz)
        if msgs is None and not manual:
            return None
        for dep, cfg, source in cands:
            found = route_for(cfg, dep, session)
            if found is None:
                _say(f"{cfg['label']}-{dep:%d.%m.}", "verworfen", "Strecke des Zuges unbekannt (Ausstieg fehlt)",
                     cfg["label"])
                continue
            route, idx = found
            closure = evaluate((msgs or []) + manual, cfg, route, idx, dep, cfg.get("arr"))
            if closure:
                return {"dep": dep, "cfg": cfg, "source": source, "closure": closure, "route": route,
                        "evening": dep.date() > now.date()}
        return None
    except Exception:  # Zusatzfunktion: nie das ganze Bild gefährden
        logger.exception("Sperrung: Auswertung fehlgeschlagen")
        return None


def card_info(hit, now):
    """Texte für die Plan-B-Karte und das Nachtbild aus einem Fund von `find`."""
    c = hit["closure"]
    names = " / ".join(strecke.short(s) if not s.endswith("Hbf") else s for s in c["stations"])
    base = f"{names} gesperrt"
    end = c["end"]
    until = ""
    if end:
        e = end.astimezone(hit["dep"].tzinfo)
        until = f"Sperrung bis {e.day}.{e.month}."
        if e.hour or e.minute:
            until += f" {e.hour} Uhr" if not e.minute else f" {e.hour}:{e.minute:02d} Uhr"
    return {"title": f"Vorabend: {base}" if hit["evening"] else base, "stations": c["stations"], "text": until,
            "evening": hit["evening"], "label": hit["cfg"]["label"], "dep": hit["dep"], "ids": c["ids"],
            "source": c["source"]}


def night_text(hit, now, tz):
    """Zeile fürs Nachtbild: „Köln Hbf gesperrt · morgen RE 5 8:04 betroffen“."""
    info = card_info(hit, now)
    dep = hit["dep"].astimezone(tz)
    day = "heute" if dep.date() == now.date() else "morgen"
    return f"{info['title'].replace('Vorabend: ', '')} · {day} {info['label']} {dep.hour}:{dep.minute:02d} betroffen"


# ----------------------------------------------------------------------
# Wochenvorschau (seit 1.95): welche Pendeltage betrifft die Sperrung?
# ----------------------------------------------------------------------
WEEK_HORIZON = 21        # so viele Tage ab Montag der gezeigten Woche werden für den festen Zug geprüft
NEAR_DAYS = 1            # nur bis dahin gibt es den Laufweg aus dem Fahrplan (IRIS), danach gilt die Rheinstrecke
WD = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def _day_text(dates):
    """„Di 12.1. und Di 19.1. betroffen“; ab vier Tagen nur die Zahl."""
    names = [f"{WD[d.weekday()]} {d.day}.{d.month}." for d in dates]
    if len(names) > 3:
        return f"{len(names)} Fahrten betroffen"
    if len(names) == 1:
        return f"{names[0]} betroffen"
    return ", ".join(names[:-1]) + f" und {names[-1]} betroffen"


def _span_text(begin, end, now):
    """„8.–19.1.“, „28.12.–5.1.“, „bis 19.1.“ (läuft schon) oder „ab 8.1.“ (ohne Ende)."""
    if end is None:
        return f"ab {begin.day}.{begin.month}." if begin else ""
    if begin is None or begin <= now:
        return f"bis {end.day}.{end.month}."
    if (begin.month, begin.year) == (end.month, end.year):
        return f"{begin.day}.–{end.day}.{end.month}."
    return f"{begin.day}.{begin.month}.–{end.day}.{end.month}."


def week_line(now, tz, start, train_cfg, trip_on, reise_cfg, known="", session=None, horizon=WEEK_HORIZON):
    """Zeile für die Wochenvorschau („Sperrung: Köln Hbf 8.–19.1. · Di 12.1. und Di 19.1. betroffen“) oder None.

    start: Montag der gezeigten Woche. Geprüft werden die Fahrten des festen Zuges ab `start` (bis `horizon` Tage) und die
    Kalenderfahrten der Woche selbst (weiter reicht der geladene Kalender nicht). Die Zeile erscheint nur, wenn mindestens
    eine dieser Fahrten betroffen ist – sonst wäre sie für den Pendelweg ohne Belang. Wirft nie einen Fehler."""
    try:
        cands = []
        for offset in range(horizon):
            day = start + timedelta(days=offset)
            if train_cfg and day.weekday() in train_cfg["days"]:
                dep = datetime.combine(day, train_cfg["dep"], tzinfo=tz)
                cands.append((dep, dict(train_cfg, dep_dt=dep)))
            trip = trip_on(day) if (trip_on and reise_cfg and offset < 7) else None
            if trip:
                cands.append((trip["dep"], reise.bahn_config(trip, reise_cfg)))
        if not cands:
            return None
        msgs = fetch(session)
        manual = parse_manual(known, tz)
        if msgs is None and not manual:
            return None
        groups = {}
        for dep, cfg in sorted(cands, key=lambda c: c[0]):
            near = (dep.date() - now.date()).days <= NEAR_DAYS
            found = route_for(cfg, dep, session) if near else corridor_route(cfg)
            if found is None:
                continue
            route, idx = found
            closure = evaluate((msgs or []) + manual, cfg, route, idx, dep, cfg.get("arr"))
            if closure:
                key = (tuple(sorted(closure["stations"])), closure["end"].date() if closure["end"] else None)
                groups.setdefault(key, {"closure": closure, "days": []})["days"].append(dep.date())
        if not groups:
            return None
        best = max(groups.values(), key=lambda g: (g["closure"]["end"] or datetime.max.replace(tzinfo=timezone.utc)))
        c = best["closure"]
        names = " / ".join(strecke.short(s) if not s.endswith("Hbf") else s for s in c["stations"])
        end = c["end"].astimezone(tz) if c["end"] else None
        begin = c.get("begin").astimezone(tz) if c.get("begin") else None
        span = _span_text(begin, end, now)
        dates = sorted(set(best["days"]))
        return {"text": f"{names} {span} · {_day_text(dates)}".replace("  ", " "), "days": dates,
                "stations": c["stations"], "ids": c["ids"]}
    except Exception:  # Zusatzfunktion: nie das ganze Bild gefährden
        logger.exception("Sperrung: Wochenvorschau fehlgeschlagen")
        return None


# ----------------------------------------------------------------------
# „Sperrung vorbei“ (seit 1.100): der Feed streicht abgelaufene Meldungen, darum merkt sich das Dashboard die zuletzt
# gezeigte Sperrung in einer kleinen Datei neben device.json. Nach ihrem Ende steht am ersten Pendeltag eine grüne
# Karte „Köln Hbf wieder offen“ (Leons Wahl, Variante A).
# ----------------------------------------------------------------------
STATE_FILE = "tagesdashboard_sperrung.json"


def state_path(device_config):
    """Datei neben InkyPis device.json; ohne InkyPi-Konfiguration im Temp-Ordner."""
    cfg = getattr(device_config, "config_file", None)
    base = os.path.dirname(cfg) if isinstance(cfg, str) and cfg else tempfile.gettempdir()
    return os.path.join(base, STATE_FILE)


def load_state(path):
    """Gemerkte Sperrung {"stations", "end", "label"} oder None (fehlende/kaputte Datei, kein Ende bekannt)."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        end = datetime.fromisoformat(raw["end"])
        stations = [str(x) for x in raw["stations"]]
        if end.tzinfo is None or not stations:
            return None
        return {"stations": stations, "end": end, "label": str(raw.get("label") or "")}
    except Exception:
        return None


def remember(path, hit):
    """Merkt sich die Sperrung eines Fundes von `find` (nur mit bekanntem Ende). Schreibt nur bei Änderung, atomar."""
    try:
        c = hit["closure"]
        if not c.get("end"):
            return
        rec = {"v": 1, "stations": list(c["stations"]), "end": c["end"].astimezone(hit["dep"].tzinfo).isoformat(),
               "label": hit["cfg"].get("label", "")}
        old = load_state(path)
        if old and old["stations"] == rec["stations"] and old["end"].isoformat() == rec["end"] \
                and old["label"] == rec["label"]:
            return
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rec, f)
        os.replace(tmp, path)
    except Exception:
        logger.exception("Sperrung: Merken fehlgeschlagen")


def _last_day(rec, now, train_days):
    """Der erste Pendeltag nach dem Ende der Sperrung (Datum); ohne feste Wochentage der Tag danach."""
    d = rec["end"].astimezone(now.tzinfo).date() + timedelta(days=1)
    for _ in range(7):
        if not train_days or d.weekday() in train_days:
            return d
        d += timedelta(days=1)
    return d


def over(path, now, train_days=None):
    """Karte „Sperrung vorbei“ oder None. Sichtbar ab dem Vorabend (18 Uhr) des ersten Pendeltags nach dem Ende (frühestens zum Ende der Sperrung) bis
    zum Ende dieses Tages;
    danach wird die Datei geleert. Vorher (`visible` False) liefert sie nur die Zeiten für den Bild-Cache.
    -> {"title", "sub", "start", "stop", "visible"}"""
    rec = load_state(path)
    if not rec:
        return None
    end = rec["end"].astimezone(now.tzinfo)
    day = _last_day(rec, now, train_days)
    stop = datetime.combine(day + timedelta(days=1), time(0), tzinfo=now.tzinfo)
    # sichtbar erst ab dem Vorabend (18 Uhr) des ersten Pendeltags, nicht schon die ganze Woche davor
    show = max(end, datetime.combine(day - timedelta(days=1), time(NOTICE_HOUR), tzinfo=now.tzinfo))
    if now >= stop:
        try:
            os.remove(path)
        except OSError:
            pass
        return None
    names = " / ".join(strecke.short(x) if not x.endswith("Hbf") else x for x in rec["stations"])
    sub = "Sperrung vorbei" + (f" · {rec['label']} wie geplant" if rec["label"] else "")
    return {"title": f"{names} wieder offen", "sub": sub, "start": show, "stop": stop, "visible": now >= show}


def over_boundaries(res):
    """Zeiten für den Bild-Cache: Karte erscheint bzw. verschwindet."""
    return [res["start"], res["stop"]] if res else []
