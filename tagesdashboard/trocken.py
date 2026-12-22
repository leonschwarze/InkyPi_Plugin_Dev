"""Trocken ankommen (seit 1.112): Radar und Anfahrt zusammen.

Das Regenradar kennt den Regen der nächsten zwei Stunden im 5-Minuten-Takt, die Anfahrt kennt die Wege (Rad oder
Bus/Bahn mit Fußweg zur Haltestelle). Liegt der geplante Aufbruch im Regen, aber ein früherer Aufbruch wäre trocken,
ersetzt die Aufbruch-Karte ihre Zeit: „Geh 7:44“, die geplante 7:52 steht durchgestrichen daneben.

Regeln (alle Zahlen sind Faustwerte):
  * nass = Radarwert am Ort ≥ radar.WET_MMH; ein 5-Minuten-Bild gilt für die 5 Minuten bis zu seinem Zeitstempel
  * Der Hinweis erscheint nur, wenn der geplante Weg mindestens MIN_WET Minuten im Regen liegt und eine Alternative
    (bis auf DRY_TOL Minuten) trocken bleibt – „ein paar Minuten früher“ (höchstens MAX_SHIFT) muss wirklich helfen
  * Rad: der ganze Weg zählt; Bus/Bahn: der Fußweg zur Haltestelle samt Warten dort und der Fußweg am Ziel
  * Später losgehen gibt es nicht: der Aufbruch ist schon der späteste, der mit dem Puffer noch rechtzeitig ankommt
  * Ohne Radardaten (weniger als 6 Bilder), ohne echte Verbindung (Schätzung „ca.“) oder wenn der Weg schon läuft: kein Hinweis
"""
import logging
from datetime import timedelta

try:
    from . import radar
except ImportError:  # Tests importieren die Module ohne Paket
    import radar

logger = logging.getLogger(__name__)

MIN_WET = 3        # Minuten im Regen, ab denen sich eine Verschiebung lohnt
DRY_TOL = 1        # bis zu so viele Minuten im Regen zählen bei der Alternative noch als trocken (Radar ist auf Minuten unscharf)
MAX_SHIFT = 25     # so viel früher als geplant darf der Hinweis höchstens sein (Minuten)
STEP = 1           # Schrittweite beim Rad (Minuten)
MIN_POINTS = 6     # weniger Radarbilder: keine Aussage (wie radar.summary)


def wet_spans(frames, now):
    """Nasse Zeitspannen [(von, bis)] der nächsten zwei Stunden; None, wenn zu wenig Radardaten da sind."""
    pts = radar.series(frames, now)
    if len(pts) < MIN_POINTS:
        return None
    spans = []
    for t, v in pts:
        if v < radar.WET_MMH:
            continue
        a, b = t - timedelta(minutes=5), t
        if spans and a <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([a, b])
    return [(a, b) for a, b in spans]


def wet_minutes(segments, spans):
    """Minuten, die die Wegstücke [(von, bis)] im Regen liegen."""
    total = 0.0
    for s0, s1 in segments:
        for a, b in spans:
            lo, hi = max(s0, a), min(s1, b)
            if hi > lo:
                total += (hi - lo).total_seconds() / 60
    return round(total)


def _bike_segments(depart, bike_min):
    return [(depart, depart + timedelta(minutes=bike_min))]


def _ride_segments(ride):
    """Zu Fuß zur Haltestelle und warten (bis zur Abfahrt der Linie), am Ziel zu Fuß vom Halt zum Termin."""
    segs = [(ride["depart"], ride["ride_dep"])]
    if ride.get("walk_end"):
        segs.append((ride["arrive"] - timedelta(minutes=ride["walk_end"]), ride["arrive"]))
    return segs


def first_rain(spans, start):
    """Beginn des ersten Regens, der nach `start` noch läuft (für den Text)."""
    for a, b in spans:
        if b > start:
            return max(a, start)
    return None


def hint(first, mode, spans, now):
    """Hinweis zum ersten Weg einer Kette oder None.

    first: der Weg (anfahrt.plan: depart, how, bike_min, ride …), mode: "bike" oder "transit",
    spans: wet_spans(…). Ergebnis {"go", "was", "shift", "how", "rain"} (Zeiten als datetime)."""
    if not spans or first.get("approx") or "depart" not in first:
        return None
    depart = first["depart"]
    if depart < now:  # der Weg läuft schon: Verschieben hilft nicht mehr
        return None
    if mode == "bike":
        segs = _bike_segments(depart, first["bike_min"])
        now_wet = wet_minutes(segs, spans)
        if now_wet < MIN_WET:
            return None
        for shift in range(STEP, MAX_SHIFT + 1, STEP):
            go = depart - timedelta(minutes=shift)
            if go < now:
                break
            if wet_minutes(_bike_segments(go, first["bike_min"]), spans) <= DRY_TOL:
                return {"go": go, "was": depart, "shift": shift, "how": "Rad", "rain": first_rain(spans, depart),
                        "wet": now_wet, "line1": f"{first['bike_min']} min mit dem Rad · an {hm(go + timedelta(minutes=first['bike_min']))}"}
        return None
    ride = first.get("ride")
    if not ride or ride.get("walk"):
        return None
    now_wet = wet_minutes(_ride_segments(ride), spans)
    if now_wet < MIN_WET:
        return None
    best = None
    for alt in ride.get("alts") or []:
        shift = round((depart - alt["depart"]).total_seconds() / 60)
        if shift <= 0 or shift > MAX_SHIFT or alt["depart"] < now:
            continue
        if wet_minutes(_ride_segments(alt), spans) <= DRY_TOL and (best is None or shift < best[0]):
            best = (shift, alt)
    if not best:
        return None
    shift, alt = best
    delay = alt["delay"] if alt.get("realtime") else 0
    return {"go": alt["depart"], "was": depart, "shift": shift, "how": alt["line"], "rain": first_rain(spans, depart),
            "wet": now_wet,
            "line1": f"{alt['line']} ab {alt['stop']} {hm(alt['ride_dep'] - timedelta(minutes=delay))} · an {hm(alt['arrive'])}"}


def hm(dt):
    return f"{dt.hour}:{dt.minute:02d}"


def texts(h):
    """(Titel, Zeile mit dem Weg, Zusatzzeile) für die Karte: „Geh 7:44“, durchgestrichen die alte Zeit steht im Template."""
    sub = f"Regen ab {hm(h['rain'])} · {h['how']}" if h.get("rain") else h["how"]
    return f"Geh {hm(h['go'])}", h["line1"], sub
