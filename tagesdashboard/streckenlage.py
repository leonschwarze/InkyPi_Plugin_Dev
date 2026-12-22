"""
Streckenlage (seit 1.84): Hängt nur ein einzelner Zug hinterher, oder ist die Verspätung streckenbedingt?

Plan B (planb.py) fragt dieses Modell, ob der Pendelzug wegen der Lage auf der Strecke voraussichtlich mit
mindestens 15 Minuten Verspätung ankommt, auch wenn er selbst noch pünktlich gemeldet ist.

Beobachtungen: alle Züge, die rund um den Pendelzug (bis 90 min davor, 45 min danach) vom Startbahnhof in
Richtung Ausstieg fahren. Quelle zuerst OpenBoards (die Schlüssel liegen schon in der .env des Pi), und nur
wenn das zu wenig liefert, ergänzt die öffentliche IRIS-Tafel. Jede Beobachtung:
    planned  geplante Abfahrt (datetime)        delay  Verspätung in Minuten (0 = pünktlich)
    cancelled  fällt aus                         line   Anzeigename („RE5“), ids  alle Schreibweisen der Linie
    long     Fernverkehr (ICE, IC, ...)          known  die Bahn kennt eine Ist-Zeit, oder der Zug ist schon weg

Urteil (assess), in dieser Reihenfolge:
    unklar         weniger als 2 Züge mit bekannter Ist-Zeit: das Modell sagt nichts
    ruhig          kein anderer Zug mit Verspätung ab 10 min
    streckenweit   mindestens 2 andere Züge betroffen, und entweder trifft es mehr als die Hälfte der (nach
                   Nähe zum Pendelzug gewichteten) Züge oder mindestens zwei verschiedene Linien
    linie          betroffen sind nur Züge der eigenen Linie (Umlauf, Fahrzeug): die Verspätung wird oft
                   mitgeschleppt, weil derselbe Zug in der Gegenrichtung wiederkommt
    einzelzug      ein fremder Zug (oder nur wenige) hängen, der Rest läuft: kein Grund zur Sorge

Prognose für den Pendelzug (Faustwerte, noch nicht an echten Störungen kalibriert, siehe Konstanten):
    streckenweit   gewichteter Median der Verspätungen der betroffenen Züge × CARRY_STRECKE
    linie          (Verspätung des letzten Zuges der Linie davor, bei mehr als CLOSE_MIN Abstand minus
                   BUFFER_WENDE) × CARRY_LINIE
    einzelzug      0; Ausnahme „Blockade“: ein Zug höchstens BLOCK_AHEAD_MIN davor mit mindestens
                   BLOCK_MIN Verspätung bremst den Nachfolger auf derselben Strecke (halber Wert)
    ruhig/unklar   0

Ausgelöst wird, wenn die Prognose TRIGGER_MIN erreicht. Das Modell ersetzt nicht die Meldung am Zug selbst
(planb.reasons wertet die weiter aus); es liefert zusätzlich den Anlass „Strecke“/„Vorgänger“ und, wenn Plan B
sowieso erscheint, ein Etikett („Einzelfall“, wenn nur der eigene Zug hängt).

Nie ein Netzfehler bis ins Bild: Nicht abrufbare Quellen heißen „unklar“ (das Modell schweigt), der Rest läuft.
"""

import json
import logging
import os
import re
import tempfile
import threading
import xml.etree.ElementTree as ET
from datetime import timedelta

try:
    from . import bahn, openboards, parallel, status
except ImportError:  # Tests importieren die Module ohne Paket
    import bahn
    import openboards
    import parallel
    import status

logger = logging.getLogger(__name__)

