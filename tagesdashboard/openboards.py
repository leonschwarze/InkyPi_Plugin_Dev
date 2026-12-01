"""
OpenBoards der Deutschen Bahn (DB InfraGO): Abfahrts- und Ankunftstafeln mit Echtzeit.

OpenBoards löst die Timetables-API ab (die Bahn plant deren Abschaltung für etwa Mitte 2027). Anders als
bei Timetables gibt es keinen Sollfahrplan plus Änderungen, die man zusammenführen müsste: Jede Anfrage
liefert den aktuellen Stand einer Tafel für ein Zeitfenster.

  POST {BASE}/departures   Abfahrtstafel eines Bahnhofs
  POST {BASE}/arrivals     Ankunftstafel eines Bahnhofs

Kopfzeilen: DB-Client-Id und DB-Api-Key (dieselben Schlüssel wie bei Timetables; die Anwendung muss
OpenBoards abonniert haben). Eine Anfrage nennt die EVA-Nummer, den Beginn des Zeitfensters (timeStart; Standard-
Fenster 30 Minuten, gezählt nach der bestmöglichen Zeit, also Soll plus Verspätung) und wie viele Via-Halte
mitkommen sollen. `timeWindow.entryCount` wird (Stand 12/2026) vom Server abgelehnt.

Aufbau eines Eintrags (so geliefert, Stand 1.0.3, geprüft an einer echten Antwort vom 1.12.2026):
  journeyId                      Kennung der Fahrt; gleich in Abfahrts- und Ankunftstafel (so findet sich der
                                 Zug am Ausstieg wieder)
  timeSchedule / time / timeType Soll, bestmögliche Zeit, und ob die Zeit SCHEDULE, PREVIEW oder REAL ist
  platformSchedule / platform    Soll-Gleis und aktuelles Gleis (jeweils {"name": "1"})
  transport.line.name            "RE5" (ohne Leerzeichen); transport.category ist bei RRX "NX" (Betreiber!),
                                 transport.journeyDescription "RE5", transport.journeyNumber 28526
  transport.via[]                nur {"evaNumber", "displayPriority"}: ohne Namen, ohne Zeiten, NICHT in
                                 Streckenreihenfolge (displayPriority ist die Wichtigkeit der Halte)
  journeyInfo.destination        Ziel laut Plan ({"evaNumber", "cancelled"?}); differingDestination, wenn der
                                 Zug woanders endet
  messages[]                     Nummern; die Texte stehen oben in der Antwort unter messages.{attributes,
                                 disruptions, risCauseCodes, …}
  stopPlaces[] (oben)            EVA-Nummer -> Name
Nicht gesehen und deshalb vorsichtig behandelt: das Feld "cancelled" am Eintrag (so beschreibt es eine
Migrationsnotiz anderer Projekte), und "risQualityDeviations" (Qualitätsmeldungen).

Datenquelle: Deutsche Bahn AG, OpenBoards-API.
"""

import logging
from datetime import datetime

import requests

logger = logging.getLogger(__name__)

BASE = "https://apis.deutschebahn.com/db-api-marketplace/apis/open-boards/v1"
TIMEOUT = 15
MAX_VIA = 30          # so viele Via-Halte fragen wir an; liefert die Bahn weniger, ist die Liste vollständig
# Auswirkungen einer Störungsmeldung, die rot (statt gelb) angezeigt werden. Die Namen entsprechen der GTFS-
# Realtime-Liste, die OpenBoards offenbar nutzt ("OTHER_EFFECT" kommt tatsächlich vor); sie sind nicht
# an einer Störung geprüft.
SEVERE_EFFECTS = {"NO_SERVICE", "REDUCED_SERVICE", "SIGNIFICANT_DELAYS", "DETOUR"}


