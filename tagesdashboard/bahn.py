"""
Live-Daten eines bestimmten Zuges von der Deutschen Bahn (Timetables-API, intern "IRIS").

Die API kennt zwei Arten von Daten:
  plan/{eva}/{yymmdd}/{HH}   Sollfahrplan einer Stunde an einem Bahnhof
  fchg/{eva}                 alle bekannten Änderungen an diesem Bahnhof (Verspätung,
                             Gleiswechsel, Ausfall, geänderter Laufweg)
Beides ist XML. Ein Halt ("s") hat in beiden dieselbe id; so werden Plan und
Änderungen zusammengeführt.

Seit 1.61 fragt das Dashboard zuerst OpenBoards (openboards.py), den Nachfolger der Timetables-API,
wenn Schlüssel hinterlegt sind; IRIS bleibt als Rückfall (die Bahn schaltet Timetables etwa Mitte 2027 ab).

Zugang (IRIS, Rückfall): ohne Schlüssel über iris.noncd.db.de (inoffiziell, kann wegfallen). Die
offizielle Timetables-Adresse wird seit 1.63 nicht mehr genutzt; die Schlüssel (DB_CLIENT_ID, DB_API_KEY
in der .env) gelten nur noch für OpenBoards.

Störungsmonitor: An jedem Halt hängen Meldungen ("m"): Verspätungsgründe (nur als Code),
Qualitätshinweise und Freitext-Meldungen zu Störungen und Baustellen. Ausgewertet werden die
Meldungen am Abfahrts- und am Ausstiegsbahnhof, und zwar nur die an genau dieser Fahrt –
Meldungen zu anderen Zügen oder zum Bahnhof (Aufzug defekt …) bleiben draußen.
Die eigentliche Störungs-API der Bahn (RIS::Disruptions) ist kostenpflichtig und nur für
Vertriebspartner freigegeben; die Meldungen hier kommen aus derselben Quelle wie die Tafeln.

Datenquelle: Deutsche Bahn AG, Timetables API, Lizenz CC BY 4.0.
"""

import html
import logging
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from urllib.parse import quote

import requests

try:
    from . import openboards
    from . import strecke
    from . import status as anzeige  # Statusanzeige; „status“ ist hier der Zugstatus (Funktion unten)
except ImportError:  # Tests importieren die Module ohne Paket
    import openboards
    import strecke
    import status as anzeige

logger = logging.getLogger(__name__)

PUBLIC = "https://iris.noncd.db.de/iris-tts/timetable"
TIMEOUT = 10

# Häufige Bahnhöfe ohne Nachschlagen (EVA-Nummer); alle anderen fragt bahn.station() ab
KNOWN_STATIONS = {"bonn hbf": "8000044", "köln hbf": "8000207", "koblenz hbf": "8000206",
                  "düsseldorf hbf": "8000085",
                  # Schrägstrich im Namen: die Suche station/<Name> würde ihn als Pfad lesen (Plan B, seit 1.86)
                  "siegburg/bonn": "8005556",
                  # dieselbe Station unter dem Namen des Stadtwerke-ÖPNV-Netzes (Transitous: Stadtbahn 66 endet in „Siegburg Bf“)
                  "siegburg bf": "8005556"}
NAME = "Zug"  # Name in der Statusanzeige (seit 1.21)
_station_cache = {}
# Halt des Zuges am Zielbahnhof (Sollfahrplan ändert sich am Tag nicht): einmal suchen, dann merken
_target_cache = {}