NAME = "Streckenlage"       # Name in der Statusanzeige
BACK_MIN = 90               # so weit vor dem Pendelzug beginnt das Fenster
FWD_MIN = 45                # und so weit danach endet es
AFFECTED_MIN = 10           # ab so viel Verspätung gilt ein Zug als betroffen
CANCEL_AS = 30              # ein ausgefallener Zug zählt wie so viele Minuten Verspätung
HALF_LIFE_MIN = 45          # ein Zug 45 min vom Pendelzug entfernt zählt halb so viel wie einer direkt davor
SAME_LINE_BOOST = 1.5       # Züge der eigenen Linie zählen mehr (gleiche Fahrzeuge, gleiche Fahrweise)
LONG_WEIGHT = 0.6           # Fernverkehr zählt weniger (andere Fahrweise, eigene Ursachen)
MIN_AFFECTED = 3            # „streckenweit“ ab so vielen betroffenen Zügen ... (seit 1.96)
MIN_LINES = 2               # ... oder ab zwei betroffenen Zügen auf so vielen verschiedenen Linien
MIN_OBS = 2                 # weniger bekannte Züge: „unklar“
SHARE_SYSTEM = 0.5          # Anteil betroffener Züge, ab dem die Lage „streckenweit“ ist
CARRY_STRECKE = 0.8         # so viel der Streckenverspätung bekommt der Pendelzug ab
CARRY_LINIE = 0.8           # so viel der Verspätung des Vorgängers der Linie wird mitgeschleppt
BUFFER_WENDE = 5            # Pufferzeit an der Endstelle (nur bei einem Vorgänger, der nicht dicht davor fährt)
CLOSE_MIN = 45              # „dicht davor“: gleiche Fahrstraße, die Verspätung wird ohne Puffer weitergegeben
LINE_BACK_MIN = 130         # ein Vorgänger der Linie zählt höchstens so weit zurück (ein Umlauf)
BLOCK_AHEAD_MIN = 25        # „Blockade“: Zug höchstens so lange vor dem Pendelzug ...
BLOCK_MIN = 20              # ... mit mindestens so viel Verspätung
TRIGGER_MIN = 15            # Prognose ab hier löst Plan B aus (wie planb.TRIGGER_MIN)
LOG_FILE = "tagesdashboard_streckenlage.json"   # Kalibrierlog (seit 1.88), liegt neben InkyPis device.json
LOG_KEEP_DAYS = 90
LONG_CATS = {"ICE", "IC", "EC", "ECE", "TGV", "RJ", "RJX", "NJ"}
MIN_FROM_OB = 3             # liefert OpenBoards weniger bekannte Züge, ergänzt IRIS
NOT_RATED = {"verdict": "unklar", "expected": 0, "trigger": False, "text": "", "tag": "", "n": 0, "affected": 0,
             "median": 0}


def _norm(text):
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def _is_long(cat):
    return _norm(cat) in LONG_CATS


# ----------------------------------------------------------------------
# Modell (ohne Netz, damit testbar)
# ----------------------------------------------------------------------
def _weight(o, planned_dt, own_key):
    minutes = abs((o["planned"] - planned_dt).total_seconds()) / 60
    w = 0.5 ** (minutes / HALF_LIFE_MIN)
    if own_key and own_key in o["ids"]:
        w *= SAME_LINE_BOOST
    if o["long"]:
        w *= LONG_WEIGHT
    return w


def _eff(o):
    return CANCEL_AS if o["cancelled"] else o["delay"]


def _wmedian(items):
    """Gewichteter Median von (Wert, Gewicht)."""
    items = sorted(items)
    half = sum(w for _, w in items) / 2
    acc = 0.0
    for v, w in items:
        acc += w
        if acc >= half:
            return v
    return items[-1][0] if items else 0


def _merge_coupled(items):
    """Gekoppelte Fernzüge (zwei Zugnummern, gleiche Abfahrtsminute, gleiche Verspätung/gleicher Ausfall) zählen einmal
    (seit 1.98: ICE 1022 und ICE 2812 waren ein Zug und wurden doppelt gezählt)."""
    seen, out = set(), []
    for o in items:
        if not o["long"]:
            out.append(o)
            continue
        k = (o["planned"].strftime("%Y%m%d%H%M"), o["delay"], bool(o["cancelled"]), bool(o["long"]))
        if k in seen:
            continue
        seen.add(k)
        out.append(o)
    return out