def fetch(session, kind, eva, start, client_id, api_key):
    """Eine Tafel ("departures" oder "arrivals") ab `start` (Zeit mit Zeitzone). Wirft RuntimeError."""
    body = {"stopPlaceOrStation": {"evaNumbers": [str(eva)]},
            "timeWindow": {"timeStart": start.isoformat(timespec="seconds")},
            "maxViaStops": MAX_VIA, "maxEntriesPerTransportType": 50, "languages": ["deu"]}
    headers = {"DB-Api-Key": api_key, "DB-Client-Id": client_id,
               "Content-Type": "application/json", "Accept": "application/json"}
    try:
        r = session.post(f"{BASE}/{kind}", headers=headers, json=body, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise RuntimeError(f"OpenBoards nicht erreichbar ({type(exc).__name__})") from exc
    if r.status_code != 200:
        raise RuntimeError(f"OpenBoards HTTP {r.status_code}")
    try:
        data = r.json()
    except ValueError as exc:
        raise RuntimeError("OpenBoards: Antwort ist kein JSON") from exc
    if not isinstance(data, dict):
        raise RuntimeError("OpenBoards: unerwartete Antwort")
    return data


def _time(text, tz):
    return datetime.fromisoformat(text).astimezone(tz)


def _norm(text):
    return "".join(ch for ch in str(text or "").upper() if ch.isalnum())


def _text(item):
    """Deutscher Text einer Meldung (Liste "descriptions"), sonst der erste vorhandene."""
    descs = item.get("descriptions") or []
    for d in descs:
        if d.get("language") == "deu" and d.get("text"):
            return d["text"]
    return next((d["text"] for d in descs if d.get("text")), "")


def names(data):
    """EVA-Nummer -> Bahnhofsname aus der Antwort (stopPlaces)."""
    out = {}
    for sp in data.get("stopPlaces") or []:
        eva = sp.get("evaNumber")
        for n in sp.get("localizedNames") or []:
            if n.get("name") and (n.get("language") == "deu" or eva not in out):
                out[eva] = n["name"]
    return out


def idents(entry):
    """Alle Schreibweisen, unter denen ein Nutzer die Linie dieses Eintrags nennen könnte
    ("RE5", "IC2048" – ohne Leerzeichen, groß)."""
    tr = entry.get("transport") or {}
    cands = [(tr.get("line") or {}).get("name"), tr.get("journeyDescription"),
             f"{tr.get('category') or ''}{tr.get('journeyNumber') or ''}"]
    return {_norm(c) for c in cands if c}


def find(entries, line, planned, tz):
    """Eintrag der Linie `line` ("RE5") mit planmäßiger Zeit `planned` (auf die Minute) oder None."""
    want = _norm(line)
    for e in entries or []:
        if want not in idents(e) or not e.get("timeSchedule"):
            continue
        sched = _time(e["timeSchedule"], tz)
        if (sched.year, sched.month, sched.day, sched.hour, sched.minute) == \
                (planned.year, planned.month, planned.day, planned.hour, planned.minute):
            return e
    return None


def find_journey(entries, journey_id):
    for e in entries or []:
        if e.get("journeyId") == journey_id:
            return e
    return None


def parse(entry, name_of, tz):
    """Eintrag -> Werte, mit denen bahn.py arbeitet."""
    info = entry.get("journeyInfo") or {}
    dest = info.get("destination") or {}
    diff = info.get("differingDestination") or {}
    via = (entry.get("transport") or {}).get("via") or []
    sched = _time(entry["timeSchedule"], tz)
    plat_plan = (entry.get("platformSchedule") or {}).get("name") or ""
    plat = (entry.get("platform") or {}).get("name") or plat_plan
    return {
        "journey_id": entry.get("journeyId"),
        "planned": sched,
        "actual": _time(entry["time"], tz) if entry.get("time") else sched,
        "realtime": entry.get("timeType") == "REAL",
        "platform": plat,
        "planned_platform": plat_plan,
        "cancelled": bool(entry.get("cancelled")),
        "dest": name_of.get(dest.get("evaNumber"), ""),
        "dest_eva": dest.get("evaNumber"),
        "dest_cancelled": bool(dest.get("cancelled")),
        "new_dest": name_of.get(diff.get("evaNumber"), "") if diff else "",
        "diverted": bool(diff),
        "via_evas": [v.get("evaNumber") for v in via if v.get("evaNumber")],
        "via_complete": len(via) < MAX_VIA,
    }


def messages(entry, block):
    """Meldungen eines Eintrags im Format der IRIS-Meldungen, damit bahn.alerts sie wie bisher auswertet.

    block ist das Feld "messages" der Antwort. Verspätungsgründe (risCauseCodes) tragen dieselben Nummern
    wie bei IRIS (36 = Technische Störung am Zug). Störungstexte (disruptions) sind Freitext."""
    wanted = set(entry.get("messages") or [])
    out = []

    def add(mid, kind, code, text, pr):
        out.append({"id": str(mid), "t": kind, "c": str(code or ""), "cat": "", "ext": text, "pr": pr,
                    "from": "", "to": "", "ts": f"{int(mid):08d}"})

    for it in (block or {}).get("risCauseCodes") or []:
        if it.get("messageID") in wanted:
            add(it["messageID"], "d", it.get("code"), "", "2")
    for key in ("risQualityDeviations", "qualityDeviations"):
        for it in (block or {}).get(key) or []:
            if it.get("messageID") in wanted:
                add(it["messageID"], "q", it.get("code"), "", "2")
    for it in (block or {}).get("disruptions") or []:
        if it.get("messageID") in wanted and _text(it):
            severe = it.get("effect") in SEVERE_EFFECTS
            add(it["messageID"], "r" if severe else "h", "", _text(it), "1" if severe else "2")
    return out