# ----------------------------------------------------------------------
# Meldungen (Element "m" an einem Halt)
# ----------------------------------------------------------------------
# t = Art der Meldung: d Verspätungsgrund, f/q Qualität (Wagen, WLAN …), h HIM-Meldung
# (Baustellen, Störungen mit Freitext), r Störung, c Anschluss. pr = Priorität 1 hoch … 4 erledigt.
# Codes der Verspätungs- und Qualitätsmeldungen; die API liefert nur die Nummer. Texte wie in
# Travel::Status::DE::IRIS (Perl-Modul, das die DB-Codeliste pflegt), leicht gekürzt.
CODES = {
    1: "Nähere Informationen in Kürze", 2: "Polizeieinsatz", 3: "Feuerwehreinsatz an der Strecke",
    4: "Kurzfristiger Personalausfall", 5: "Ärztliche Versorgung eines Fahrgastes",
    6: "Notbremse betätigt", 7: "Unbefugte Personen an der Strecke", 8: "Notarzteinsatz an der Strecke",
    9: "Streikauswirkungen", 10: "Tiere an der Strecke", 11: "Unwetter", 13: "Pass- und Zollkontrolle",
    14: "Defekt am Bahnhof", 15: "Vandalismus", 16: "Entschärfung einer Fliegerbombe",
    17: "Beschädigung einer Brücke", 18: "Umgestürzter Baum auf der Strecke",
    19: "Unfall an einem Bahnübergang", 20: "Tiere im Gleis", 21: "Warten auf Anschlussreisende",
    22: "Witterungsbedingte Beeinträchtigungen", 23: "Betriebsstabilisierung", 24: "Verspätung im Ausland",
    25: "Bereitstellung weiterer Wagen", 26: "Abhängen von Wagen", 28: "Gegenstände auf der Strecke",
    29: "Ersatzverkehr mit Bus", 30: "Personalausfall im Stellwerk", 31: "Bauarbeiten",
    32: "Längere Haltezeit am Bahnhof", 33: "Defekt an der Oberleitung", 34: "Defekt an einem Signal",
    35: "Streckensperrung", 36: "Technische Störung am Zug", 37: "Kurzfristiger Fahrzeugausfall",
    38: "Defekt an der Strecke", 39: "Hohes Verkehrsaufkommen", 40: "Defektes Stellwerk",
    41: "Defekt an einem Bahnübergang", 42: "Außerplanmäßige Geschwindigkeitsbeschränkung",
    43: "Verspätung eines vorausfahrenden Zuges", 44: "Warten auf einen entgegenkommenden Zug",
    45: "Vorfahrt eines anderen Zuges", 46: "Vorfahrt eines anderen Zuges",
    47: "Verspätete Bereitstellung", 48: "Verspätung aus vorheriger Fahrt",
    49: "Kurzfristiger Personalausfall", 50: "Kurzfristige Erkrankung von Personal",
    51: "Verspätetes Personal aus vorheriger Fahrt", 52: "Streik", 53: "Unwetterauswirkungen",
    54: "Gleise derzeit eingeschränkt verfügbar", 55: "Technischer Defekt an einem anderen Zug",
    57: "Zusätzlicher Halt", 58: "Umleitung", 59: "Schnee und Eis",
    60: "Witterungsbedingt verminderte Geschwindigkeit", 61: "Defekte Tür", 62: "Behobener Defekt am Zug",
    63: "Technische Untersuchung am Zug", 64: "Defekt an einer Weiche", 65: "Erdrutsch", 66: "Hochwasser",
    67: "Behördliche Maßnahme", 68: "Hohes Fahrgastaufkommen", 69: "Verminderte Geschwindigkeit",
    78: "Ersatzverkehr mit Bus", 82: "Mehrere Wagen fehlen", 85: "Ein Wagen fehlt",
    97: "Hohe Auslastung", 99: "Verzögerungen im Betriebsablauf",
}
# Qualitätsmeldungen, die für Pendler zählen (WLAN, Wagenreihung, Bistro usw. bleiben weg)
QUALITY_SHOWN = {29, 78, 82, 85, 97}
# Verspätungsgründe, die nach echter Störung klingen (rot statt gelb markiert)
SEVERE_CODES = {2, 3, 7, 8, 9, 16, 17, 18, 19, 29, 30, 33, 34, 35, 38, 40, 52, 64, 65, 66, 67, 78}
MAX_TEXT = 140

WEEKDAY_KEYS = ["trainMo", "trainDi", "trainMi", "trainDo", "trainFr", "trainSa", "trainSo"]
WEEKDAY_SHORT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def hm(dt):
    return f"{dt.hour}:{dt.minute:02d}"


def parse_hhmm(text):
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", text or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return time(int(m.group(1)), int(m.group(2)))


def split_line(text):
    """ "RE 5", "RE5", "re-5" -> ("RE", "5"); "S 23" -> ("S", "23")."""
    m = re.fullmatch(r"\s*([A-Za-zÄÖÜäöü]+)\s*-?\s*([0-9A-Za-z]+)\s*", text or "")
    return (m.group(1).upper(), m.group(2)) if m else None


def iris_time(value, tz):
    """IRIS-Zeitstempel yyMMddHHmm (deutsche Ortszeit) -> datetime mit Zeitzone."""
    return datetime.strptime(value, "%y%m%d%H%M").replace(tzinfo=tz)


def planned_time(cfg, now, tz):
    """Planmäßige Abfahrt: bei einer Fahrt aus dem Kalender (reise.py, `dep_dt`) mit Datum, sonst
    die eingestellte Uhrzeit von heute."""
    return cfg.get("dep_dt") or datetime.combine(now.date(), cfg["dep"], tzinfo=tz)


def when_text(planned_dt, now):
    return "heute" if planned_dt.date() == now.date() else f"am {planned_dt.day}.{planned_dt.month}."


# ----------------------------------------------------------------------
# Einstellungen und Zeitfenster
# ----------------------------------------------------------------------
_WARN_EVERY_S = 3600       # „Einstellungen unvollständig“ höchstens einmal je Stunde ins Journal (seit 1.96)
_warned_at = [None]


def _warn_incomplete(now_s=None):
    """Warnt höchstens einmal je Stunde (jede Runde die Zeile zu schreiben füllte das Journal)."""
    import time
    now_s = time.monotonic() if now_s is None else now_s
    if _warned_at[0] is not None and now_s - _warned_at[0] < _WARN_EVERY_S:
        return False
    _warned_at[0] = now_s
    return True