def assess(obs, own_line, planned_dt, own=None):
    """Urteil über die Lage. `obs`: Beobachtungen ANDERER Züge; `own_line`: Linie des Pendelzuges („RE5“);
    `own`: {"delay": min, "cancelled": bool} des Pendelzuges, wenn bekannt (nur für das Etikett)."""
    own_key = _norm(own_line)
    known = _merge_coupled([o for o in obs if o["known"]])
    n = len(known)
    own_hit = bool(own) and (own.get("cancelled") or own.get("delay", 0) >= AFFECTED_MIN)
    if n < MIN_OBS:
        return dict(NOT_RATED, n=n)
    aff = [o for o in known if o["cancelled"] or o["delay"] >= AFFECTED_MIN]
    out = {"n": n, "affected": len(aff), "median": 0, "expected": 0, "trigger": False, "text": "", "tag": "",
           "verdict": "ruhig"}
    if not aff:
        if own_hit:
            out["tag"] = "Einzelfall"
        return out
    w_all = sum(_weight(o, planned_dt, own_key) for o in known)
    w_aff = sum(_weight(o, planned_dt, own_key) for o in aff)
    share = w_aff / w_all if w_all else 0
    lines = {o["line"] for o in aff}
    # „zwei Linien“ zählt nur für Nahverkehr: ein Fernzug plus ein leicht verspäteter Regionalzug ist keine Streckenlage
    local_lines = {o["line"] for o in aff if not o["long"]}
    out["median"] = round(_wmedian([(_eff(o), _weight(o, planned_dt, own_key)) for o in aff]))
    out["lines"] = sorted(str(x) for x in lines)
    if (len(aff) >= MIN_AFFECTED and share >= SHARE_SYSTEM) or (len(aff) >= 2 and len(local_lines) >= MIN_LINES):
        out["verdict"] = "streckenweit"
        out["expected"] = round(out["median"] * CARRY_STRECKE)
        out["tag"] = "Strecke betroffen"
        out["text"] = f"Strecke: {len(aff)} von {n} Zügen +{out['median']}"
    elif all(own_key in o["ids"] for o in aff):
        out["verdict"] = "linie"
        # der letzte Zug der Linie vor dem Pendelzug, höchstens ein Umlauf zurück
        before = [o for o in aff if o["planned"] < planned_dt
                  and (planned_dt - o["planned"]) <= timedelta(minutes=LINE_BACK_MIN)]
        if before:
            last = max(before, key=lambda o: o["planned"])
            close = (planned_dt - last["planned"]) <= timedelta(minutes=CLOSE_MIN)
            out["expected"] = max(0, round((_eff(last) - (0 if close else BUFFER_WENDE)) * CARRY_LINIE))
            out["text"] = f"Vorgänger {last['line']} +{_eff(last)}"
        out["tag"] = "Linie betroffen"
    else:
        out["verdict"] = "einzelzug"
        ahead = [o for o in aff if timedelta(0) < planned_dt - o["planned"] <= timedelta(minutes=BLOCK_AHEAD_MIN)
                 and _eff(o) >= BLOCK_MIN]
        if ahead:
            worst = max(ahead, key=_eff)
            out["expected"] = round(_eff(worst) * 0.5)
            out["text"] = f"Zug davor +{_eff(worst)}"
        elif own_hit:
            out["tag"] = "Einzelfall"
    out["trigger"] = out["expected"] >= TRIGGER_MIN
    return out


# ----------------------------------------------------------------------
# Beobachtungen aus OpenBoards
# ----------------------------------------------------------------------
def observations_openboards(boards, target_eva, planned_dt, now, tz):
    """`boards`: Antworten von openboards.fetch("departures", ...) -> Beobachtungen in Richtung Ausstieg."""
    seen = {}
    for data in boards:
        name_of = openboards.names(data)
        for e in data.get("departures") or []:
            if not e.get("timeSchedule"):
                continue
            try:
                p = openboards.parse(e, name_of, tz)
            except (ValueError, KeyError, TypeError):
                continue
            via = set(p["via_evas"])
            toward = str(target_eva) in {str(x) for x in via} or str(p["dest_eva"]) == str(target_eva)
            if not toward:
                continue
            tr = e.get("transport") or {}
            cat = tr.get("category") or ""
            line = (tr.get("line") or {}).get("name") or tr.get("journeyDescription") or f"{cat}{tr.get('journeyNumber') or ''}"
            if _is_long(cat) and tr.get("journeyDescription"):
                line = tr["journeyDescription"]   # IC 5107 statt „RE1“, ICE 822 statt „40“ (seit 1.99)
            key = (e.get("journeyId") or line, p["planned"].strftime("%Y%m%d%H%M"))
            delay = 0 if p["cancelled"] else max(0, round((p["actual"] - p["planned"]).total_seconds() / 60))
            seen[key] = {"planned": p["planned"], "delay": delay, "cancelled": p["cancelled"],
                         "line": _display(line), "ids": openboards.idents(e), "long": _is_long(cat) or _is_long(line[:3]),
                         "known": p["realtime"] or p["planned"] <= now, "source": "OpenBoards",
                         "causes": causes_of(openboards.messages(e, data.get("messages")))}
    return list(seen.values())


