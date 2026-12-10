"""
Plan B für den Pendelzug (seit 1.83): Wenn der RE 5 wackelt, zeigt die Zugkarte eine Ausweichverbindung.

Auslöser (jeder einzelne genügt, Schwelle TRIGGER_MIN = 15 Minuten):
  * der Zug fällt aus oder erreicht den Ausstieg nicht (Teilausfall)
  * der Zug fährt am Start mit mindestens 15 min Verspätung ab oder kommt am Ausstieg so spät an
  * auf der Strecke ist vorab eine Störung gemeldet (Streckenmeldung der VRR-Auskunft, strecke.py)
    oder die Bahn meldet an diesem Zug eine Störung (rote Meldung im Störungsmonitor)
  * die Lage auf der Strecke (streckenlage.py, seit 1.84): Das Modell wertet alle Züge in dieselbe Richtung rund
    um den RE 5 aus (OpenBoards, ergänzend IRIS), unterscheidet „ein einzelner Zug hängt“ von „streckenweite
    Störung“ und schätzt daraus die Verspätung des RE 5; ab 15 min Prognose löst Plan B aus

Verbindungen: eine einzige Abfrage bei Transitous von zu Hause zum Ausstieg ab jetzt. Weil sie von zu Hause
startet, enthält jede Verbindung schon den Weg zum Bahnhof (Stadtbahn/Bus) – so steht „spätestens los um …“
fest, auch wenn der ICE in Siegburg/Bonn statt in Bonn Hbf abfährt. Aus den Verbindungen werden bis zu zwei
gewählt: die schnellste insgesamt und die beste mit Fernverkehrszug (ICE/IC, hervorgehoben). Verglichen wird
mit der PLANMÄSSIGEN Ankunft des RE 5 am Ausstieg. Die Fahrten des RE 5 selbst zählen nicht als Plan B.

Mobilitätsgarantie: Sie greift, wenn am Ziel mindestens 20 min Verspätung zu erwarten sind (oder der Zug
ausfällt). Wer vorher auf einen ICE ausweicht, tut das auf eigenes Risiko; die Karte sagt nur, ob die Garantie
schon greift.

Nie ein Netzfehler bis ins Bild: Löst etwas aus und Transitous antwortet nicht, steht auf der Karte
„Verbindungen nicht abrufbar“ mit dem Anlass.
"""

import logging
import re
from datetime import timedelta

try:
    from . import anfahrt, bahn, status
except ImportError:  # Tests importieren die Module ohne Paket
    import anfahrt
    import bahn
    import status

logger = logging.getLogger(__name__)

NAME = "Plan B"            # Name in der Statusanzeige
TRIGGER_MIN = 15           # ab so vielen Minuten Verspätung (am Zug oder laut Streckenlage) zeigt die Karte Plan B
GUARANTEE_MIN = 20         # Mobilitätsgarantie der Bahn
LONG_MODES = {"HIGHSPEED_RAIL", "LONG_DISTANCE", "NIGHT_RAIL"}
RAIL_MODES = {"RAIL", "REGIONAL_RAIL", "REGIONAL_FAST_RAIL", "HIGHSPEED_RAIL", "LONG_DISTANCE", "NIGHT_RAIL", "SUBURBAN"}
LONG_CATS = {"ICE", "IC", "EC", "ECE", "TGV", "RJ", "RJX", "NJ"}
MAX_WAIT_H = 3             # Verbindungen, die später als so viele Stunden ab jetzt starten, zählen nicht


def read_config(flag):
    return bool(flag("trainPlanB"))


# ----------------------------------------------------------------------
# Auslöser (ohne Netz, damit testbar)
# ----------------------------------------------------------------------
def reasons(train, lage=None):
    """Gründe für Plan B als Liste kurzer Texte, wichtigster zuerst. Leer: Plan B bleibt ausgeblendet.

    `train` ist das Ergebnis von bahn.load; `lage` das Urteil von streckenlage.load (oder None)."""
    if not train or train.get("state") in ("gone",):
        return []  # abgefahren: Umsteigen lohnt nicht mehr
    out = []
    label = train.get("label") or "Zug"
    arr = train.get("arrival") or {}
    if train.get("state") == "cancelled":
        out.append(f"{label} fällt aus")
    elif train.get("state") == "partial":
        out.append(f"{label}: Teilausfall")
    else:
        if train.get("delay", 0) >= TRIGGER_MIN:
            out.append(f"{label} +{train['delay']}")
        elif arr.get("delay", 0) >= TRIGGER_MIN:
            out.append(f"an {arr.get('name') or 'Ziel'} +{arr['delay']}")
    alerts = train.get("alerts") or []
    if any(a.get("source") == "route" and a.get("kind") == "acute" for a in alerts):
        out.append("Streckenstörung")
    elif any(a.get("level") == "high" and a.get("source") == "train" for a in alerts):
        out.append("Störung gemeldet")
    if lage and lage.get("trigger") and lage.get("text"):
        out.append(lage["text"])
    return out