def read_config(opt, flag, calendar_only=False):
    """Liest die Zug-Einstellungen. None, wenn ausgeschaltet oder unvollständig.

    `calendar_only` (seit 1.96): Zugfahrten aus dem Kalender sind eingeschaltet. Ein unvollständiger fester Zug ist
    dann gewollt (es gibt keinen festen Pendelzug), also keine Warnung."""
    if not flag("trainEnabled"):
        return None
    line = split_line(opt("trainLine"))
    dep = parse_hhmm(opt("trainTime"))
    start, end = parse_hhmm(opt("trainFrom")), parse_hhmm(opt("trainTo"))
    days = [i for i, key in enumerate(WEEKDAY_KEYS) if flag(key)]
    station = (opt("trainStation") or "").strip()
    if not (line and dep and start and end and days and station):
        if not calendar_only and _warn_incomplete():
            logger.warning("Zug-Anzeige: Einstellungen unvollständig (Linie, Abfahrt, Zeitfenster, Wochentage, Bahnhof)")
        return None
    return {"station": station, "cat": line[0], "num": line[1], "label": f"{line[0]} {line[1]}",
            "dep": dep, "start": start, "end": end, "days": days,
            # Ausstieg: dort wird die Ankunft gezeigt und nach weiteren Meldungen gesucht
            "target": (opt("trainTarget") or "").strip(), "alerts": flag("trainAlerts"),
            # Streckenmeldungen der VRR-Auskunft (strecke.py): Vorwarnung, bevor der Zug betroffen ist
            "route": flag("trainRoute")}


def in_window(now, cfg):
    return now.weekday() in cfg["days"] and cfg["start"] <= now.time().replace(second=0, microsecond=0) <= cfg["end"]


def next_window_start(now, cfg):
    """Beginn des nächsten Zeitfensters nach `now` (für den Bild-Cache)."""
    for offset in range(8):
        day = now.date() + timedelta(days=offset)
        if day.weekday() not in cfg["days"]:
            continue
        start = datetime.combine(day, cfg["start"], tzinfo=now.tzinfo)
        if start > now:
            return start
    return None


# ----------------------------------------------------------------------
# Abruf
# ----------------------------------------------------------------------
def sources():
    """Nur noch die öffentliche IRIS-Tafel: Die offizielle Timetables-Adresse ist für neue Abos geschlossen
    (Nachfolger: OpenBoards, seit 1.61), seit 1.63 wird sie nicht mehr angefragt."""
    return [(PUBLIC, {"Accept": "application/xml"})]


def fetch(session, srcs, path):
    last = None
    for base, headers in srcs:
        try:
            r = session.get(f"{base}/{path}", headers=headers, timeout=TIMEOUT)
            if r.status_code == 200 and r.content.strip():
                return r.content
            last = f"HTTP {r.status_code}"
        except requests.RequestException as exc:
            last = type(exc).__name__
        logger.info("Bahn-API %s: %s – versuche nächste Quelle", base, last)
    raise RuntimeError(f"Bahn-Daten nicht erreichbar ({last})")


def station(session, srcs, name):
    """Bahnhofsname oder EVA-Nummer -> (EVA, Name)."""
    if name.isdigit():
        return name, name
    key = name.lower()
    if key in _station_cache:
        return _station_cache[key]
    if key in KNOWN_STATIONS:
        return KNOWN_STATIONS[key], name
    root = ET.fromstring(fetch(session, srcs, f"station/{quote(name, safe='')}"))
    st = root.find("station")
    if st is None or not st.get("eva"):
        raise RuntimeError(f"Bahnhof „{name}“ nicht gefunden")
    _station_cache[key] = (st.get("eva"), st.get("name") or name)
    return _station_cache[key]


# ----------------------------------------------------------------------
# Auswertung (ohne Netz, damit testbar)
# ----------------------------------------------------------------------
def find_planned(xml_bytes, cat, num, pt):
    """Sucht im Sollfahrplan den Halt der Linie cat/num mit Abfahrt pt (yyMMddHHmm)."""
    root = ET.fromstring(xml_bytes)
    for s in root.iter("s"):
        dp, tl, ar = s.find("dp"), s.find("tl"), s.find("ar")
        if dp is None or tl is None or dp.get("pt") != pt:
            continue
        # Linie "RE 5": Bei RRX-Zügen steht als Gattung der Betreiber ("NX"), die Linie "RE5" im Feld l
        # (so ab Ende 2026 an Leons Zug); deshalb zählt auch die Linienbezeichnung cat+num.
        line_ok = f"{cat}{num}".upper() == (dp.get("l") or "").replace(" ", "").upper()
        if (tl.get("c") or "").upper() != cat and not line_ok:
            continue
        if not line_ok and num not in (dp.get("l"), tl.get("n")):
            continue
        return {
            "id": s.get("id"),
            "platform": dp.get("pp") or "",
            "path": [p for p in (dp.get("ppth") or "").split("|") if p],
            # Halte vor diesem Bahnhof (für die Streckenmeldungen: Störungen vor dem Einstieg zählen auch)
            "before": [p for p in ((ar.get("ppth") if ar is not None else "") or "").split("|") if p],
            "number": tl.get("n") or "",
        }
    return None


