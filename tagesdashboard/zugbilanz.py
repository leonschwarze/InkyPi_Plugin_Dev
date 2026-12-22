"""
Zugbilanz (seit 1.112): Wie pünktlich waren meine Züge? Zunächst nur stilles Aufzeichnen, noch keine Anzeige.

Je Fahrt (Tag + Zug + planmäßige Abfahrt) steht ein Eintrag in `tagesdashboard_zugbilanz.json` neben InkyPis
device.json. Jeder Lauf im Zugfenster überschreibt den Beobachtungsteil, der letzte Lauf liegt also kurz nach der
Abfahrt (Fenster endet 15 min danach): `dep` ist dann die echte Verspätung am Start, `arr` die Prognose der Bahn am
Ausstieg (die echte Ankunft kennt das Dashboard nicht). Zusätzlich je Fahrt der Höchstwert (`dep_max`, `arr_max`),
die Gründe der Meldungen (nur der Text, höchstens 3 mal 60 Zeichen), Lage und Sperrung.

`stats` zählt später „an 6 von 8 Dienstagen mehr als 5 min zu spät“ (gleicher Zug, gleicher Wochentag).
Alles wirft nie: eine Aufzeichnung darf kein Bild kosten.
"""
import json
import logging
import os
import tempfile
import threading
from datetime import timedelta

logger = logging.getLogger(__name__)

FILE = "tagesdashboard_zugbilanz.json"
LINE_FILE = "tagesdashboard_zugbilanz_linie.json"   # alle Züge in Richtung Ausstieg, nicht nur deiner
LINE_KEEP_DAYS = 120
KEEP_DAYS = 400        # etwa ein Jahr; 1 Eintrag ≈ 300 Byte, also unter 150 kB
LATE_MIN = 5           # ab so vielen Minuten gilt ein Zug als „zu spät“ (wie die Zugkarte: ab 5 min gelb)
MIN_DAYS = 5           # unter so vielen Vergleichstagen sagt `stats` nichts
WINDOW = 8             # so viele letzte gleiche Wochentage zählen
_LOCK = threading.Lock()


def path(device_config):
    cfg = getattr(device_config, "config_file", None)
    base = os.path.dirname(cfg) if isinstance(cfg, str) and cfg else tempfile.gettempdir()
    return os.path.join(base, FILE)


def line_path(device_config):
    return os.path.join(os.path.dirname(path(device_config)), LINE_FILE)


def _read(p):
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _reasons(alerts):
    out = []
    for a in alerts or []:
        if a.get("kind") in ("reason", "quality", "notice", "acute") and a.get("text"):
            t = " ".join(str(a["text"]).split())[:60]
            if t not in out:
                out.append(t)
    return out[:3]


