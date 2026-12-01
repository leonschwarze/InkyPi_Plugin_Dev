"""Tasten am Inky Impression (seit 1.49): Zustandsdatei und Hilfsbild.

Der Tasten-Dienst (Ordner tasten/, ein eigener systemd-Dienst neben InkyPi) liest die vier Tasten und
spricht InkyPi über dessen Weboberfläche an (POST /display_plugin_instance). Das Dashboard weiß dann
aber noch nicht, *warum* es gerade neu zeichnen soll. Das sagt ihm eine kleine Datei neben InkyPis
device.json (STATE_FILE), die der Dienst schreibt und dieses Modul liest:

    {"v": 1, "neu": 7, "hilfe_bis": 1764076800.5}

  neu         Zähler, der mit jedem „Jetzt neu zeichnen“ (Taste A) und jedem Schließen des Hilfsbilds
              um eins steigt. Ändert er sich, überspringt das Dashboard beim nächsten Zeichnen beide
              Bild-Caches – sonst käme „bis zu quietMinutes lang dasselbe Bild“ zurück und der Tastendruck
              bliebe unsichtbar.
  hilfe_bis   Unix-Zeit, bis zu der das Hilfsbild (Taste D) stehen soll; 0 oder in der Vergangenheit =
              kein Hilfsbild.
  wetter_bis  dasselbe für die Seite „Wetter groß“ (Taste B, seit 1.56).
  weiter_bis  dasselbe für die Seite „Weiter“ (Taste C kurz, seit 1.64).
  ruhig_bis   dasselbe für das ruhige Bild, die Tageskunst mit Wetterkarte (Taste C, seit 1.57); seit 1.58 ohne Ablauf (zehn Jahre).
              Es steht immer nur eine der Seiten; geraten mehrere in die Datei, gewinnt das Hilfsbild, dann
              die Wetterseite, dann „Weiter“, dann das ruhige Bild (seit 1.64: Taste C lang).

Warum eine Datei und nicht „Jetzt aktualisieren“: InkyPis Weg für externe Aufrufe,
/display_plugin_instance, ist kein ManualRefresh – `_manual_refresh()` im Dashboard erkennt ihn nicht.

Nachts (Nachtbild) tut das Dashboard nichts: kein Hilfsbild, die Caches bleiben. Der Dienst prüft das
ebenfalls (er liest dafür dieselben Einstellungen), aber maßgeblich ist, was hier steht.

Nach dem Hilfsbild zeichnet das Dashboard einmal frisch (Caches übersprungen), auch wenn die Datei das
nicht eigens verlangt – abgelaufen ist abgelaufen, der Dienst muss dafür nur noch einmal anstoßen.
"""
import json
import logging
import os
import tempfile

logger = logging.getLogger(__name__)

STATE_FILE = "tasten_zustand.json"
HILFE_SEKUNDEN = 180   # so lange steht das Hilfsbild (der Dienst setzt hilfe_bis = jetzt + HILFE_SEKUNDEN);
                       # Zeichnen und Display brauchen davon etwa eine Minute – zu sehen ist es rund zwei
WETTER_SEKUNDEN = 180  # ebenso für die Wetterseite (Taste B, seit 1.56); muss zu tasten.WETTER_SEKUNDEN passen
WEITER_SEKUNDEN = 180  # ebenso für die Seite „Weiter“ (Taste C kurz, seit 1.64); muss zu tasten.WEITER_SEKUNDEN passen
RUHIG_SEKUNDEN = 10 * 365 * 86400   # das ruhige Bild (Taste C) hat kein Ende, bis C noch einmal gedrückt wird (seit 1.58); muss zu tasten.RUHIG_SEKUNDEN passen
SEITEN = [("hilfe_bis", "hilfe"), ("wetter_bis", "wetter"), ("weiter_bis", "weiter"), ("ruhig_bis", "ruhig")]   # Schlüssel in der Datei -> Seite; Rangfolge: die erste laufende gewinnt
LANG_SEKUNDEN = 5      # so lange hält man eine Taste für den langen Druck (seit 1.56); muss zu tasten.LANG_SEKUNDEN passen

_seen_neu = None       # zuletzt gesehener Zähler (Modulspeicher; nach einem Neustart zählt der erste Blick als neu)
_hilfe_war = False     # beim letzten Zeichnen stand eine Seite (Hilfsbild, Wetter, ruhiges Bild) → danach einmal frisch zeichnen
_last_draw = None      # letzter echter Zeichenvorgang des Dashboards (seit 1.51), siehe note_draw


def state_path(device_config):
    """Datei neben InkyPis device.json; ohne InkyPi-Konfiguration im Temp-Ordner (wie pizustand)."""
    cfg = getattr(device_config, "config_file", None)
    base = os.path.dirname(cfg) if isinstance(cfg, str) and cfg else tempfile.gettempdir()
    return os.path.join(base, STATE_FILE)