def trip_key(stop_id):
    """Halt-IDs sind aufgebaut als <Fahrt>-<Startzeit>-<Haltnummer>. Die ersten beiden Teile sind
    an allen Bahnhöfen derselben Fahrt gleich; so findet sich der Zug am Zielbahnhof wieder."""
    return stop_id.rsplit("-", 1)[0] if stop_id and stop_id.count("-") >= 2 else stop_id


def _stop(root, stop_id):
    for s in root.iter("s"):
        if s.get("id") == stop_id:
            return s
    return None


def _attrs(el):
    return {k: el.get(k) for k in ("ct", "cp", "cs", "cpth", "clt") if el is not None and el.get(k)}


def find_changes(xml_bytes, stop_id, kind="dp"):
    """Änderungen zur Abfahrt (dp) oder Ankunft (ar) eines Halts. Leeres dict ohne Änderungen."""
    s = _stop(ET.fromstring(xml_bytes), stop_id)
    return _attrs(s.find(kind)) if s is not None else {}


def find_stop(xml_bytes, key, number):
    """Ankunft derselben Fahrt in einem Sollfahrplan: zuerst über die Fahrt-ID, sonst über die
    Zugnummer (falls die ID-Teile einmal nicht übereinstimmen)."""
    fallback = None
    for s in ET.fromstring(xml_bytes).iter("s"):
        ar = s.find("ar")
        if ar is None or not ar.get("pt"):
            continue
        hit = {"id": s.get("id"), "pt": ar.get("pt"), "platform": ar.get("pp") or ""}
        if trip_key(s.get("id")) == key:
            return hit
        tl = s.find("tl")
        if fallback is None and number and tl is not None and tl.get("n") == number:
            fallback = hit
    return fallback


def find_messages(root, stop_id):
    """Alle Meldungen eines Halts (am Halt selbst, an Ankunft und Abfahrt), ohne gelöschte."""
    s = _stop(root, stop_id) if root is not None else None
    out, seen = [], set()
    for m in (s.iter("m") if s is not None else []):
        if m.get("del") == "1" or m.get("id") in seen:
            continue
        seen.add(m.get("id"))
        out.append({k: m.get(k) or "" for k in ("id", "t", "c", "cat", "ext", "pr", "from", "to", "ts")})
    return out


def clean(text):
    """Freitext der Bahn: HTML-Reste entfernen, Leerraum zusammenziehen, lange Texte kürzen."""
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT].rsplit(" ", 1)[0].rstrip(",;:–- ") + " …"
    return text


def alerts(msgs, now, until, tz, delayed):
    """Meldungen -> kurze Hinweise [{text, level}] für die Anzeige, wichtigste zuerst.

    Störungen und Baustellen (Freitext) gelten nur, solange sie gültig sind. Vom
    Verspätungsgrund zeigt das Dashboard nur den neuesten, und nur, wenn der Zug wirklich
    verspätet ist oder ausfällt (sonst bliebe ein alter Grund stehen)."""
    found, reasons = [], []
    for m in msgs:
        if m["pr"] == "4":
            continue
        try:
            if m["to"] and iris_time(m["to"], tz) < now:
                continue
            if m["from"] and iris_time(m["from"], tz) > until:
                continue
        except ValueError:
            pass
        code = int(m["c"]) if m["c"].isdigit() else None
        if m["t"] == "d":
            if code in CODES and delayed:
                reasons.append((m["ts"], code))
        elif m["t"] in ("f", "q"):
            if code in QUALITY_SHOWN:
                found.append((CODES[code], "high" if code in SEVERE_CODES else "info", "quality"))
        elif m["t"] in ("h", "r"):
            text = clean(m["ext"]) or CODES.get(code, "") or clean(m["cat"])
            if text and text.lower() not in ("information", "info", "hinweis"):
                found.append((text, "high" if m["t"] == "r" or m["pr"] == "1" else "info", "notice"))
    if reasons:
        code = max(reasons)[1]
        found.append((CODES[code], "high" if code in SEVERE_CODES else "info", "reason"))
    out, seen = [], set()
    for text, level, kind in sorted(found, key=lambda x: x[1] != "high"):  # stabil: Reihenfolge bleibt sonst
        if text.lower() not in seen:
            seen.add(text.lower())
            out.append({"text": text, "level": level, "kind": kind})
    return out


def merge(train, route):
    """Meldungen am Zug (IRIS) und auf der Strecke (VRR) in eine Reihenfolge: rote Meldungen am Zug,
    dann Freitext der Bahn zu diesem Zug (der kennt die Störung schon und ist genauer), dann akute
    Streckenstörungen (die Vorwarnung), dann übrige Hinweise am Zug, zuletzt Baustellen auf der Strecke."""
    def rank(a):
        if a["source"] == "route":
            return {"acute": 2, "done": 3, "build": 5}.get(a["kind"], 5)
        if a["level"] == "high":
            return 0
        return 1 if a.get("kind") == "notice" else 4
    items = [dict(a, source="train") for a in train] + [dict(a, source="route") for a in route]
    return sorted(items, key=rank)  # stabil: innerhalb einer Stufe bleibt die bisherige Reihenfolge


