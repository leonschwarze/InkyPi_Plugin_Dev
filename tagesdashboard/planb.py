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

Zwei Stufen (seit 1.102): Bei „weichen“ Auslösern (Verspätung am Zug oder Prognose der Streckenlage, ohne Ausfall, Teilausfall,
gemeldete Streckenstörung oder Sperrung) zeigt Plan B früh nur eine Vorwarnung (kleine Zeile neben der Zugkarte). Zum
Entscheidungszeitpunkt – 30 min vor der planmäßigen Abfahrt oder 5 min vor „spätestens los“ der sicheren Alternative,
je nachdem, was früher liegt – entscheidet die erwartete Verspätung: ab 20 min (Mobilitätsgarantie) erscheint die volle
Plan-B-Karte, darunter die Empfehlung „Zug nehmen“. Der Trend (steigt, stabil, sinkt) kommt aus den Werten der letzten
Läufe und steht in beiden Texten. Harte Auslöser zeigen Plan B wie bisher sofort.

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

QR-Code (seit 1.86, Schalter `trainPlanBQr`, Standard an): Unter den Zeilen steht ein QR-Code, der die Verbindungssuche
der Bahn (bahn.de, öffnet auf dem Handy den DB Navigator, wenn er installiert ist) mit Start, Ziel und Abfahrt der
ersten Zeile vorbelegt. Er führt NICHT zu genau dieser Verbindung: Deren Kennung vergibt die Bahn selbst, Transitous
kennt sie nicht. Die Suche zeigt die Verbindungen der Bahn ab dieser Zeit; der ICE steht dort in der Regel oben.
Start ist der Bahnhof, an dem man in den ersten Zug steigt (nicht das Zuhause), Ziel der Ausstieg aus den Einstellungen.
Fehlt eine Bahnhofsnummer (EVA), entfällt der Code still – die Karte bleibt wie bisher.
"""

import json
import logging
import os
import re
import time
from datetime import timedelta
from urllib.parse import quote

try:
    from . import anfahrt, bahn, livestream, status, streckenlage
except ImportError:  # Tests importieren die Module ohne Paket
    import anfahrt
    import bahn
    import livestream
    import status
    import streckenlage

logger = logging.getLogger(__name__)

NAME = "Plan B"            # Name in der Statusanzeige
TRIGGER_MIN = 15           # ab so vielen Minuten Verspätung (am Zug oder laut Streckenlage) zeigt die Karte Plan B
GUARANTEE_MIN = 20         # Mobilitätsgarantie der Bahn
LONG_MODES = {"HIGHSPEED_RAIL", "LONG_DISTANCE", "NIGHT_RAIL"}
RAIL_MODES = {"RAIL", "REGIONAL_RAIL", "REGIONAL_FAST_RAIL", "HIGHSPEED_RAIL", "LONG_DISTANCE", "NIGHT_RAIL", "SUBURBAN"}
LONG_CATS = {"ICE", "IC", "EC", "ECE", "TGV", "RJ", "RJX", "NJ"}
MAX_ROWS = 3               # so viele Verbindungen zeigt die volle Karte höchstens (seit 1.103)
THIRD_WITHIN_MIN = 45      # die dritte Verbindung kommt höchstens so viele Minuten nach der ersten an (seit 1.103)
MAX_WAIT_H = 3             # Verbindungen, die später als so viele Stunden ab jetzt starten, zählen nicht
BAHN_SUCHE = "https://www.bahn.de/buchung/fahrplan/suche"   # Verbindungssuche; Start, Ziel und Zeit stehen im Fragment
QR_PRE_MIN = 1             # Suche beginnt so viele Minuten vor der planmäßigen Abfahrt, damit der Zug sicher dabei ist
RISK_MIN = 5               # ab so vielen Minuten Risikozuschlag zeigt die Zeile ein Risiko (seit 1.88)
RATE_STATIONS = 2          # so viele weitere Einstiegsbahnhöfe wertet Plan B zusätzlich aus (je ein Streckenlage-Lauf)
RATE_OPTIONS = 6           # nur die ersten Verbindungen nach Ankunft bekommen eine Lage für ihren Einstieg
RECOVER_MIN = 20           # ab so vielen Minuten vor der Abfahrt zählt der Live-Wert des eigenen Zuges mehr als die Lage (1.96)
RECOVER_DELAY = 5          # „pünktlich“ für diese Regel: unter so vielen Minuten Verspätung am Start und am Ausstieg


DECIDE_MIN = 30            # Entscheidungszeitpunkt: so viele Minuten vor der planmäßigen Abfahrt (seit 1.102) ...
DECIDE_BEFORE_GO = 5       # ... oder so viele Minuten vor „spätestens los“ der sicheren Alternative, wenn das früher liegt
TREND_STEP = 3             # ab so vielen Minuten Unterschied zum Wert vor ca. 15 min steigt oder sinkt die Verspätung
TREND_BACK = (8, 30)       # Vergleichswert: mindestens so alt und höchstens so alt (Minuten), möglichst ca. 15 min
VERLAUF_FILE = "tagesdashboard_verlauf.jsonl"   # Verlauf je Lauf für spätere Auswertung (seit 1.102), neben device.json
VERLAUF_MAX = 1_500_000    # Bytes; darüber werden die ältesten Zeilen verworfen

_HIST = {}                 # Zug (Datum, Abfahrt, Linie) -> [(Zeit, erwartete Verspätung)], nur im Speicher


def read_config(flag):
    return bool(flag("trainPlanB"))


def read_recover(opt):
    """Werte der Regel „pünktlicher Zug überstimmt die Lage“ (seit 1.96): (Minuten vor Abfahrt, Verspätungsgrenze).
    Einstellungen `planbRecoverMin` (0–120, Standard 20) und `planbRecoverDelay` (1–30, Standard 5); Unsinn = Standard."""
    def num(key, default, lo, hi):
        text = str(opt(key) or "").strip()
        return min(max(int(text), lo), hi) if text.isdigit() else default
    return (num("planbRecoverMin", RECOVER_MIN, 0, 120), num("planbRecoverDelay", RECOVER_DELAY, 1, 30))


def read_qr(flag):
    """QR-Code unter den Plan-B-Zeilen (seit 1.86)."""
    return bool(flag("trainPlanBQr"))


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


def confirmed_on_time(train, planned_dt, now, recover_min=RECOVER_MIN, recover_delay=RECOVER_DELAY):
    """Fährt der eigene Zug laut Live-Daten pünktlich und steht die Abfahrt kurz bevor? (seit 1.96)

    Dann zählt sein eigener Wert mehr als die Schätzung aus der Lage auf der Strecke: Die Lage rechnet mit der
    Verspätung anderer Züge, der eigene Zug hat kurz vor der Abfahrt aber meist schon seine echte Zeit. Voraussetzung:
    Live-Daten vorhanden (Zustand „pünktlich“ oder „leicht“, nicht „unbekannt“), unter RECOVER_DELAY Minuten
    Verspätung am Start und, wenn bekannt, am Ausstieg, und die Abfahrt liegt höchstens RECOVER_MIN Minuten voraus."""
    if not train or planned_dt is None or train.get("state") not in ("ok", "slight"):
        return False
    if train.get("delay", 0) >= recover_delay or (train.get("arrival") or {}).get("delay", 0) >= recover_delay:
        return False
    return (planned_dt - now) <= timedelta(minutes=recover_min)


def alert_kind(train):
    """Gemeldete Streckenstörung („route“) oder rote Zugmeldung („train“) am Zug, sonst None (seit 1.102)."""
    for a in (train or {}).get("alerts") or []:
        if a.get("source") == "route" and a.get("kind") == "acute":
            return "route"
        if a.get("level") == "high" and a.get("source") == "train":
            return "train"
    return None


def is_hard(train, closure=None):
    """Harte Auslöser zeigen Plan B sofort (seit 1.102): jede Sperrung, Ausfall und Teilausfall. Alles andere ist
    „weich“ und läuft zweistufig: Verspätung, Prognose der Lage und (auf Leons Wunsch) auch eine gemeldete
    Streckenstörung bzw. rote Zugmeldung, die zuerst nur als Vorwarnung erscheint."""
    if closure:
        return True
    return (train or {}).get("state") in ("cancelled", "partial")


def effective_delay(train, lage=None):
    """Erwartete Verspätung am Ziel in Minuten aus Zug und Streckenlage (ohne den Wert 999 für Ausfälle)."""
    train = train or {}
    arr = train.get("arrival") or {}
    value = max(train.get("delay", 0), arr.get("delay", 0))
    if lage and lage.get("trigger"):
        value = max(value, lage.get("expected", 0))
    return value


def remember_value(key, now, value):
    """Merkt den Wert dieses Laufs für den Trend (höchstens 3 Stunden, nur im Speicher)."""
    hist = _HIST.setdefault(key, [])
    if hist and abs((now - hist[-1][0]).total_seconds()) < 60:
        hist[-1] = (now, value)
    else:
        hist.append((now, value))
    cut = now - timedelta(hours=3)
    _HIST[key] = [h for h in hist if h[0] >= cut]
    if len(_HIST) > 20:   # alte Züge vergessen
        for k in sorted(_HIST, key=lambda k: _HIST[k][-1][0])[:-10]:
            _HIST.pop(k, None)


def trend(key, now, value):
    """(Wort, Vorwert): „steigt“, „stabil“ oder „sinkt“ gegenüber dem Lauf vor ca. 15 min; (None, None) ohne
    Vergleichswert. Vorwert ist die erwartete Verspätung damals."""
    lo, hi = TREND_BACK
    old = [(abs((now - t).total_seconds() / 60 - 15), v) for t, v in _HIST.get(key, [])
           if lo <= (now - t).total_seconds() / 60 <= hi]
    if not old:
        return None, None
    prev = min(old)[1]
    if value - prev >= TREND_STEP:
        return "steigt", prev
    if prev - value >= TREND_STEP:
        return "sinkt", prev
    return "stabil", prev


def decision_time(planned_dt, go):
    """Entscheidungszeitpunkt: 30 min vor der Abfahrt oder 5 min vor „spätestens los“ der Alternative (früherer Wert)."""
    t = planned_dt - timedelta(minutes=DECIDE_MIN)
    if go is not None:
        t = min(t, go - timedelta(minutes=DECIDE_BEFORE_GO))
    return t


def note_card(stage, train, planned_dt, value, trend_word, prev, decision, go, lage=None):
    """Kleine Karte der Stufen „Vorwarnung“ (warn) und „Zug nehmen“ (take), steht neben der Zugkarte (seit 1.102).
    Kurze Zeilen (die Spalte ist bei 800×480 nur ~36 Zeichen breit); der Zug steht schon in der Zugkarte darüber."""
    if stage == "warn":
        lead = "Strecke wackelt" if (lage and lage.get("trigger") and value == lage.get("expected")) else "Verspätung"
        kind = alert_kind(train)
        if kind:
            first = "Streckenstörung gemeldet" if kind == "route" else "Störung gemeldet"
            first += f" · bisher +{value}" if value else ""
        else:
            first = f"{lead}: Prognose +{value}"
        lines = [first, f"Trend {trend_word}" if trend_word else "Trend noch offen"]
        lines[1] += f" · Entscheidung {bahn.hm(decision)}"
        if go is not None:
            lines.append(f"Alternative: spätestens los {bahn.hm(go)}")
        return {"stage": "warn", "badge": "Vorwarnung", "head": "Plan B bereit halten", "lines": lines}
    if trend_word == "sinkt" and prev is not None:
        trend_line = f"Verspätung sinkt (zuvor +{prev})"
    elif trend_word == "steigt" and prev is not None:
        trend_line = f"Verspätung steigt (zuvor +{prev})"
    elif value < TRIGGER_MIN and alert_kind(train):
        trend_line = "Meldung, Zug aber ohne Verspätung" if not value else f"Meldung, Zug nur +{value}"
    else:
        trend_line = "Verspätung stabil" if trend_word else f"Verspätung +{value}"
    return {"stage": "take", "badge": "Zug nehmen", "head": "Umsteigen lohnt nicht",
            "lines": [trend_line, (f"Zugbindung erst ab {GUARANTEE_MIN} min" if own_kind(train) == "long"
                                  else f"Garantie erst ab {GUARANTEE_MIN} min")]}


def verlauf_path(device_config):
    cfg = getattr(device_config, "config_file", None)
    if isinstance(cfg, str) and cfg:
        return os.path.join(os.path.dirname(cfg), VERLAUF_FILE)
    return None


def record_run(path, train, cfg, planned_dt, now, lage=None, stage=None, trend_word=None):
    """Hängt eine Zeile je Lauf an (JSON, eine Zeile): Verspätungen, Lage, Meldungsarten und Stufe. Grundlage für eine
    spätere Auswertung (z. B. ob die Prognose zur echten Ankunft passt). Wirft nie; ohne Pfad passiert nichts."""
    if not path or not train:
        return False
    try:
        arr = train.get("arrival") or {}
        row = {"t": now.strftime("%Y-%m-%d %H:%M"), "zug": f"{cfg.get('cat', '')}{cfg.get('num', '')}",
               "ab": planned_dt.strftime("%H:%M"), "min_vor": round((planned_dt - now).total_seconds() / 60),
               "zustand": train.get("state"), "d_start": train.get("delay", 0), "d_ziel": arr.get("delay", 0),
               "lage": (lage or {}).get("verdict"), "prognose": (lage or {}).get("expected"),
               "n": (lage or {}).get("n"), "betroffen": (lage or {}).get("affected"),
               "wert": effective_delay(train, lage), "trend": trend_word, "stufe": stage,
               "meldungen": [f"{a.get('source')}/{a.get('kind')}/{a.get('level')}" for a in (train.get("alerts") or [])][:6]}
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        if os.path.getsize(path) > VERLAUF_MAX:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()
            keep = lines[len(lines) * 2 // 5:]
            tmp = f"{path}.{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.writelines(keep)
            os.replace(tmp, path)
        return True
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.info("Plan-B-Verlauf nicht geschrieben (%s)", type(exc).__name__)
        return False


def expected_delay(train):
    """Erwartete Verspätung am Ausstieg in Minuten; ein Ausfall zählt als „sehr groß“."""
    if not train:
        return 0
    if train.get("state") in ("cancelled", "partial"):
        return 999
    arr = train.get("arrival") or {}
    return max(arr.get("delay", 0), train.get("delay", 0))


def head_title(train, lage=None):
    """Überschrift der Karte (seit 1.87): „Streckenstörung“ nur bei echter Streckenlage (gemeldete Streckenstörung
    oder Urteil „streckenweit“), sonst nach dem Anlass „Zugausfall“, „Teilausfall“ oder „Verspätung“."""
    train = train or {}
    alerts = train.get("alerts") or []
    if (lage and lage.get("verdict") == "streckenweit") or any(
            a.get("source") == "route" and a.get("kind") == "acute" for a in alerts):
        return "Streckenstörung"
    if train.get("state") == "cancelled":
        return "Zugausfall"
    if train.get("state") == "partial":
        return "Teilausfall"
    return "Verspätung"


def head_plan(train, planned_dt):
    """Kopfzeile rechts: „geplanter RE 5 / 8:04 · jetzt +22“ (oder „fällt aus“, „Teilausfall“)."""
    train = train or {}
    text = f"geplanter {train.get('label') or 'Zug'}"
    if planned_dt is not None:
        text += f" / {bahn.hm(planned_dt)}"
    state = train.get("state")
    delay = train.get("delay", 0)
    if state == "cancelled":
        return text + " · fällt aus"
    if state == "partial":
        return text + " · Teilausfall"
    if delay > 0:
        return text + f" · jetzt +{delay}"
    arr_delay = (train.get("arrival") or {}).get("delay", 0)
    return text + (f" · Ankunft +{arr_delay}" if arr_delay > 0 else "")


def own_kind(train, cfg=None):
    """„long“ (Fernverkehr: ICE, IC, EC …) oder „regional“ für den eigenen Zug, nach der Gattung in der Zugzeile (seit 1.103).
    Im Fernverkehr gibt es die Mobilitätsgarantie nicht, dort wird ab 20 min nur die Zugbindung aufgehoben."""
    text = str((train or {}).get("label") or (cfg or {}).get("cat") or "")
    cat = re.match(r"^\s*([A-Za-z]+)", text)
    return "long" if cat and cat.group(1).upper() in LONG_CATS else "regional"


def rights(train, lage, closure, cfg=None):
    """Block „Was jetzt gilt“ der vollen Karte (seit 1.103) oder None.

    Er steht nur, wenn am Ziel mindestens GUARANTEE_MIN min Verspätung zu erwarten sind oder der Zug ausfällt, und nie bei
    geplanten Sperrungen (Baumaßnahmen sind ausgenommen). Fernverkehr: Zugbindung aufgehoben, das Ticket gilt in allen
    Fernzügen der Strecke. Regionalverkehr: Mobilitätsgarantie, IC/ICE ohne Aufpreis. Zeilen als (vorher, fett, nachher)."""
    if closure:
        return None
    if not (expected_delay(train) >= GUARANTEE_MIN or (bool(lage) and lage.get("expected", 0) >= GUARANTEE_MIN)):
        return None
    state = (train or {}).get("state")
    when = " (Zug fällt aus)" if state == "cancelled" else (" (Teilausfall)" if state == "partial" else f" (ab {GUARANTEE_MIN} min)")
    if own_kind(train, cfg) == "long":
        return {"kind": "long", "lines": [("", "Zugbindung aufgehoben", when),
                                           ("Ticket gilt in ", "allen Fernzügen", " der Strecke")]}
    return {"kind": "regional", "lines": [("", "Mobilitätsgarantie greift", when),
                                           ("", "IC/ICE", " ohne Aufpreis nutzbar")]}


def detail_text(why, train, title):
    """Lage-Zeile unter den Verbindungen: die Gründe ohne das, was schon in der Kopfzeile steht
    (Zug mit Verspätung/Ausfall, Überschrift)."""
    label = (train or {}).get("label") or "Zug"
    skip = {title, "Streckenstörung"} if title == "Streckenstörung" else {title}
    if title == "Streckenstörung":
        skip.add("Strecke betroffen")
    out = [w for w in why if w not in skip and not w.startswith(f"{label} ")]
    return " · ".join(out)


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


def train_name(leg):
    """Name der Fahrt für die Karte. Fernverkehr heißt nach der Zugnummer („ICE 822“), nicht nach der Liniennummer
    („40“), die im Alltag kaum benutzt wird (seit 1.99); sonst wie bisher `anfahrt.line_name`."""
    if not _is_long(leg):
        return anfahrt.line_name(leg)
    short = str(leg.get("routeShortName") or leg.get("displayName") or "").strip()
    trip = re.sub(r"\D", "", str(leg.get("tripShortName") or ""))
    cat = re.match(r"^\s*([A-Za-z]+)", short)
    cat = cat.group(1).upper() if cat and cat.group(1).upper() in LONG_CATS else ""
    if not cat:
        cat = {"HIGHSPEED_RAIL": "ICE", "NIGHT_RAIL": "NJ"}.get(leg.get("mode"), "IC")
    num = trip or (re.sub(r"\D", "", short) if len(re.sub(r"\D", "", short)) >= 3 else "")
    return f"{cat} {num}" if num else anfahrt.line_name(leg)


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
        out.append({"go": go, "arr": arr, "eff": arr, "risk": 0, "lage": None,
                    "stops": ride_stops(rides), "stops_known": all("intermediateStops" in l for l in rides),
                    "board_rail": board.get("mode") in RAIL_MODES, "long": long_leg is not None,
                    "line": train_name(board), "board_dep": board_dep,
                    "board": (board.get("from") or {}).get("name") or "",
                    "feeder": anfahrt.line_name(feeder) if feeder else "",
                    "feeder_stop": (feeder.get("from") or {}).get("name") if feeder else "",
                    "transfers": int(it.get("transfers") or 0),
                    "board_sched": anfahrt._ts(board.get("scheduledStartTime") or board["startTime"], tz),
                    "delay": round((board_dep - anfahrt._ts(board.get("scheduledStartTime") or board["startTime"], tz))
                                   .total_seconds() / 60)})
    out.sort(key=lambda o: (o["arr"], o["go"]))
    return out


def ride_stops(rides):
    """Namen (normiert) aller Halte der Fahrten einer Verbindung: Start, Zwischenhalte und Ziel jeder Fahrt, ohne das
    Ziel der letzten Fahrt (dort steigt man aus; das ist der Ausstieg und darf der gesperrte Bahnhof nicht sein –
    sonst gäbe es nie eine Verbindung). Seit 1.93 für die Sperrungs-Karte."""
    names = set()
    for i, leg in enumerate(rides):
        places = [leg.get("from")] + list(leg.get("intermediateStops") or [])
        if i < len(rides) - 1:
            places.append(leg.get("to"))
        names.update(_norm(_short((p or {}).get("name"))) for p in places if p)
    names.discard("")
    return names


def avoid_closed(options, closed):
    """Nur Verbindungen, bei denen sicher ist, dass sie nicht über den gesperrten Bahnhof führen (seit 1.93).

    Sicher heißt: Transitous hat für jede Fahrt die Zwischenhalte geliefert (`stops_known`) und der Bahnhof steht
    nicht darunter. Fehlen die Zwischenhalte, fällt die Verbindung heraus – lieber „ungeprüft“ als eine Verbindung,
    die über die Sperrung führt."""
    gone = {_norm(_short(c)) for c in closed}
    return [o for o in options if o.get("stops_known") and not (o["stops"] & gone)]


def choose(options):
    """Bis zu zwei Verbindungen: die beste mit Fernverkehr (hervorgehoben) und die schnellste insgesamt, wenn sie
    ≥ 3 min früher ankommt als jene (sonst reicht die eine). Ohne Fernverkehr: nur die schnellste.

    Seit 1.88: Hat mindestens eine Verbindung ein Risiko (`risk` ≥ RISK_MIN, siehe rate_options), zählt die
    Ankunft mit Risikozuschlag (`eff`) und die frühere von beiden steht oben; sonst bleibt der ICE oben."""
    if not options:
        return []
    risky = any(o.get("risk", 0) >= RISK_MIN for o in options)
    if risky:
        options = sorted(options, key=lambda o: (o.get("eff", o["arr"]), o["go"]))
    eff = (lambda o: o.get("eff", o["arr"])) if risky else (lambda o: o["arr"])
    nominal = min(options, key=lambda o: (o["arr"], o["go"]))   # die nach Echtzeit früheste, vor dem Zuschlag
    fastest = options[0]
    ice = next((o for o in options if o["long"]), None)
    if ice is None:
        rows = [dict(fastest, kind="fast")]
    else:
        ice_row = dict(ice, kind="ice")
        if (eff(ice) - eff(fastest)) >= timedelta(minutes=3) and not fastest["long"]:
            fast_row = dict(fastest, kind="fast")
            rows = [fast_row, ice_row] if risky else [ice_row, fast_row]
        else:
            rows = [ice_row]
    # Damit man sieht, warum die nominell schnellste Verbindung nicht oben steht: sie bleibt mit ihrem Risiko sichtbar
    if risky and len(rows) == 1 and nominal is not rows[0] and nominal.get("risk", 0) >= RISK_MIN \
            and (nominal["line"], nominal["go"]) != (rows[0]["line"], rows[0]["go"]):
        rows.append(dict(nominal, kind="fast"))
    # Dritte Verbindung (seit 1.103): die nächstbeste, die nicht schon dabei ist (gleicher Zug = gleiche Linie und
    # gleiche Abfahrt am Einstieg) und nicht viel später ankommt
    taken = {(r["line"], r["board_dep"]) for r in rows}
    limit = timedelta(minutes=THIRD_WITHIN_MIN)
    base = eff(rows[0])
    for o in sorted(options, key=lambda o: (eff(o), o["go"])):
        if len(rows) >= MAX_ROWS or eff(o) - base > limit:
            break
        if (o["line"], o["board_dep"]) in taken:
            continue
        taken.add((o["line"], o["board_dep"]))
        rows.append(dict(o, kind="fast"))
    return rows


def _short(name):
    """„Siegburg/Bonn“ bleibt, „Bonn Hbf“ -> „Bonn Hbf“ (die Zugkarte kürzt Hbf erst bei Bedarf)."""
    return re.sub(r"\s+\(.*?\)$", "", str(name or "")).strip()


def rate_options(options, cfg, lage, now, tz, session=None, client_id=None, api_key=None):
    """Risikozuschlag je Verbindung (seit 1.88): Wie läuft es auf der Strecke ab dem Einstiegsbahnhof der Verbindung?

    Am Einstieg des Pendelzuges gilt dessen Lage (`lage`). Für jeden anderen Einstiegsbahnhof einer der ersten
    Verbindungen (höchstens RATE_STATIONS) läuft das Streckenlage-Modell mit diesem Bahnhof als Start; der Zug der
    Verbindung selbst zählt dabei nicht mit. Zuschlag = erwartete Verspätung dort minus die Verspätung, die die
    Verbindung schon meldet (die steckt in `arr` bereits drin). Verbindungen ohne Schiene am Einstieg (Bus) oder ohne
    Urteil bekommen keinen Zuschlag. Setzt je Verbindung `lage`, `risk` und `eff` (Ankunft mit Zuschlag); wirft nie."""
    own_station = _norm(cfg.get("station"))
    done = {}
    for o in options[:RATE_OPTIONS]:
        if not o.get("board_rail"):
            continue
        name = _short(o["board"])
        key = _norm(name)
        if key == own_station:
            res = lage
        elif key in done:
            res = done[key]
        elif len(done) < RATE_STATIONS and session is not None:
            alt = {"station": name, "target": cfg.get("target"), "cat": "", "num": o["line"]}
            try:
                res = streckenlage.load(session, alt, o["board_sched"], now, tz, None, client_id, api_key)
            except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
                logger.info("Plan B: Lage ab %s nicht auswertbar (%s)", name, type(exc).__name__)
                res = None
            done[key] = res
        else:
            res = None
        if not res or res.get("verdict") in (None, "unklar"):
            continue
        o["lage"] = res.get("verdict")
        o["risk"] = max(0, int(res.get("expected", 0)) - max(0, o["delay"]))
        o["eff"] = o["arr"] + timedelta(minutes=o["risk"])
    return options


def rows_view(chosen, planned_arr, now, risky=None, own_station=None):
    """Verbindungen -> Anzeigezeilen. `planned_arr`: planmäßige Ankunft des Pendelzuges (datetime) oder None.
    `risky`: hat irgendeine Verbindung ein Risiko (auch eine nicht gezeigte)? Dann zeigen die Zeilen Spanne und
    „Strecke frei“; Standard: nach den gezeigten Zeilen. `own_station`: dein Einstiegsbahnhof; steigt eine Verbindung
    woanders ein, trägt die Zeile den Hinweis „andere Strecke“ (nur ein Hinweis, die Strecke wird nicht geprüft)."""
    rows = []
    if risky is None:
        risky = any(o.get("risk", 0) >= RISK_MIN for o in chosen)
    t0 = min((o["go"] for o in chosen), default=None)
    t1 = max([o.get("eff", o["arr"]) for o in chosen] + ([planned_arr] if planned_arr else []), default=None)
    span = (t1 - t0).total_seconds() if t0 and t1 else 0

    def pct(dt):
        return max(0, min(100, round((dt - t0).total_seconds() / span * 100)))
    for o in chosen:
        diff = round((o["arr"] - planned_arr).total_seconds() / 60) if planned_arr else None
        if o["feeder"]:
            how = f"{o['feeder']} ab {bahn_stop(o['feeder_stop'])}"
        else:
            how = ""
        risk = o.get("risk", 0) if o.get("risk", 0) >= RISK_MIN else 0
        calm = bool(risky and not risk and o.get("lage") in ("ruhig", "einzelzug"))
        bar = None
        if risky and span > 0:
            eff = o.get("eff", o["arr"])
            bar = {"b": pct(o["arr"]), "r": (pct(eff) - pct(o["arr"])) if risk else 0,
                   "p": pct(planned_arr) if planned_arr else None}
        rows.append({
            "kind": o["kind"], "line": o["line"], "board": _short(o["board"]), "dep": bahn.hm(o["board_dep"]),
            "arr": bahn.hm(o["arr"]), "go": bahn.hm(o["go"]), "how": how, "transfers": o["transfers"],
            "diff": diff, "diff_text": ("" if diff is None else (f"+{diff}" if diff > 0 else (f"{diff}" if diff < 0 else "±0"))),
            "wait": max(0, round((o["go"] - now).total_seconds() / 60)),
            "delay": o["delay"],
            "risk": risk, "risk_arr": bahn.hm(o["eff"]) if risk else "", "calm": calm, "bar": bar,
            "other": bool(risky and own_station and _norm(_short(o["board"])) != _norm(own_station)),
        })
    return rows


def wait_text(go, real_now, evening=False):
    """„jetzt“, „in 25 min“, „in 2 h 10 min“ oder am Vorabend „morgen früh“ (seit 1.93)."""
    if evening:
        return "morgen früh" if go.hour < 12 else "morgen"
    mins = round((go - real_now).total_seconds() / 60)
    if mins <= 0:
        return "jetzt"
    return f"in {mins} min" if mins < 90 else f"in {mins // 60} h {mins % 60:02d} min"


def bahn_stop(name):
    return re.sub(r"^Bonn[ ,-]+", "", str(name or "")).strip() or str(name or "")


# ----------------------------------------------------------------------
# QR-Code zur Verbindungssuche der Bahn (seit 1.86)
# ----------------------------------------------------------------------
def search_link(start, target, when):
    """Link zur Verbindungssuche auf bahn.de mit vorbelegtem Start, Ziel und Abfahrt.

    start, target: (Bahnhofsname, EVA-Nummer); when: Abfahrt als datetime in Ortszeit. Die Bahn übernimmt Start und Ziel
    aus `soid`/`zoid` („A=1@O=Name@L=EVA@“, Ort vom Typ Bahnhof); `so`/`zo` sind nur der Anzeigetext. Alles wird
    prozentkodiert, weil das Fragment sonst an `=` und `@` zerfällt. Format nach dem, was bahn.de selbst in seine
    Adresszeile schreibt – von Leon am Handy zu prüfen (ohne Nachweis gegen die echte Seite: die Bahn sperrt Skripte)."""
    def enc(text):
        return quote(str(text), safe="")

    def sid(place):
        return enc(f"A=1@O={place[0]}@L={place[1]}@")
    return (f"{BAHN_SUCHE}#sts=true&so={enc(start[0])}&zo={enc(target[0])}&soid={sid(start)}&zoid={sid(target)}"
            f"&hd={when.strftime('%Y-%m-%dT%H:%M:00')}&hza=D")


def qr_card(option, row, cfg, sess):
    """QR-Daten für die Plan-B-Karte (Verbindung `option`, Anzeigezeile `row`) oder None.

    Die Bahnhofsnummern holt `bahn.station` (bekannte Bahnhöfe ohne Netz); ohne Treffer gibt es keinen Code."""
    try:
        srcs = bahn.sources()
        s_eva, s_name = bahn.station(sess, srcs, option["board"])
        z_eva, z_name = bahn.station(sess, srcs, cfg["target"])
        when = option["board_sched"] - timedelta(minutes=QR_PRE_MIN)
        href = search_link((s_name, s_eva), (z_name, z_eva), when)
        svg, n = livestream.qr_svg(href, cls="qr", error="l")
    except Exception as exc:  # Zusatz: ohne Code bleibt die Karte, wie sie war
        logger.warning("Plan B: QR-Code nicht erstellt (%s)", type(exc).__name__)
        return None
    return {"svg": svg, "n": n, "href": href, "line": row["line"], "what": f"{row['line']} ab {row['board']} {row['dep']}",
            "how": row["how"], "to": z_name}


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


def build(train, cfg, now, tz, home, session=None, lage=None, qr=False, client_id=None, api_key=None, closure=None,
          recover=None, verlauf=None):
    """Plan-B-Karte für `train` oder None (kein Anlass). Wirft nie einen Fehler.

    cfg: Zugeinstellung (bahn.read_config oder reise.bahn_config), home: (lat, lon) des Wetterorts,
    qr: QR-Code zur Verbindungssuche der Bahn unter die Zeilen (read_qr).
    client_id, api_key: OpenBoards-Schlüssel für die Lage ab den anderen Einstiegsbahnhöfen (rate_options).
    closure (seit 1.93, sperrung.card_info): eine Sperrung auf dem Weg des Zuges löst Plan B für sich allein aus. Titel
    und Anlass kommen von dort, `now` ist dann die Zeit, ab der die Verbindungen gesucht werden (am Vorabend: kurz vor
    der Abfahrt am nächsten Morgen), und Verbindungen über den gesperrten Bahnhof werden aussortiert.
    recover (seit 1.96): (Minuten, Verspätung) aus read_recover; ohne Angabe die Standardwerte.
    verlauf (seit 1.102): Pfad der Verlaufsdatei (verlauf_path) oder None.

    Ergebnis (seit 1.102): bei „weichen“ Auslösern kann statt der vollen Karte eine kleine Notiz kommen (`card["note"]`,
    Stufen „warn“ = Vorwarnung, „take“ = Zug nehmen); der Aufrufer zeigt sie dann neben der Zugkarte, ohne sie zu
    verdrängen. Sonst die volle Karte wie bisher."""
    rec_min, rec_delay = recover or (RECOVER_MIN, RECOVER_DELAY)
    try:
        planned_head = bahn.planned_time(cfg, now, tz)
    except Exception:
        planned_head = None
    why = reasons(train, lage)
    if closure and closure.get("text"):
        why = [closure["text"]] + why
    value = effective_delay(train, lage)
    tkey = f"{planned_head:%Y-%m-%d %H:%M} {cfg.get('cat', '')}{cfg.get('num', '')}" if planned_head else None
    trend_word, prev = (trend(tkey, now, value) if tkey and not closure else (None, None))
    if tkey and not closure:
        remember_value(tkey, now, value)
    soft = bool(why) and not is_hard(train, closure) and planned_head is not None
    if lage and lage.get("trigger") and not closure and why == [lage.get("text")] \
            and confirmed_on_time(train, planned_head, now, rec_min, rec_delay):
        # Nur die Schätzung aus der Lage spricht für Plan B, der eigene Zug fährt aber live pünktlich: Der geplante Zug
        # ist wieder die Empfehlung (die normale Zugkarte steht dann wieder da)
        logger.info("Plan B: Lage (+%d, %s) übergangen – %s live pünktlich, Abfahrt in %d min",
                    lage.get("expected", 0), lage.get("verdict"), train.get("label") or "Zug",
                    max(0, round((planned_head - now).total_seconds() / 60)))
        return None
    if why or closure:
        a = train.get("arrival") or {} if train else {}
        logger.info("Plan B: Anlass = %s | Zug %s (Start +%s, Ausstieg +%s) | Lage %s (%s Züge, %s betroffen, Linien %s, "
                    "Prognose +%s)%s",
                    "; ".join(why) or "Sperrung", (train or {}).get("state", "-"), (train or {}).get("delay", "-"),
                    a.get("delay", "-"), (lage or {}).get("verdict", "-"), (lage or {}).get("n", "-"),
                    (lage or {}).get("affected", "-"), ",".join((lage or {}).get("lines") or []) or "-",
                    (lage or {}).get("expected", "-"), " | Sperrung" if closure else "")
    if not why and not closure:
        record_run(verlauf, train, cfg, planned_head, now, lage, None, trend_word) if planned_head else None
        return None
    if soft and value < TRIGGER_MIN and not alert_kind(train):
        soft = False   # nur ein Etikett o. Ä. ohne Verspätungswert: wie bisher behandeln
    if lage and lage.get("tag") and not (lage.get("trigger") and lage.get("text") in why):
        why = why + [lage["tag"]]  # Etikett („Einzelfall“); löst die Lage selbst aus, steht sie schon da
    # Geplante Baumaßnahmen (Sperrungs-Karte) sind von der Mobilitätsgarantie ausgenommen: nie „Garantie greift“ (seit 1.94)
    block = rights(train, lage, closure, cfg)
    guarantee = block is not None
    if soft and trend_word and prev is not None:
        why = why + [f"Verspätung {trend_word} (zuvor +{prev})" if trend_word != "stabil" else "Verspätung stabil"]
    title = closure["title"] if closure else head_title(train, lage)
    card = {"why": why, "guarantee": guarantee, "rights": block, "rows": [], "problem": "", "qr": None, "title": title,
            "plan": head_plan(train, planned_head), "detail": detail_text(why, train, title),
            "evening": bool(closure and closure.get("evening")), "closure": bool(closure)}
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
        if soft:
            first = choose(options)
            go = first[0]["go"] if first else None
            decision = decision_time(planned_dt, go)
            if now < decision or value < GUARANTEE_MIN:
                stage = "warn" if now < decision else "take"
                card["note"] = note_card(stage, train, planned_dt, value, trend_word, prev, decision, go, lage)
                logger.info("Plan B: Stufe %s (Wert +%d, Trend %s, Entscheidung %s, los %s)", stage, value,
                            trend_word or "offen", bahn.hm(decision), bahn.hm(go) if go else "-")
                record_run(verlauf, train, cfg, planned_head, now, lage, stage, trend_word)
                anzeige.ok(NAME)
                return card
        if closure:
            before = len(options)
            options = avoid_closed(options, closure["stations"])
            logger.info("Sperrung: %d von %d Verbindungen führen sicher nicht über den gesperrten Bahnhof",
                        len(options), before)
        rate_options(options, cfg, lage, now, tz, sess, client_id, api_key)
        chosen = choose(options)
        card["rows"] = rows_view(chosen, planned_arrival(train, now, tz), now,
                                 risky=any(o.get("risk", 0) >= RISK_MIN for o in options),
                                 own_station=cfg.get("station"))
        if closure and closure.get("now"):
            # `now` ist hier die Suchzeit (kurz vor der Abfahrt); „in … min“ muss von der echten Uhrzeit aus zählen
            for row, opt in zip(card["rows"], chosen):
                row["wait_text"] = wait_text(opt["go"], closure["now"], closure.get("evening"))
        if not card["rows"] and closure:
            # nichts Geprüftes übrig: keine Verbindung raten, sondern zur Suche der Bahn schicken (QR auch ohne Schalter)
            card["problem"] = "Alternative ungeprüft, bitte auf bahn.de nachsehen"
            fake = {"board": cfg["station"], "board_sched": planned_dt}
            row = {"line": "Suche", "board": _short(cfg["station"]), "dep": bahn.hm(planned_dt), "how": ""}
            card["qr"] = qr_card(fake, row, cfg, sess)
        elif not card["rows"]:
            card["problem"] = "Keine Verbindung gefunden"
        elif qr:
            card["qr"] = qr_card(chosen[0], card["rows"][0], cfg, sess)
        anzeige.ok(NAME)
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.warning("Plan B: Verbindungen nicht abrufbar (%s)", type(exc).__name__)
        anzeige.fail(NAME, type(exc).__name__)
        if soft and (now < planned_head - timedelta(minutes=DECIDE_MIN) or value < GUARANTEE_MIN):
            # ohne Verbindungen gilt nur die feste Regel: früh Vorwarnung, später (unter 20 min) Zug nehmen
            stage = "warn" if now < planned_head - timedelta(minutes=DECIDE_MIN) else "take"
            card["note"] = note_card(stage, train, planned_head, value, trend_word, prev,
                                     decision_time(planned_head, None), None, lage)
            record_run(verlauf, train, cfg, planned_head, now, lage, stage, trend_word)
            return card
        card["problem"] = "Verbindungen nicht abrufbar"
    record_run(verlauf, train, cfg, planned_head, now, lage, "plan" if not closure else "sperrung", trend_word) \
        if planned_head else None
    return card