def expected_delay(train):
    """Erwartete Verspätung am Ausstieg in Minuten; ein Ausfall zählt als „sehr groß“."""
    if not train:
        return 0
    if train.get("state") in ("cancelled", "partial"):
        return 999
    arr = train.get("arrival") or {}
    return max(arr.get("delay", 0), train.get("delay", 0))


# ----------------------------------------------------------------------
# Verbindungen (Transitous)
# ----------------------------------------------------------------------
def _norm(text):
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def _is_long(leg):
    if leg.get("mode") in LONG_MODES:
        return True
    cat = re.match(r"^\s*([A-Za-z]+)", str(leg.get("routeShortName") or leg.get("displayName") or ""))
    return bool(cat) and cat.group(1).upper() in LONG_CATS


def parse_itineraries(data, tz, now, own_line, own_planned):
    """Transitous-Antwort -> Verbindungen [{go, arr, rides, first_stop, long, ...}], nach Ankunft sortiert.

    `own_line` ist die Linie des Pendelzuges („RE5“), `own_planned` seine planmäßige Abfahrt: Fahrten dieses Zuges
    zählen nicht als Plan B. Verbindungen, die schon losgefahren wären (go < now), und gestrichene fallen heraus."""
    out = []
    for it in (data.get("itineraries") or []):
        try:
            go, arr = anfahrt._ts(it["startTime"], tz), anfahrt._ts(it["endTime"], tz)
        except (KeyError, ValueError):
            continue
        legs = it.get("legs") or []
        rides = [l for l in legs if l.get("mode") in anfahrt.TRANSIT_MODES]
        if not rides or any(l.get("cancelled") for l in rides):
            continue
        if go < now - timedelta(minutes=1) or go > now + timedelta(hours=MAX_WAIT_H):
            continue
        own = False
        for l in rides:
            if _norm(l.get("routeShortName")) == _norm(own_line):
                try:
                    dep = anfahrt._ts(l.get("scheduledStartTime") or l["startTime"], tz)
                except (KeyError, ValueError):
                    continue
                if abs((dep - own_planned).total_seconds()) <= 120:
                    own = True
        if own:
            continue
        # Fernverkehr: erste Fernverkehrsfahrt, sonst die erste Fahrt überhaupt
        long_leg = next((l for l in rides if _is_long(l)), None)
        first = rides[0]
        # Einstiegszug: der Fernverkehrszug, sonst die erste Fahrt auf der Schiene (Bus und Stadtbahn davor sind der
        # Zubringer), sonst die erste Fahrt überhaupt
        board = long_leg or next((l for l in rides if l.get("mode") in RAIL_MODES), None) or first
        try:
            board_dep = anfahrt._ts(board["startTime"], tz)
        except (KeyError, ValueError):
            continue
        feeder = first if first is not board else None
        out.append({"go": go, "arr": arr, "long": long_leg is not None,
                    "line": anfahrt.line_name(board), "board_dep": board_dep,
                    "board": (board.get("from") or {}).get("name") or "",
                    "feeder": anfahrt.line_name(feeder) if feeder else "",
                    "feeder_stop": (feeder.get("from") or {}).get("name") if feeder else "",
                    "transfers": int(it.get("transfers") or 0),
                    "delay": round((board_dep - anfahrt._ts(board.get("scheduledStartTime") or board["startTime"], tz))
                                   .total_seconds() / 60)})
    out.sort(key=lambda o: (o["arr"], o["go"]))
    return out


def choose(options):
    """Bis zu zwei Verbindungen: die beste mit Fernverkehr (hervorgehoben) und die schnellste insgesamt, wenn sie
    ≥ 3 min früher ankommt als jene (sonst reicht die eine). Ohne Fernverkehr: nur die schnellste."""
    if not options:
        return []
    fastest = options[0]
    ice = next((o for o in options if o["long"]), None)
    if ice is None:
        return [dict(fastest, kind="fast")]
    rows = [dict(ice, kind="ice")]
    if (ice["arr"] - fastest["arr"]) >= timedelta(minutes=3) and not fastest["long"]:
        rows.append(dict(fastest, kind="fast"))
    return rows