def short_name(name):
    return re.sub(r"\s+Hbf$", "", name or "").strip()


# Auslandsbahnhöfe kommen mit dem Namen der Landessprache („Bruxelles-Midi“) – auf der Karte zu lang und für
# Deutsche ungewohnt. Deutsche Namen für die Ziele, die ab Bonn/Köln üblich sind; alles andere bleibt unverändert.
EXONYMS = {"bruxelles": "Brüssel", "brussel": "Brüssel", "liège": "Lüttich", "luik": "Lüttich", "praha": "Prag",
           "milano": "Mailand", "roma": "Rom", "warszawa": "Warschau", "københavn": "Kopenhagen",
           "paris": "Paris", "amsterdam": "Amsterdam", "antwerpen": "Antwerpen", "anvers": "Antwerpen",
           "venezia": "Venedig"}


def exonym(name):
    """Bekannte Auslandsziele deutsch ("Bruxelles-Midi" -> "Brüssel"); alles andere bleibt, wie es ist
    (auch „Hbf“: die feste Zugkarte zeigt Inlandsziele seit jeher unverändert)."""
    first = re.split(r"[-\s]", name or "", maxsplit=1)[0].lower()
    return EXONYMS[first] if first in EXONYMS else name


def nice_name(name):
    """Anzeigename eines Bahnhofs: Hbf weg, Auslandsziele deutsch."""
    return exonym(short_name(name))


def status(plan, changes, planned_dt, now, tz):
    """Fasst Plan und Änderungen zu den Werten zusammen, die angezeigt werden."""
    actual = iris_time(changes["ct"], tz) if changes.get("ct") else planned_dt
    delay = max(0, round((actual - planned_dt).total_seconds() / 60))
    cancelled = changes.get("cs") == "c"
    platform = changes.get("cp") or plan["platform"]
    platform_changed = bool(changes.get("cp")) and changes["cp"] != plan["platform"]
    path = [p for p in (changes.get("cpth") or "").split("|") if p] or plan["path"]
    dest = path[-1] if path else ""
    planned_dest = plan["path"][-1] if plan["path"] else ""
    shortened = bool(changes.get("cpth")) and dest and planned_dest and dest != planned_dest

    if cancelled:
        state, badge = "cancelled", "fällt aus"
    elif now >= actual + timedelta(minutes=1):
        state, badge = "gone", "abgefahren"
    elif delay >= 5:
        state, badge = "late", f"+{delay}"
    elif delay >= 1:
        state, badge = "slight", f"+{delay}"
    else:
        state, badge = "ok", "pünktlich"
    return {
        "state": state, "badge": badge, "delay": delay,
        "planned": hm(planned_dt), "actual": hm(actual),
        # Ziel laut Plan; endet der Zug früher, steht das zusätzlich als Hinweis da
        "dest": exonym(planned_dest or dest), "platform": platform, "platform_changed": platform_changed,
        "planned_platform": plan["platform"],
        "note": f"endet in {exonym(short_name(dest))}" if shortened and not cancelled else "",
    }


def target_stop(session, srcs, cfg, plan, planned_dt):
    """Halt des Zuges am Ausstiegsbahnhof: (EVA, Name, Halt) oder None. Gesucht wird in den
    Sollfahrplänen der Abfahrtsstunde und der zwei Stunden danach; das Ergebnis gilt den Tag."""
    eva, name = station(session, srcs, cfg["target"])
    key = (planned_dt.date(), trip_key(plan["id"]), eva)
    if key not in _target_cache:
        for k in [k for k in _target_cache if k[0] != planned_dt.date()]:
            del _target_cache[k]
        hit = None
        for h in range(3):
            slot = (planned_dt + timedelta(hours=h)).strftime("%y%m%d%H")
            hit = find_stop(fetch(session, srcs, f"plan/{eva}/{slot[:6]}/{slot[6:]}"), key[1], plan["number"])
            if hit and hit["pt"] > planned_dt.strftime("%y%m%d%H%M"):
                break
            hit = None
        _target_cache[key] = hit
    return (eva, cfg["target"], _target_cache[key]) if _target_cache[key] else None


def arrival(root, name, stop, path, tz):
    """Ankunft am Ausstieg. Fehlt der Bahnhof im geänderten Laufweg, fällt der Halt aus."""
    ch = {}
    if root is not None:
        s = _stop(root, stop["id"])
        ch = _attrs(s.find("ar")) if s is not None else {}
    planned = iris_time(stop["pt"], tz)
    actual = iris_time(ch["ct"], tz) if ch.get("ct") else planned
    skipped = bool(path) and not any(short_name(p) == short_name(name) for p in path)
    return {"name": nice_name(name), "planned": hm(planned), "actual": hm(actual),
            "delay": max(0, round((actual - planned).total_seconds() / 60)),
            "cancelled": ch.get("cs") == "c" or skipped,
            "platform": ch.get("cp") or stop["platform"],
            "platform_changed": bool(ch.get("cp")) and ch["cp"] != stop["platform"]}


