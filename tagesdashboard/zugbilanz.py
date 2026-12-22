"""
Zugbilanz (seit 1.112): Wie pünktlich waren meine Züge? Zunächst nur stilles Aufzeichnen, noch keine Anzeige.

Je Fahrt (Tag + Zug + planmäßige Abfahrt) steht ein Eintrag in `tagesdashboard_zugbilanz.json` neben InkyPis
device.json. Jeder Lauf im Zugfenster überschreibt den Beobachtungsteil, der letzte Lauf liegt also kurz nach der
Abfahrt (Fenster endet 15 min danach): `dep` ist dann die echte Verspätung am Start, `arr` die Prognose der Bahn am
Ausstieg (die echte Ankunft kennt das Dashboard nicht). Zusätzlich je Fahrt der Höchstwert (`dep_max`, `arr_max`),
die Gründe der Meldungen (nur der Text, höchstens 3 mal 60 Zeichen), Lage und Sperrung.

Seit 1.120 läuft das Mitschreiben auch außerhalb des Zugfensters (`hintergrund`, höchstens alle 10 min, von
4 h vor bis 2 h nach der Abfahrt, nur an den gewählten Wochentagen), ohne dass das Bild sich ändert. Dazu je Fahrt
`verlauf` (Uhrzeit, Verspätung Start, Verspätung Ausstieg, nur bei Änderung) und `why_log` (jede Meldung mit der
Uhrzeit der ersten Sicht, Art, Stufe und der Verspätung zu diesem Zeitpunkt).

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


def _causes(alerts):
    """Alle Meldungen eines Laufs mit Art und Stufe (für `why_log`): {"text", "kind", "level"}, Text ≤ 100 Zeichen."""
    out = []
    for a in alerts or []:
        t = " ".join(str(a.get("text") or "").split())[:100]
        if t and not any(o["text"] == t for o in out):
            out.append({"text": t, "kind": a.get("kind") or "", "level": a.get("level") or ""})
    return out[:6]


def record(p, cfg, planned_dt, now, train, lage=None, closure=False, hintergrund=False):
    """Trägt den Stand dieses Laufs ein. Gibt True zurück, wenn geschrieben wurde. Wirft nie.

    `hintergrund` (seit 1.120): Lauf außerhalb des Zugfensters. Abgefahrene Züge werden dann nicht eingetragen
    (sie würden die letzten echten Werte mit 0 überschreiben). Zusätzlich je Lauf `verlauf` (Uhrzeit, Verspätung
    Start, Verspätung Ausstieg, nur bei Änderung) und `why_log` (jede Meldung mit Erstsicht und Art), damit sich
    später sagen lässt, wie sich eine Ursache auf die Verspätung ausgewirkt hat."""
    try:
        if not p or not train or train.get("state") == "unknown":
            return False
        if hintergrund and train.get("state") == "gone":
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
            if hintergrund:
                e["bg"] = e.get("bg", 0) + 1
            hm = f"{now:%H:%M}"
            vl = e.setdefault("verlauf", [])
            if not vl or vl[-1][1:] != [dep, ar]:
                vl.append([hm, dep, ar])
                del vl[:-60]
            wl = e.setdefault("why_log", [])
            for c in _causes(train.get("alerts")):
                if not any(w["text"] == c["text"] for w in wl):
                    wl.append({"t": hm, "text": c["text"], "kind": c["kind"], "level": c["level"],
                               "dep": dep, "arr": ar})
            del wl[:-20]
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


TAG_FROM_H, TAG_TO_H = 4, 24   # ganztägiges Mitschreiben aller Züge (seit 1.120): von 4 bis 24 Uhr, an jedem Tag
TAG_EVERY_MIN = 10
_tag_last = [None]
_tag_lock = threading.Lock()


def tag_faellig(now):
    if not (TAG_FROM_H <= now.hour < TAG_TO_H):
        return False
    last = _tag_last[0]
    return last is None or now - last >= timedelta(minutes=TAG_EVERY_MIN) or now < last


def tag_starten(p, now, laden):
    """Schreibt alle Züge Richtung Ausstieg mit Ursachen mit, den ganzen Tag, in einem eigenen Thread. `laden()`
    liefert die Beobachtungen der Streckenlage (OpenBoards, sonst IRIS: ein Fenster von 45 min zurück bis 90 min
    voraus). Gibt True zurück, wenn ein Lauf gestartet wurde. Wirft nie."""
    try:
        if not p or not tag_faellig(now):
            return False
        if not _tag_lock.acquire(blocking=False):
            return False
        _tag_last[0] = now

        def lauf():
            try:
                record_line(p, laden(), now)
            except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
                logger.info("Zugbilanz (ganzer Tag) nicht geschrieben (%s)", type(exc).__name__)
            finally:
                _tag_lock.release()

        threading.Thread(target=lauf, name="zugbilanz-tag", daemon=True).start()
        return True
    except Exception:
        return False


BG_LEAD_H = 4          # Mitschreiben außerhalb des Fensters: ab so vielen Stunden vor der Abfahrt …
BG_AFTER_H = 2         # … bis so viele Stunden danach
BG_EVERY_MIN = 10      # höchstens alle so viele Minuten (InkyPis Takt ist meist 15)
_bg_last = [None]
_bg_lock = threading.Lock()


def hintergrund_faellig(cfg, planned_dt, now):
    """Soll jetzt außerhalb des Zugfensters mitgeschrieben werden? Nur an den gewählten Wochentagen, im Zeitraum um
    die Abfahrt und höchstens alle `BG_EVERY_MIN` Minuten. Merkt sich den Zeitpunkt nicht (das tut `starten`)."""
    if now.weekday() not in cfg.get("days", []):
        return False
    if not (planned_dt - timedelta(hours=BG_LEAD_H) <= now <= planned_dt + timedelta(hours=BG_AFTER_H)):
        return False
    last = _bg_last[0]
    return last is None or now - last >= timedelta(minutes=BG_EVERY_MIN) or now < last


def starten(p, cfg, planned_dt, now, laden, closure=None):
    """Startet das Mitschreiben außerhalb des Fensters in einem eigenen Thread (das Bild wartet nicht darauf und
    ändert sich nicht). `laden()` holt den Zugstatus und liefert das Zug-Wörterbuch; `closure()` ist optional.
    Gibt True zurück, wenn ein Lauf gestartet wurde. Wirft nie."""
    try:
        if not p or not hintergrund_faellig(cfg, planned_dt, now):
            return False
        if not _bg_lock.acquire(blocking=False):
            return False   # der vorige Lauf ist noch nicht fertig
        _bg_last[0] = now

        def lauf():
            try:
                train = laden()
                record(p, cfg, planned_dt, now, train, hintergrund=True)
            except Exception as exc:  # Zusatz: nie das ganze Bild verlieren
                logger.info("Zugbilanz (Hintergrund) nicht geschrieben (%s)", type(exc).__name__)
            finally:
                _bg_lock.release()

        threading.Thread(target=lauf, name="zugbilanz", daemon=True).start()
        return True
    except Exception:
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
                old = data.get(key) or {}
                new = {"d": d, "dmax": max(d, old.get("dmax", 0)), "c": bool(o.get("cancelled")),
                       "fern": bool(o.get("long")), "wd": o["planned"].weekday()}
                # Ursachen (seit 1.120): jede einmal mit Uhrzeit der ersten Sicht und der Verspätung dabei
                why = list(old.get("why", []))
                for c in o.get("causes") or []:
                    if not any(w["k"] == c["k"] and w.get("c") == c.get("c") and w["text"] == c["text"] for w in why):
                        why.append({"t": f"{now:%H:%M}", "k": c["k"], "c": c.get("c", ""), "text": c["text"], "d": d})
                if why:
                    new["why"] = why[-8:]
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