def record(p, cfg, planned_dt, now, train, lage=None, closure=False):
    """Trägt den Stand dieses Laufs ein. Gibt True zurück, wenn geschrieben wurde. Wirft nie."""
    try:
        if not p or not train or train.get("state") == "unknown":
            return False
        arr = train.get("arrival") or {}
        key = f"{planned_dt:%Y-%m-%d} {cfg.get('cat', '')}{cfg.get('num', '')} {planned_dt:%H:%M}"
        dep, ar = int(train.get("delay") or 0), int(arr.get("delay") or 0)
        cancelled = train.get("state") == "cancelled"
        part = train.get("state") == "partial" or bool(arr.get("cancelled"))
        with _LOCK:
            data = _read(p)
            e = data.get(key) or {"wd": planned_dt.weekday(), "first": f"{now:%H:%M}", "runs": 0,
                                  "dep_max": 0, "arr_max": 0}
            e.update({"last": f"{now:%H:%M}", "runs": e["runs"] + 1, "dep": dep, "arr": ar,
                      "dep_max": max(e.get("dep_max", 0), dep), "arr_max": max(e.get("arr_max", 0), ar),
                      "cancelled": cancelled,
                      "partial": part, "gone": train.get("state") == "gone",
                      "closure": bool(closure) or e.get("closure", False),
                      "why": _reasons(train.get("alerts")) or e.get("why", [])})
            if lage and lage.get("verdict") not in (None, "unklar"):
                e["lage"] = lage["verdict"]
            data[key] = e
            cutoff = (now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
            data = {k: v for k, v in data.items() if k[:10] >= cutoff}
            tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
                os.replace(tmp, p)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        return True
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.info("Zugbilanz nicht geschrieben (%s)", type(exc).__name__)
        return False


def stats(p, cfg, planned_dt, today):
    """Auswertung für diesen Zug an diesem Wochentag über die letzten `WINDOW` gleichen Wochentage vor `today`.
    Gezählt wird je Fahrt der größere Wert aus Start und Ausstieg; Sperrtage (Plan B wegen Baustelle) zählen nicht
    mit, weil sie nichts über den normalen Betrieb sagen. Liefert None bei weniger als `MIN_DAYS` Tagen:
    {"n": Tage, "late": Tage über `LATE_MIN`, "cancelled": Ausfälle, "median": Minuten, "wd": Wochentag}"""
    try:
        zug = f"{cfg.get('cat', '')}{cfg.get('num', '')}"
        hm = f"{planned_dt:%H:%M}"
        rows = []
        for k, e in _read(p).items():
            d, z, t = k.split(" ")
            if z == zug and t == hm and e.get("wd") == planned_dt.weekday() and d < f"{today:%Y-%m-%d}" \
                    and not e.get("closure"):
                rows.append((d, e))
        rows = sorted(rows)[-WINDOW:]
        if len(rows) < MIN_DAYS:
            return None
        vals = sorted(0 if e.get("cancelled") else max(e.get("dep", 0), e.get("arr", 0)) for _, e in rows)
        lates = sorted(v for v in (max(e.get("dep", 0), e.get("arr", 0)) for _, e in rows
                                   if not e.get("cancelled")) if v >= LATE_MIN)
        return {"n": len(rows), "late_median": lates[len(lates) // 2] if lates else None, "late": sum(1 for _, e in rows if e.get("cancelled") or
                                            max(e.get("dep", 0), e.get("arr", 0)) >= LATE_MIN),
                "cancelled": sum(1 for _, e in rows if e.get("cancelled")),
                "median": vals[len(vals) // 2], "wd": planned_dt.weekday()}

    except Exception:
        return None


def record_line(p, obs, now):
    """Schreibt die Züge in Richtung Ausstieg mit (Beobachtungen der Streckenlage, ohne den Pendelzug selbst): je Zug
    und Tag ein Eintrag `d` (letzte Verspätung), `dmax`, `c` (fällt aus), `fern`. Nur Züge, zu denen die Bahn eine
    Ist-Zeit kennt oder die schon abgefahren sind (`known`). Wirft nie."""
    try:
        if not p or not obs:
            return False
        with _LOCK:
            data = _read(p)
            changed = False
            for o in obs:
                if not o.get("known"):
                    continue
                line = str(o.get("line", ""))
                if line.isdigit():   # IRIS nennt nur die Nummer („5“); mit Gattung wird daraus „RE5“
                    line = f"{o.get('cat') or ''}{line}"
                key = f"{o['planned']:%Y-%m-%d %H:%M} {line}"
                d = int(o.get("delay") or 0)
                new = {"d": d, "dmax": max(d, (data.get(key) or {}).get("dmax", 0)), "c": bool(o.get("cancelled")),
                       "fern": bool(o.get("long")), "wd": o["planned"].weekday()}
                if data.get(key) != new:
                    data[key] = new
                    changed = True
            if not changed:
                return False
            cutoff = (now - timedelta(days=LINE_KEEP_DAYS)).strftime("%Y-%m-%d")
            data = {k: v for k, v in data.items() if k[:10] >= cutoff}
            tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
                os.replace(tmp, p)
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        return True
    except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
        logger.info("Zugbilanz (Linie) nicht geschrieben (%s)", type(exc).__name__)
        return False


WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
SHOW_MIN = 3   # Anzeige erst, wenn mindestens so viele der letzten Vergleichstage spät oder ausgefallen waren


def note(st):
    """Text der Zugkarte (Variante C, Leons Wahl): nur bei Auffälligkeit, sonst None.
    „Di oft spät · meist +9 min“, bei lauter Ausfällen „Di oft ausgefallen“."""
    if not st or st["late"] < SHOW_MIN:
        return None
    day = WEEKDAYS[st["wd"]]
    if st.get("late_median") is None:
        return f"{day} oft ausgefallen"
    return f"{day} oft spät · meist +{st['late_median']} min"