# ----------------------------------------------------------------------
# Folgezüge (seit 1.101)
# ----------------------------------------------------------------------
FOLLOW_COUNT = 2           # so viele Züge nach dem eigenen werden gezeigt
FOLLOW_HOURS = 3           # so viele Stunden des Sollfahrplans werden dafür gelesen (die eigene eingeschlossen)


def _same_direction(path, cfg, dest):
    """Fährt dieser Zug in dieselbe Richtung wie der eigene? Mit bekanntem Ausstieg: er steht im Laufweg.
    Sonst: gleiches Endziel wie der eigene Zug."""
    names = [short_name(p).lower() for p in path]
    if cfg.get("target"):
        return short_name(cfg["target"]).lower() in names
    return bool(dest) and bool(names) and names[-1] == short_name(dest).lower()


def followers(session, srcs, cfg, eva, planned_dt, now, tz, dest="", first_xml=None, root=None):
    """Die nächsten Züge derselben Linie in dieselbe Richtung nach dem eigenen (Sollfahrplan + Änderungen):
    [{"time": "8:34", "delay": 0, "cancelled": False}, …]. Fehler machen die Liste leer; das ist nur eine
    Zusatzangabe und darf weder das Bild noch die Statusanzeige stören."""
    try:
        found, seen = [], set()
        for k in range(FOLLOW_HOURS):
            t = planned_dt + timedelta(hours=k)
            try:
                xml = first_xml if (k == 0 and first_xml is not None) else \
                    fetch(session, srcs, f"plan/{eva}/{t.strftime('%y%m%d')}/{t.strftime('%H')}")
                tree = ET.fromstring(xml)
            except RuntimeError:
                break  # Bahn-API nicht erreichbar: nicht noch zweimal warten
            except ET.ParseError:
                continue
            for st in tree.iter("s"):
                dp, tl = st.find("dp"), st.find("tl")
                if dp is None or tl is None or not dp.get("pt") or st.get("id") in seen:
                    continue
                line_ok = f"{cfg['cat']}{cfg['num']}".upper() == (dp.get("l") or "").replace(" ", "").upper()
                if not line_ok and not ((tl.get("c") or "").upper() == cfg["cat"] and cfg["num"] in (dp.get("l"), tl.get("n"))):
                    continue  # gleiche Regel wie in find_planned
                pt = iris_time(dp.get("pt"), tz)
                if pt <= planned_dt or not _same_direction([p for p in (dp.get("ppth") or "").split("|") if p], cfg, dest):
                    continue
                seen.add(st.get("id"))
                found.append((pt, st.get("id")))
        found.sort()
        if not found:
            return []
        if root is None:
            try:
                root = ET.fromstring(fetch(session, srcs, f"fchg/{eva}"))
            except (RuntimeError, ET.ParseError):
                root = None
        out = []
        for pt, sid in found:
            ch = _attrs(_stop(root, sid).find("dp")) if root is not None and _stop(root, sid) is not None \
                and _stop(root, sid).find("dp") is not None else {}
            actual = iris_time(ch["ct"], tz) if ch.get("ct") else pt
            if actual < now - timedelta(minutes=1) and ch.get("cs") != "c":
                continue  # schon abgefahren
            out.append({"time": hm(pt), "delay": max(0, round((actual - pt).total_seconds() / 60)),
                        "cancelled": ch.get("cs") == "c"})
            if len(out) >= FOLLOW_COUNT:
                break
        return out
    except Exception as exc:  # noqa: BLE001 – Zusatzangabe, nie ein Grund für Fehler
        logger.info("Folgezüge nicht ermittelt: %s", exc)
        return []