def _short(name):
    """„Siegburg/Bonn“ bleibt, „Bonn Hbf“ -> „Bonn Hbf“ (die Zugkarte kürzt Hbf erst bei Bedarf)."""
    return re.sub(r"\s+\(.*?\)$", "", str(name or "")).strip()


def rows_view(chosen, planned_arr, now):
    """Verbindungen -> Anzeigezeilen. `planned_arr`: planmäßige Ankunft des Pendelzuges (datetime) oder None."""
    rows = []
    for o in chosen:
        diff = round((o["arr"] - planned_arr).total_seconds() / 60) if planned_arr else None
        if o["feeder"]:
            how = f"{o['feeder']} ab {bahn_stop(o['feeder_stop'])}"
        else:
            how = ""
        rows.append({
            "kind": o["kind"], "line": o["line"], "board": _short(o["board"]), "dep": bahn.hm(o["board_dep"]),
            "arr": bahn.hm(o["arr"]), "go": bahn.hm(o["go"]), "how": how, "transfers": o["transfers"],
            "diff": diff, "diff_text": ("" if diff is None else (f"+{diff}" if diff > 0 else (f"{diff}" if diff < 0 else "±0"))),
            "wait": max(0, round((o["go"] - now).total_seconds() / 60)),
            "delay": o["delay"],
        })
    return rows


def bahn_stop(name):
    return re.sub(r"^Bonn[ ,-]+", "", str(name or "")).strip() or str(name or "")


# ----------------------------------------------------------------------
# Zusammenbau
# ----------------------------------------------------------------------
def planned_arrival(train, now, tz):
    """Planmäßige Ankunft des Pendelzuges am Ausstieg als datetime, sonst None (der Text kennt nur die Uhrzeit)."""
    arr = (train or {}).get("arrival") or {}
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(arr.get("planned") or ""))
    if not m:
        return None
    dt = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
    # Fahrt über Mitternacht oder am nächsten Tag: die Ankunft liegt nie lange vor „jetzt“
    if dt < now - timedelta(hours=6):
        dt += timedelta(days=1)
    return dt


def build(train, cfg, now, tz, home, session=None, lage=None):
    """Plan-B-Karte für `train` oder None (kein Anlass). Wirft nie einen Fehler.

    cfg: Zugeinstellung (bahn.read_config oder reise.bahn_config), home: (lat, lon) des Wetterorts."""
    why = reasons(train, lage)
    if not why:
        return None
    if lage and lage.get("tag") and not (lage.get("trigger") and lage.get("text") in why):
        why = why + [lage["tag"]]  # Etikett („Einzelfall“); löst die Lage selbst aus, steht sie schon da
    guarantee = expected_delay(train) >= GUARANTEE_MIN or (bool(lage) and lage.get("expected", 0) >= GUARANTEE_MIN)
    card = {"why": why, "guarantee": guarantee, "rows": [], "problem": ""}
    if not home or home[0] is None or not cfg.get("target"):
        card["problem"] = "Ohne Wohnort oder Ausstieg keine Verbindungen"
        return card
    anzeige = status
    anzeige.use(NAME)
    try:
        sess = anfahrt._session(session)
        was, anfahrt.logger.disabled = anfahrt.logger.disabled, True  # Ausstieg nicht ins Log (siehe reise.py)
        try:
            pos = anfahrt.resolve(sess, cfg["target"], {"places": [], "home": home})
        finally:
            anfahrt.logger.disabled = was
        if pos is None:
            raise ValueError("Ausstieg nicht gefunden")
        params = {"fromPlace": anfahrt._key(home), "toPlace": anfahrt._key(pos), "time": anfahrt._utc(now),
                  "arriveBy": "false", "numItineraries": 12, "searchWindow": 7200, "detailedLegs": "false"}
        data = anfahrt._plan(sess, params)
        planned_dt = bahn.planned_time(cfg, now, tz)
        options = parse_itineraries(data, tz, now, f"{cfg['cat']}{cfg['num']}", planned_dt)
        chosen = choose(options)
        card["rows"] = rows_view(chosen, planned_arrival(train, now, tz), now)
        if not card["rows"]:
            card["problem"] = "Keine Verbindung gefunden"
        anzeige.ok(NAME)
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.warning("Plan B: Verbindungen nicht abrufbar (%s)", type(exc).__name__)
        anzeige.fail(NAME, type(exc).__name__)
        card["problem"] = "Verbindungen nicht abrufbar"
    return card