def causes_of(msgs):
    """Meldungen im Format von bahn.find_messages / openboards.messages -> Ursachen [{k, c, text}] (seit 1.120):
    Verspätungsgründe (k „d“), Qualität (q) und Störungstexte (h, r). Erledigte (pr 4) und gelöschte entfallen."""
    out = []
    for m in msgs or []:
        try:
            if m.get("pr") == "4" or m.get("del") == "1" or m.get("t") not in ("d", "q", "h", "r"):
                continue
            code = m.get("c") or ""
            if m["t"] in ("d", "q"):
                text = bahn.CODES.get(int(code), "") if code.isdigit() else ""
                text = text or (f"Code {code}" if code else "")
            else:
                text = bahn.clean(m.get("ext") or "")[:100]
            if text and not any(o["k"] == m["t"] and o["c"] == code and o["text"] == text for o in out):
                out.append({"k": m["t"], "c": code, "text": text})
        except (ValueError, TypeError, KeyError):
            continue
    return out[:6]


def _display(line):
    return re.sub(r"\s+", "", str(line or "")) or "Zug"


# ----------------------------------------------------------------------
# Beobachtungen aus der öffentlichen IRIS-Tafel
# ----------------------------------------------------------------------
def observations_iris(plan_xmls, changes_xml, planned_dt, target, now, tz):
    """Sollfahrpläne (Stunden um den Pendelzug) + fchg des Startbahnhofs -> Beobachtungen in Richtung `target`."""
    changed, why = {}, {}
    if changes_xml:
        for s in ET.fromstring(changes_xml).iter("s"):
            dp = s.find("dp")
            if dp is not None and (dp.get("ct") or dp.get("cs") == "c"):
                changed[s.get("id")] = (dp.get("ct"), dp.get("cs") == "c")
            if dp is not None:
                msgs = [{k: m.get(k) or "" for k in ("id", "t", "c", "ext", "pr", "del")} for m in s.iter("m")]
                why[s.get("id")] = causes_of(msgs)
    want = bahn.short_name(target).lower()
    lo, hi = planned_dt - timedelta(minutes=BACK_MIN), planned_dt + timedelta(minutes=FWD_MIN)
    seen = {}
    for xml in plan_xmls:
        for s in ET.fromstring(xml).iter("s"):
            dp, tl = s.find("dp"), s.find("tl")
            if dp is None or not dp.get("pt"):
                continue
            if want not in [bahn.short_name(p).lower() for p in (dp.get("ppth") or "").split("|")]:
                continue
            try:
                planned = bahn.iris_time(dp.get("pt"), tz)
            except ValueError:
                continue
            if not (lo <= planned <= hi):
                continue
            cat = (tl.get("c") if tl is not None else "") or ""
            num = (tl.get("n") if tl is not None else "") or ""
            lname = dp.get("l") or f"{cat}{num}"
            ids = {_norm(lname), _norm(cat + lname), _norm(cat + num)}
            delay, cancelled, has_ist = 0, False, False
            ch = changed.get(s.get("id"))
            if ch:
                ct, cancelled = ch
                if ct:
                    try:
                        delay = max(0, round((bahn.iris_time(ct, tz) - planned).total_seconds() / 60))
                        has_ist = True
                    except ValueError:
                        pass
            seen[s.get("id")] = {"planned": planned, "delay": 0 if cancelled else delay, "cancelled": cancelled,
                                 "line": _display(lname), "cat": cat, "ids": ids, "long": _is_long(cat),
                                 "known": has_ist or cancelled or planned <= now, "source": "IRIS",
                                 "causes": why.get(s.get("id"), [])}
    return list(seen.values())