def _load_iris(cfg, now, tz, session=None):
    """Live-Status des Zuges aus den Einstellungen. Wirft keine Fehler: Bei Problemen
    kommt ein Eintrag mit state "unknown" zurück, damit das Dashboard trotzdem erscheint.

    Zusätzlich (Störungsmonitor): Ankunft am Ausstieg und die Meldungen, die an diesem Zug
    in Abfahrts- und Ausstiegsbahnhof hängen – also nur, was genau diese Fahrt betrifft."""
    planned_dt = planned_time(cfg, now, tz)
    base = {"label": cfg["label"], "planned": hm(planned_dt), "actual": hm(planned_dt), "dest": "",
            "platform": "", "platform_changed": False, "note": "", "delay": 0,
            "arrival": None, "alerts": []}
    session = session or requests.Session()
    srcs = sources()
    anzeige.use(NAME)
    try:
        eva, _ = station(session, srcs, cfg["station"])
        pt = planned_dt.strftime("%y%m%d%H%M")
        plan_xml = fetch(session, srcs, f"plan/{eva}/{pt[:6]}/{pt[6:8]}")
        plan = find_planned(plan_xml, cfg["cat"], cfg["num"], pt)
        if plan is None:
            anzeige.ok(NAME)  # die Bahn hat geantwortet, der Zug fährt heute nur nicht
            return dict(base, state="unknown", badge="nicht im Fahrplan",
                        note=f"{cfg['label']} um {hm(planned_dt)} {when_text(planned_dt, now)} nicht gefunden")
        try:
            root = ET.fromstring(fetch(session, srcs, f"fchg/{eva}"))
            s = _stop(root, plan["id"])
            changes = _attrs(s.find("dp")) if s is not None else {}
            live = True
        except (RuntimeError, ET.ParseError) as exc:
            logger.warning("Bahn-Änderungen nicht abrufbar: %s", exc)
            anzeige.fail(NAME, f"Änderungen: {exc}")
            root, changes, live = None, {}, False
        out = dict(base, **status(plan, changes, planned_dt, now, tz))
        out["followers"] = followers(session, srcs, cfg, eva, planned_dt, now, tz, dest=(plan["path"] or [""])[-1],
                                     first_xml=plan_xml, root=root)
        if not live:
            out.update(state="unknown", badge="ohne Live-Daten")
        msgs = find_messages(root, plan["id"]) + find_messages(ET.fromstring(plan_xml), plan["id"])

        until = planned_dt + timedelta(hours=2)
        if cfg.get("target") and short_name(cfg["target"]).lower() != short_name(cfg["station"]).lower():
            try:
                hit = target_stop(session, srcs, cfg, plan, planned_dt)
                if hit:
                    t_eva, t_name, t_stop = hit
                    try:
                        t_root = ET.fromstring(fetch(session, srcs, f"fchg/{t_eva}"))
                    except (RuntimeError, ET.ParseError) as exc:
                        logger.info("Änderungen am Ausstieg nicht abrufbar: %s", exc)
                        anzeige.fail(NAME, f"Ausstieg: {exc}")  # Störungsmonitor unvollständig
                        t_root = None
                    path = [p for p in (changes.get("cpth") or "").split("|") if p]
                    out["arrival"] = arrival(t_root, t_name, t_stop, path, tz)
                    until = iris_time(t_stop["pt"], tz)
                    msgs += find_messages(t_root, t_stop["id"])
            except (RuntimeError, ET.ParseError, ValueError) as exc:
                (logger.info("Ausstieg der Kalenderfahrt nicht auswertbar (Bahnhof unbekannt oder nicht erreichbar)")
                 if cfg.get("soft_target") else logger.info("Ausstieg %s nicht auswertbar: %s", cfg["target"], exc))
                if not cfg.get("soft_target"):  # Fahrt aus dem Kalender: Ausstieg oft im Ausland, dort kennt die Auskunft ihn nicht
                    anzeige.fail(NAME, f"Ausstieg: {exc}")

        if cfg.get("alerts", True):
            arr = out["arrival"] or {}
            delayed = out["delay"] >= 1 or out["state"] == "cancelled" or arr.get("delay", 0) >= 1 \
                or arr.get("cancelled", False)
            route = strecke.load(cfg, plan, now, until, tz, session) if cfg.get("route") else []
            out["alerts"] = merge(alerts(msgs, now, until, tz, delayed), route)
        if out["state"] == "cancelled":
            out["arrival"] = None  # fällt ganz aus: Ankunft ist dann bedeutungslos
        elif out["arrival"] and out["arrival"]["cancelled"] and out["state"] != "gone":
            # fährt, kommt aber nicht bis zum Ausstieg: das ist wichtiger als Pünktlichkeit
            out.update(state="partial", badge="Teilausfall")
        anzeige.ok(NAME)  # zählt nur, wenn oben nichts gescheitert ist (siehe status.commit)
        return out
    except (RuntimeError, ET.ParseError, ValueError) as exc:
        logger.warning("Zugdaten nicht verfügbar: %s", exc)
        anzeige.fail(NAME, exc)
        return dict(base, state="unknown", badge="keine Daten", note="Bahn nicht erreichbar")


# ----------------------------------------------------------------------
# OpenBoards (seit 1.61)
# ----------------------------------------------------------------------
def _ob_arrival(session, cfg, entry_p, planned_dt, tz, cid, key, srcs):
    """Ankunft am Ausstieg über die Ankunftstafel; die Fahrt wird über journeyId wiedergefunden.
    Das Standardfenster ist nur 30 Minuten lang, deshalb zwei Fenster nacheinander (+20 und +50 min)."""
    t_eva, _ = station(session, srcs, cfg["target"])
    for offset in (20, 50):
        data = openboards.fetch(session, "arrivals", t_eva, planned_dt + timedelta(minutes=offset), cid, key)
        hit = openboards.find_journey(data.get("arrivals"), entry_p["journey_id"])
        if hit:
            return openboards.parse(hit, openboards.names(data), tz), hit, data.get("messages")
    return None, None, None