def load(path):
    """Inhalt der Datei oder {} (fehlt, kaputt, kein Wörterbuch) – ein Fehler hier darf nie das Bild kosten."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _bis(state, key, now):
    """Läuft die Seite, deren Ende unter `key` steht, noch? (Zahl, kein bool, in der Zukunft)"""
    until = state.get(key)
    return isinstance(until, (int, float)) and not isinstance(until, bool) and now.timestamp() < until


def pruefen(path, now, night=False):
    """Was haben die Tasten dem Dashboard aufgetragen? -> (seite, frisch)   (seit 1.56)

    seite     None (normales Bild), "hilfe" (Taste D), "wetter" (Taste B) oder "ruhig" (Taste C, seit 1.57) – nie im
              Nachtbild
    frisch    Bild-Caches diesmal überspringen (neuer Zähler, oder eine Seite ist gerade vorbei)

    Der Zähler gilt mit diesem Aufruf als gesehen – auch nachts (dann ist der Tastendruck zu spät
    gekommen und wird nicht später nachgeholt)."""
    global _seen_neu, _hilfe_war
    state = load(path)
    neu = state.get("neu")
    frisch = neu is not None and neu != _seen_neu and not night   # nachts bleibt der Cache (das Nachtbild friert ein)
    _seen_neu = neu
    seite = None
    if not night:
        seite = next((name for key, name in SEITEN if _bis(state, key, now)), None)
    if seite:
        _hilfe_war = True
        return seite, frisch
    if _hilfe_war:
        _hilfe_war = False
        frisch = frisch or not night   # nach einer Seite einmal frisch zeichnen – nachts gilt wie immer der Cache
    return None, frisch


def check(path, now, night=False):
    """Wie pruefen(), aber nur für das Hilfsbild (seit 1.49) -> (hilfe_an, frisch). Bleibt für die Tests."""
    seite, frisch = pruefen(path, now, night)
    return seite == "hilfe", frisch


def note_draw(at, next_at=None, every_min=None):
    """Merkt sich, wann das Dashboard zuletzt wirklich ein neues Bild gebaut hat (seit 1.51).

    Fürs Hilfsbild zählt, was auf dem Display passiert, nicht InkyPis Takt: InkyPi ruft das Plugin im
    Playlist-Takt (z. B. 5 min) und schreibt dabei jedes Mal `refresh_time` fort – auch wenn das Dashboard
    nur sein gemerktes Bild zurückgibt und das Display in Ruhe bleibt. Hier steht deshalb nur, was
    generate_image tatsächlich gezeichnet hat.

    at         Zeitpunkt dieses Zeichnens
    next_at    wann das Dashboard das nächste Mal neu zeichnet (frühestens; Cache-Ende oder nächste
               Fenstergrenze, im Zugfenster der nächste Takt), None = unbekannt
    every_min  Abstand in Minuten, nach dem es sonst neu zeichnet („alle 30 min“), None = kein fester Abstand
               (Nachtbild: einmal pro Nacht bzw. stündlich mit lebender Stadt)
    """
    global _last_draw
    _last_draw = {"at": at, "next": next_at, "every": every_min}


def last_draw():
    """Der letzte echte Zeichenvorgang (Wörterbuch aus note_draw) oder None, solange seit dem Start nichts gezeichnet wurde."""
    return dict(_last_draw) if _last_draw else None


def reset():
    """Nur für Tests: Modulspeicher zurücksetzen."""
    global _seen_neu, _hilfe_war, _last_draw
    _seen_neu, _hilfe_war, _last_draw = None, False, None


KEYS = [
    # (Buchstabe, Titel, Zusatz, Titel bei langem Druck) – Titel None = nicht belegt
    ("A", "Neu zeichnen", f"Holt frische Daten, dauert etwa eine Minute. {LANG_SEKUNDEN} s halten: Update jetzt", "Update"),
    ("B", "Wetter groß", f"Noch einmal drücken schließt es, sonst nach {WETTER_SEKUNDEN // 60} Minuten", None),
    ("C", "Abfahrt", f"Verbindungen zu deinen Haltestellen und wann es weitergeht. Noch einmal drücken schließt sie, sonst nach {WEITER_SEKUNDEN // 60} Minuten. {LANG_SEKUNDEN} s halten: ruhiges Bild", "Ruhiges Bild"),
    ("D", "Diese Hilfe", f"Noch einmal drücken schließt sie, sonst nach {HILFE_SEKUNDEN // 60} Minuten. {LANG_SEKUNDEN} s halten: Pi herunterfahren", "Ausschalten"),
]


MAX_LANG = 3     # bis zu so vielen Problemen steht die ausführliche Zeile („Kalender 3× weg (1 Std. 20 min, …)“)
MAX_ZEILEN = 4   # darüber nur noch die Kurzformen, höchstens so viele, dann „+ N weitere“


def pi_lines(pi_parts):
    """Zeilen des Kastens „Zustand des Pi“ aus pizustand.parts(): Probleme zuerst, dann die Fakten (online, Temperatur,
    Speicher). Das Hilfsbild hat viel weniger Platz als die Fußzeile der Wochenvorschau und kürzt deshalb nicht
    mit Auslassungspunkten, sondern nimmt bei vielen Problemen die Kurzform und zählt den Rest."""
    parts = pi_parts or []
    problems = [p for p in parts if p.get("kind") == "problem"]
    facts = [p["text"] for p in parts if p.get("kind") != "problem"]
    if len(problems) <= MAX_LANG:
        return [p["text"] for p in problems] + facts
    lines = [p.get("short") or p["text"] for p in problems[:MAX_ZEILEN]]
    if len(problems) > MAX_ZEILEN:
        lines.append(f"+ {len(problems) - MAX_ZEILEN} weitere")
    return lines + facts


def build(version, now, pi_parts, night_text=None):
    """Alles, was das Template fürs Hilfsbild braucht."""
    return {
        "tasten": [{"letter": k, "title": t, "sub": s, "lang": lg} for k, t, s, lg in KEYS],
        "lang_s": LANG_SEKUNDEN,
        "version": version or "",
        "stand": f"{now.hour}:{now.minute:02d}",
        "pi": pi_lines(pi_parts),
        "night_text": night_text,
    }


def night_text(night_win):
    """„Im Nachtbild (23:00–6:00 Uhr) ruhen die Tasten.“ – leer, wenn es kein Nachtbild gibt."""
    if not night_win:
        return None
    a, b = night_win
    return f"Im Nachtbild ({a.hour}:{a.minute:02d}–{b.hour}:{b.minute:02d} Uhr) ruhen die Tasten."