# ----------------------------------------------------------------------
# Laden (Netz)
# ----------------------------------------------------------------------
def _from_openboards(session, cfg, planned_dt, now, tz, cid, key, srcs):
    eva, _ = bahn.station(session, srcs, cfg["station"])
    t_eva, _ = bahn.station(session, srcs, cfg["target"])
    boards, errors = [], 0
    # Das Fenster einer Tafel ist 30 min lang: 90 min davor, der eigene Zug selbst und 45 min danach
    offsets = (-BACK_MIN, -BACK_MIN + 30, -BACK_MIN + 60, 25)
    results = parallel.abbilden(lambda offset: openboards.fetch(session, "departures", eva,
                                                                planned_dt + timedelta(minutes=offset), cid, key), offsets)
    for offset, (board, exc) in zip(offsets, results):
        if exc is None:
            boards.append(board)
        elif not isinstance(exc, RuntimeError):
            raise exc
        else:
            errors += 1
            logger.info("Streckenlage: OpenBoards-Fenster %+d min nicht abrufbar (%s)", offset, exc)
    if errors == 4:
        raise RuntimeError("OpenBoards nicht abrufbar")
    return observations_openboards(boards, t_eva, planned_dt, now, tz)


def _from_iris(session, cfg, planned_dt, now, tz):
    srcs = bahn.sources()
    eva, _ = bahn.station(session, srcs, cfg["station"])
    slots = [(planned_dt + timedelta(hours=h)).strftime("%y%m%d%H") for h in (-2, -1, 0, 1)]
    paths = [f"plan/{eva}/{slot[:6]}/{slot[6:]}" for slot in slots] + [f"fchg/{eva}"]
    results = parallel.abbilden(lambda path: bahn.fetch(session, srcs, path), paths)
    for _, exc in results:
        if exc is not None and not isinstance(exc, RuntimeError):
            raise exc
    plans = [raw for raw, exc in results[:-1] if exc is None]
    if not plans:
        raise RuntimeError("IRIS nicht abrufbar")
    changes = results[-1][0]
    return observations_iris(plans, changes, planned_dt, cfg["target"], now, tz)


def collect(session, cfg, planned_dt, now, tz, client_id=None, api_key=None):
    """Beobachtungen aller Züge in Richtung Ausstieg: OpenBoards zuerst, IRIS nur als Ergänzung."""
    obs, srcs = [], bahn.sources()
    if client_id and api_key:
        try:
            obs = _from_openboards(session, cfg, planned_dt, now, tz, client_id, api_key, srcs)
        except (RuntimeError, ValueError, KeyError, TypeError) as exc:
            logger.info("Streckenlage: OpenBoards nicht nutzbar (%s)", exc)
    if sum(1 for o in obs if o["known"]) < MIN_FROM_OB:
        try:
            extra = _from_iris(session, cfg, planned_dt, now, tz)
        except (RuntimeError, ET.ParseError, ValueError) as exc:
            logger.info("Streckenlage: IRIS nicht nutzbar (%s)", exc)
            extra = []
        have = {(o["line"], o["planned"].strftime("%H%M")) for o in obs}
        obs += [o for o in extra if (o["line"], o["planned"].strftime("%H%M")) not in have]
    return obs


