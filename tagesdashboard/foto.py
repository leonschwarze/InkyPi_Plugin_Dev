"""
Fotowetter (seit 1.78): eine Karte, wenn sich die Kamera heute lohnt.

Aus der Stundenvorhersage (Bright Sky) und den Sonnenzeiten wird das beste Foto-Motiv des Tages gesucht.
Es gibt vier Motive, in dieser Rangfolge (das Seltenste zuerst; die Goldene Stunde allein ist kein Anlass – Leons Wahl):

  1. Neuschnee   – es hat in den 12 Stunden vor Sonnenaufgang geschneit, die Luft ist höchstens 1,5 °C warm
                   (Fenster: Sonnenaufgang bis drei Stunden danach)
  2. Nebel       – Bright Sky meldet Nebel oder Sicht unter 1 km (Fenster: Sonnenaufgang bis vier Stunden danach)
  3. Raureif     – Reif nach klarer Frostnacht (dieselbe Regel wie der Glätte-Hinweis; Sonnenaufgang bis +3 h)
  4. Abendrot    – um den Sonnenuntergang halb offener Himmel (30–80 % Wolken), trocken, gute Sicht.
                   Das ist eine Faustregel: ob es wirklich glüht, hängt von hohen Wolken ab, die die
                   Vorhersage nicht kennt – deshalb steht dort „möglich“.

Heute zählt nur, was noch kommt (das Fenster ist noch nicht vorbei); abends nach dem Wechsel auf „morgen“
(switchHour) gilt der nächste Tag. Das Ergebnis ist stabil: Die Texte hängen am Fenster, nicht an der Uhrzeit,
das Bild ändert sich also nur, wenn ein Fenster zu Ende geht (`edge`).
"""

from datetime import timedelta

HOUR = timedelta(hours=1)
SNOW_BEFORE = timedelta(hours=12)     # Schnee in dieser Zeit vor Sonnenaufgang zählt als Neuschnee
SNOW_TEMP = 1.5                       # °C: darüber taut er
MORNING_SNOW = timedelta(hours=3)
MORNING_FOG = timedelta(hours=4)
MORNING_REIF = timedelta(hours=3)
FOG_VIS = 1000                        # m Sichtweite, darunter Nebel
RED_CLOUD = (30, 80)                  # % Bewölkung für Abendrot
RED_VIS = 8000                        # m: bei schlechterer Sicht kein Abendrot
PROB_MAX = 30                         # % Regenrisiko höchstens
RAIN_MM = 0.1
WET = {"rain", "snow", "sleet", "hail", "thunderstorm"}
SNOWY = {"snow", "sleet"}

KINDS = ("schnee", "nebel", "reif", "abendrot")   # Rangfolge


def hm(dt):
    return f"{dt.hour}:{dt.minute:02d}"


def _hour_for(records, t):
    """Stundenwert, der den Zeitpunkt t abdeckt (Bright Sky: Wert gilt für die Stunde VOR dem Zeitstempel)."""
    for r in records:
        if r["dt"] - HOUR <= t < r["dt"]:
            return r
    return None


def _cloud(r):
    c = r.get("cloud_cover")
    return 100 if c is None else c


def _dry(r):
    if (r.get("precipitation") or 0) >= RAIN_MM or r.get("icon") in WET or r.get("condition") in WET:
        return False
    p = r.get("precipitation_probability")
    return p is None or p < PROB_MAX


def _snowing(r):
    return (r.get("condition") in SNOWY or r.get("icon") in SNOWY)


def _fog(r):
    vis = r.get("visibility")
    return r.get("icon") == "fog" or (vis is not None and vis < FOG_VIS)


def _until(dt):
    """„9 Uhr“ für das Ende eines Morgenfensters: die volle Stunde, in der es endet."""
    return f"{dt.hour} Uhr"


def _temp(r):
    t = r.get("temperature")
    return None if t is None else f"{round(t)}°".replace("-", "−")


def _window(records, a, b, pred):
    """(erste, letzte) Stunde im Fenster a–b, in der pred gilt, oder None."""
    hits = [r for r in records if a < r["dt"] and r["dt"] - HOUR < b and pred(r)]
    return (hits[0], hits[-1]) if hits else None


def _morning(records, sr, kind):
    """Neuschnee, Nebel oder Raureif am Morgen oder None. Ergebnis: (Ende, Zeile 2)."""
    if kind == "schnee":
        before = [r for r in records if sr - SNOW_BEFORE <= r["dt"] <= sr + HOUR and _snowing(r)]
        at = _hour_for(records, sr + HOUR)
        if before and at is not None and (at.get("temperature") is None or at["temperature"] <= SNOW_TEMP):
            sub = "Schnee über Nacht" + (" · " + _temp(at) if _temp(at) else "")
            return sr + MORNING_SNOW, sub
    elif kind == "nebel":
        win = _window(records, sr - timedelta(minutes=30), sr + MORNING_FOG, _fog)
        if win:
            last = win[1]
            vis = min((r.get("visibility") for r in records if win[0]["dt"] <= r["dt"] <= last["dt"]
                       if r.get("visibility") is not None), default=None)
            sub = f"Sicht unter {max(100, round(vis, -2)) / 1000:.1f} km".replace(".", ",") if vis else "dichter Nebel"
            if vis is None or vis >= FOG_VIS:
                sub = "dichter Nebel"
            return last["dt"], sub
    return None


def find(records, now, d, sun, reif=None):
    """Bestes Foto-Motiv am Tag d oder None.
    records: Stundenwerte mit "dt" (aware datetime); sun: (Sonnenaufgang, Sonnenuntergang);
    reif: Funktion r → True, wenn in dieser Stunde Reif liegt (glaette.reason_at == "Reif"), sonst entfällt Raureif.
    Ergebnis: {"kind", "start", "end", "top", "sub"} – top/sub sind die zwei Kartenzeilen."""
    if not records or not sun or not sun[0] or not sun[1]:
        return None
    sr, ss = sun
    day = "Foto morgen" if d != now.date() else "Foto"
    found = []

    def add(kind, a, b, top, sub):
        if b > now:
            found.append({"kind": kind, "start": a, "end": b, "top": f"{day}: {top}", "sub": sub})

    m = _morning(records, sr, "schnee")
    if m:
        add("schnee", sr, m[0], f"Neuschnee bis etwa {_until(m[0])}", m[1])
    m = _morning(records, sr, "nebel")
    if m:
        add("nebel", sr, m[0], f"Nebel bis etwa {_until(m[0])}", m[1])
    if reif:
        win = _window(records, sr, sr + MORNING_REIF, reif)
        if win:
            end = win[1]["dt"]
            add("reif", sr, end, f"Raureif bis etwa {_until(end)}", "Frost und feuchte Luft · klare Nacht")

    # Abendrot: halb offener Himmel in der Stunde vor und nach dem Sonnenuntergang
    around = [r for r in (_hour_for(records, ss - timedelta(minutes=30)), _hour_for(records, ss + timedelta(minutes=10)))
              if r is not None]
    if around and all(_dry(r) and RED_CLOUD[0] <= _cloud(r) <= RED_CLOUD[1]
                      and (r.get("visibility") is None or r["visibility"] >= RED_VIS) for r in around):
        cloud = round(sum(_cloud(r) for r in around) / len(around))
        a, b = ss - timedelta(minutes=15), ss + timedelta(minutes=25)
        add("abendrot", a, b, f"Abendrot möglich ab {hm(a)}", f"Wolken {cloud} % · Sonnenuntergang {hm(ss)}")

    if not found:
        return None
    best = min(found, key=lambda x: KINDS.index(x["kind"]))
    return best
