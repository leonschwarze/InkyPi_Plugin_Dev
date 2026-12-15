"""
Wetterumschwung (seit 1.100): eine Karte, kurz bevor das Wetter kippt.

Leons Wahl (Variante A): eine rot gerahmte Karte über den Terminen, aber nur, wenn es relevant wird – etwa eine
Stunde vor dem Umschwung (SHOW_BEFORE) und solange er läuft, nicht den ganzen Tag.

Ein Umschwung ist
  * ein Temperatursprung von mindestens JUMP_T Grad innerhalb von WINDOW_H Stunden (kälter oder wärmer) oder
  * ein Böensprung auf mindestens JUMP_GUST_MIN km/h, der die Böen der Stunden davor um JUMP_GUST übersteigt.
Regen deckt das Regenradar ab; steht in der Zeit des Umschwungs ohnehin Regen an, kommt er als Zusatz in die Zeile
(„Regen ab 17“), löst die Karte aber nicht aus.

Stundenwerte (Bright Sky): ein Wert gilt für die Stunde VOR seinem Zeitstempel; der Zeitstempel ist also das Ende der
Stunde, und Temperaturen werden zu diesen Zeitpunkten verglichen.
"""

from datetime import timedelta

JUMP_T = 6.0            # Grad
WINDOW_H = 3            # Stunden
JUMP_GUST = 25          # km/h über den Böen davor
JUMP_GUST_MIN = 55      # km/h
SHOW_BEFORE = timedelta(minutes=60)
HORIZON = timedelta(hours=24)


def hm(dt):
    return f"{dt.hour}:{dt.minute:02d}" if dt.minute else f"{dt.hour}"


def _series(records, now):
    """Stundenwerte ab zwei Stunden vor jetzt bis zum Horizont, nach Zeit geordnet (nur mit Temperatur)."""
    rs = [r for r in records if r.get("temperature") is not None
          and now - timedelta(hours=WINDOW_H) <= r["dt"] <= now + HORIZON]
    return sorted(rs, key=lambda r: r["dt"])


def _g(r):
    return r.get("wind_gust_speed") or 0


def _detect(rs, i):
    """Löst ein Sprung ab der Stunde i aus? -> (Temperatursprung, Böenspitze, Böensprung?) oder None."""
    a = rs[i]
    window = [r for r in rs[i + 1:] if r["dt"] - a["dt"] <= timedelta(hours=WINDOW_H)]
    if not window:
        return None
    temps = [r["temperature"] for r in window]
    up, down = max(temps) - a["temperature"], a["temperature"] - min(temps)
    dt_jump = up if up >= down else -down
    before = max(_g(r) for r in rs[max(0, i - WINDOW_H):i + 1])
    gust = max(_g(r) for r in window)
    gust_jump = gust >= JUMP_GUST_MIN and gust - before >= JUMP_GUST
    if abs(dt_jump) >= JUMP_T or gust_jump:
        return dt_jump, gust, gust_jump
    return None


def find(records, now):
    """Der nächste Umschwung oder None.
    -> {"start", "end", "show_from", "visible", "text", "sub", "dt", "gust"}
    start = Beginn („ab 15 Uhr“), end = Ende des Sprungs, show_from = start − SHOW_BEFORE."""
    rs = _series(records, now)
    for i in range(len(rs)):
        found = _detect(rs, i)
        if not found:
            continue
        dt_jump, gust, gust_jump = found
        temp_event = abs(dt_jump) >= JUMP_T
        # Beginn: erst da, wo sich wirklich etwas ändert (der erste Treffer kann Stunden vor dem Sprung liegen)
        k = i
        while k + 1 < len(rs) and abs(rs[k + 1]["temperature"] - rs[k]["temperature"]) < 1.0 \
                and _g(rs[k + 1]) - _g(rs[k]) < 10:
            k += 1
        # Ende: solange es in dieselbe Richtung weitergeht (höchstens WINDOW_H Stunden)
        e, sign = k, (1 if dt_jump >= 0 else -1)
        while e + 1 < len(rs) and e - k < WINDOW_H and (
                (temp_event and (rs[e + 1]["temperature"] - rs[e]["temperature"]) * sign >= 1.0)
                or (gust_jump and _g(rs[e + 1]) - _g(rs[e]) >= 10)):
            e += 1
        if e == k:
            e = min(k + 1, len(rs) - 1)
        if rs[e]["dt"] <= now:
            continue  # schon vorbei
        base, end_rec = rs[k], rs[e]
        if temp_event:
            dt_jump = end_rec["temperature"] - base["temperature"]
        gust = max(_g(r) for r in rs[k + 1:e + 1] + rs[e + 1:e + 3])
        start = max(base["dt"], now)
        rain = next((r for r in rs[k + 1:e + 3] if (r.get("precipitation") or 0) >= 0.1), None)
        parts = []
        if temp_event:
            parts.append(f"{round(abs(dt_jump))}° {'kälter' if dt_jump < 0 else 'wärmer'}")
        if gust_jump or gust >= JUMP_GUST_MIN:
            parts.append(f"Böen bis {round(gust)}")
        if rain and rain["dt"] > start:
            parts.append(f"Regen ab {hm(max(rain['dt'] - timedelta(hours=1), start))}")
        running = start <= now + timedelta(minutes=5)
        text = "Umschwung jetzt" if running else f"Umschwung ab {hm(start)} Uhr"
        shown_from = base["dt"] - SHOW_BEFORE
        return {"start": start, "end": end_rec["dt"], "show_from": shown_from,
                "visible": shown_from <= now < end_rec["dt"], "text": text,
                "sub": " · ".join(parts) or "Wetter kippt", "dt": dt_jump, "gust": gust}
    return None


def boundaries(res):
    """Zeiten, zu denen sich die Karte ändert (Bild-Cache): sie erscheint, wird zu „jetzt“ und endet."""
    return [res["show_from"], res["start"], res["end"]] if res else []