def load(session, cfg, planned_dt, now, tz, train, client_id=None, api_key=None, collected=None, observe=None):
    """Urteil über die Strecke für den Pendelzug `train` (Ergebnis von bahn.load). Wirft nie einen Fehler;
    ohne Daten kommt „unklar“ zurück (dann entfällt nur dieser Teil von Plan B).

    collected (seit 1.109): Funktion, die ein schon laufendes collect abholt.
    observe (seit 1.112): Funktion, der die anderen Züge übergeben werden (stilles Mitschreiben, Fehler egal)."""
    if not cfg.get("target") or not cfg.get("station"):
        return dict(NOT_RATED)
    status.use(NAME)
    try:
        obs = collected() if collected else collect(session, cfg, planned_dt, now, tz, client_id, api_key)
        own_key = _norm(f"{cfg.get('cat', '')}{cfg.get('num', '')}")
        # der Pendelzug selbst gehört nicht zu den „anderen“ Zügen (gleiche Linie, gleiche Minute)
        others = [o for o in obs if not (own_key in o["ids"]
                                         and abs((o["planned"] - planned_dt).total_seconds()) <= 120)]
        own = None
        if train and train.get("state") not in (None, "unknown"):
            arr = train.get("arrival") or {}
            own = {"delay": max(train.get("delay", 0), arr.get("delay", 0)),
                   "cancelled": train.get("state") in ("cancelled", "partial")}
        res = assess(others, own_key, planned_dt, own)
        if observe:
            try:
                observe(others)
            except Exception:  # Zusatz: nie das Urteil verlieren
                logger.info("Streckenlage: Mitschreiben fehlgeschlagen")
        status.ok(NAME)
        # seit 1.97: welche Züge zählen? (Verspätete und ausgefallene, damit ein Wert wie +84 nachvollziehbar ist)
        for o in sorted(others, key=lambda x: x["planned"]):
            if o["cancelled"] or o["delay"] >= AFFECTED_MIN:
                logger.info("Streckenlage: betroffen %s %s %s (%s, Tafel %s)", o["line"], f"{o['planned']:%H:%M}",
                            "fällt aus" if o["cancelled"] else f"+{o['delay']}", o["source"], cfg.get("station"))
        logger.info("Streckenlage: %s (%d Züge, %d betroffen, Prognose +%d)", res["verdict"], res["n"],
                    res["affected"], res["expected"])
        return res
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.warning("Streckenlage nicht auswertbar (%s)", type(exc).__name__)
        status.fail(NAME, type(exc).__name__)
        return dict(NOT_RATED)


# ---- Kalibrierlog (seit 1.88) ----------------------------------------------------------------------------------
# Jeder Lauf mit Pendelzug hält fest, was das Modell erwartet (`pred`) und was der Zug tatsächlich meldet. Daraus
# lassen sich CARRY_STRECKE & Co. später am eigenen Pendelweg eichen (dev/streckenlage_auswerten.py). Alles bleibt
# auf dem Gerät; es stehen nur Zugnummer, Zeiten und Zahlen darin.

def log_path(device_config):
    """Datei neben InkyPis device.json; ohne InkyPi-Konfiguration im Temp-Ordner."""
    cfg = getattr(device_config, "config_file", None)
    base = os.path.dirname(cfg) if isinstance(cfg, str) and cfg else tempfile.gettempdir()
    return os.path.join(base, LOG_FILE)


def _log_read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def log_record(path, cfg, planned_dt, now, tz, lage, train):
    """Trägt den Stand dieses Laufs ein (ein Eintrag je Tag und Zug, der letzte Lauf überschreibt den Beobachtungsteil,
    die erste Prognose bleibt als `pred_first` erhalten). Wirft nie."""
    try:
        if not lage or lage.get("verdict") in (None, "unklar") or not train:
            return False
        arr = train.get("arrival") or {}
        key = f"{planned_dt:%Y-%m-%d} {cfg.get('cat', '')}{cfg.get('num', '')} {planned_dt:%H:%M}"
        data = _log_read(path)
        e = data.get(key) or {"first": f"{now:%H:%M}", "pred_first": lage.get("expected", 0), "runs": 0}
        e.update({
            "last": f"{now:%H:%M}", "runs": e.get("runs", 0) + 1,
            "verdict": lage.get("verdict"), "pred": lage.get("expected", 0), "n": lage.get("n", 0),
            "affected": lage.get("affected", 0), "median": lage.get("median"),
            "dep": train.get("delay", 0), "arr": arr.get("delay", 0),
            "cancelled": train.get("state") in ("cancelled", "partial"),
            "before_min": round((planned_dt - now).total_seconds() / 60),
        })
        data[key] = e
        cutoff = (now - timedelta(days=LOG_KEEP_DAYS)).strftime("%Y-%m-%d")
        data = {k: v for k, v in data.items() if k[:10] >= cutoff}
        tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, path)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        return True
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.info("Streckenlage-Log nicht geschrieben (%s)", type(exc).__name__)
        return False