def _load_openboards(cfg, now, tz, cid, key, session, base, planned_dt):
    srcs = sources()  # nur für die Bahnhofssuche unbekannter Namen
    eva, _ = station(session, srcs, cfg["station"])
    data = openboards.fetch(session, "departures", eva, planned_dt - timedelta(minutes=5), cid, key)
    entry = openboards.find(data.get("departures"), cfg["cat"] + cfg["num"], planned_dt, tz)
    if entry is None:
        anzeige.ok(NAME)  # die Bahn hat geantwortet, der Zug fährt heute nur nicht
        return dict(base, state="unknown", badge="nicht im Fahrplan",
                    note=f"{cfg['label']} um {hm(planned_dt)} {when_text(planned_dt, now)} nicht gefunden")
    p = openboards.parse(entry, openboards.names(data), tz)
    plan = {"platform": p["planned_platform"], "path": [p["dest"]] if p["dest"] else []}
    changes = {"ct": p["actual"].strftime("%y%m%d%H%M")}
    if p["platform"] != p["planned_platform"]:
        changes["cp"] = p["platform"]
    if p["cancelled"]:
        changes["cs"] = "c"
    if p["diverted"] and p["new_dest"]:
        changes["cpth"] = p["new_dest"]
    out = dict(base, **status(plan, changes, planned_dt, now, tz))
    # Folgezüge kommen aus IRIS und hängen nicht von der Ankunft ab: nebenher laden (seit 1.109)
    pool = ThreadPoolExecutor(max_workers=1)
    follow = pool.submit(followers, session, srcs, cfg, eva, planned_dt, now, tz, dest=p["dest"])
    pool.shutdown(wait=False)
    msgs = openboards.messages(entry, data.get("messages"))
    until = planned_dt + timedelta(hours=2)
    if cfg.get("target") and short_name(cfg["target"]).lower() != short_name(cfg["station"]).lower():
        try:
            a, a_entry, a_msgs = _ob_arrival(session, cfg, p, planned_dt, tz, cid, key, srcs)
            if a:
                out["arrival"] = {"name": nice_name(cfg["target"]), "planned": hm(a["planned"]),
                                  "actual": hm(a["actual"]),
                                  "delay": max(0, round((a["actual"] - a["planned"]).total_seconds() / 60)),
                                  "cancelled": a["cancelled"], "platform": a["platform"],
                                  "platform_changed": a["platform"] != a["planned_platform"]}
                until = a["planned"]
                msgs += openboards.messages(a_entry, a_msgs)
        except (RuntimeError, ValueError) as exc:
            (logger.info("Ausstieg der Kalenderfahrt nicht auswertbar (Bahnhof unbekannt oder nicht erreichbar)")
                 if cfg.get("soft_target") else logger.info("Ausstieg %s nicht auswertbar: %s", cfg["target"], exc))
            if not cfg.get("soft_target"):
                anzeige.fail(NAME, f"Ausstieg: {exc}")
    if cfg.get("alerts", True):
        arr = out["arrival"] or {}
        delayed = out["delay"] >= 1 or out["state"] == "cancelled" or arr.get("delay", 0) >= 1 \
            or arr.get("cancelled", False)
        route = []
        if cfg.get("route"):
            # OpenBoards kennt die Halte nur ungeordnet; für den Streckenvergleich holen wir den Laufweg
            # aus dem Sollfahrplan der öffentlichen Adresse (geht sie nicht, entfällt nur die Vorwarnung)
            try:
                pt = planned_dt.strftime("%y%m%d%H%M")
                iplan = find_planned(fetch(session, srcs, f"plan/{eva}/{pt[:6]}/{pt[6:8]}"),
                                     cfg["cat"], cfg["num"], pt)
                if iplan:
                    route = strecke.load(cfg, iplan, now, until, tz, session)
            except (RuntimeError, ET.ParseError, ValueError) as exc:
                logger.info("Laufweg für Streckenmeldungen nicht verfügbar: %s", exc)
        out["alerts"] = merge(alerts(msgs, now, until, tz, delayed), route)
    if out["state"] == "cancelled":
        out["arrival"] = None
    elif out["arrival"] and out["arrival"]["cancelled"] and out["state"] != "gone":
        out.update(state="partial", badge="Teilausfall")
    out["followers"] = follow.result()
    anzeige.ok(NAME)
    return out


def load(cfg, now, tz, client_id=None, api_key=None, session=None):
    """Live-Status des Zuges: mit Schlüsseln zuerst OpenBoards, bei Fehlern (oder ohne Schlüssel) IRIS."""
    session = session or requests.Session()
    if client_id and api_key:
        planned_dt = planned_time(cfg, now, tz)
        base = {"label": cfg["label"], "planned": hm(planned_dt), "actual": hm(planned_dt), "dest": "",
                "platform": "", "platform_changed": False, "note": "", "delay": 0,
                "arrival": None, "alerts": []}
        anzeige.use(NAME)
        try:
            return _load_openboards(cfg, now, tz, client_id, api_key, session, base, planned_dt)
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            logger.warning("OpenBoards nicht nutzbar (%s) – weiter mit IRIS", exc)
    return _load_iris(cfg, now, tz, session)
