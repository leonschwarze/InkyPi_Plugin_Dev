"""
Kurz raus (seit 1.95): eine Lücke zwischen zwei Terminen, in der man draußen Luft holen kann.

Leons Wahl (Variante A): eine Karte über den Terminen wie das Lauf-Fenster, nur kürzer und ohne Sport. Sie erscheint,
wenn am Fokustag zwischen zwei Terminen mit Uhrzeit mindestens MIN_LUECKE Minuten frei sind und in dieser Zeit
  * hell ist (zwischen Sonnenaufgang und Sonnenuntergang),
  * es trocken ist (Stundenwerte wie beim Lauf-Fenster: kein Niederschlag, Regenrisiko unter 30 %),
  * die Temperatur zwischen −3 und 26 °C liegt, die Böen unter 50 km/h bleiben und es nicht glatt ist.
Die Lücke wird so gezeigt, wie der Kalender sie hergibt („12:30–13:15“); ein Weg zum nächsten Termin ist nicht
eingerechnet (das kennt nur die Anfahrt). Lücken über MAX_LUECKE gelten als freier Nachmittag, nicht als Pause. Die
Wetter-Regeln stammen aus laufen.py (eine Quelle für beide Karten).

Gezeigt wird die früheste noch brauchbare Lücke. Läuft sie schon, heißt es „Kurz raus jetzt bis 13:15“ (der Beginn
würde sonst bei jedem Neuzeichnen wandern). Deckt ein Lauf-Fenster die Lücke ganz ab, entfällt die Karte (die Läufer-
Karte sagt dann schon alles).
"""

from datetime import datetime, timedelta

try:
    from . import laufen
except ImportError:  # Tests importieren die Module ohne Paket
    import laufen

MIN_LUECKE = 20     # Minuten, ab denen sich ein Gang nach draußen lohnt
MAX_LUECKE = 180    # längere Lücken sind ein freier Nachmittag
STEP = timedelta(minutes=15)


def gaps(events, day, tz):
    """Lücken zwischen Terminen mit Uhrzeit am Tag `day`: [(Ende des einen, Beginn des nächsten)], zeitlich geordnet.
    Ganztägige Termine zählen nicht; überlappende werden zusammengefasst."""
    spans = []
    for ev in events:
        if ev.get("all_day"):
            continue
        s, e = ev.get("start"), ev.get("end") or ev.get("start")
        if s is None:
            continue
        s, e = s.astimezone(tz), e.astimezone(tz)
        if s.date() == day or e.date() == day:
            spans.append((s, max(e, s)))
    spans.sort()
    merged = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return [(merged[i][1], merged[i + 1][0]) for i in range(len(merged) - 1)]


def find(records, events, now, d, sun, icy_until=None, run=None):
    """Die früheste brauchbare Lücke am Tag d oder None.
    events: Rohtermine mit "start"/"end" (aware datetime) und "all_day"; sun: (Sonnenaufgang, Sonnenuntergang);
    run: das Lauf-Fenster (laufen.find) oder None.
    Ergebnis: {"start", "end", "last_start", "span", "temp", "why", "text", "full"}"""
    if not records or not sun or not sun[0] or not sun[1]:
        return None
    sr, ss = sun
    tz = sr.tzinfo
    for a, b in gaps(events, d, tz):
        if not timedelta(minutes=MIN_LUECKE) <= b - a <= timedelta(minutes=MAX_LUECKE):
            continue
        if d == now.date():
            a = max(a, now)
        a = a.replace(second=0, microsecond=0)
        if a < sr or b > ss or b - a < timedelta(minutes=MIN_LUECKE):
            continue
        # jede Viertelstunde der Lücke (und das Ende) muss gut sein
        recs, t, ok = [], a, True
        while t < b:
            r = laufen._hour_for(records, t)
            if laufen.hour_ok(r, bool(icy_until and t < icy_until)) is not None:
                ok = False
                break
            recs.append(r)
            t += STEP
        if not ok or not recs:
            continue
        if run and run["start"] <= a and b <= run["end"]:
            continue
        tmax = round(max(r["temperature"] for r in recs))
        tmin = round(min(r["temperature"] for r in recs))
        deg = lambda v: f"{v}°".replace("-", "−")  # noqa: E731 – echtes Minuszeichen
        temp = deg(tmin) if tmin == tmax else f"{deg(tmin)} bis {deg(tmax)}" if tmin < 0 else f"{tmin}–{tmax}°"
        sunny = any((r.get("sunshine") or 0) >= 20 for r in recs)
        light = f"hell bis {laufen.hm(ss)}" if (ss - b) < timedelta(minutes=60) else ("Sonne" if sunny else "")
        started = d == now.date() and a <= now + timedelta(minutes=5)
        span = f"jetzt bis {laufen.hm(b)}" if started else f"{laufen.hm(a)}–{laufen.hm(b)}"
        why = " · ".join(x for x in (temp, "trocken", light) if x)
        return {"start": a, "end": b, "last_start": b - timedelta(minutes=MIN_LUECKE), "span": span, "temp": temp,
                "why": why, "text": f"Kurz raus {span}", "full": f"Kurz raus {span} · {why}"}
    return None


def boundaries(res):
    """Zeiten, zu denen sich die Karte ändert (für den Bild-Cache): kurz vor Beginn („jetzt bis …“) und wenn die Lücke
    für einen Gang zu kurz wird."""
    return [res["start"] - STEP, res["last_start"]] if res else []
