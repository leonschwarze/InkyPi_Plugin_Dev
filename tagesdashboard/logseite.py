"""Protokollseite der Wartung (seit 1.119): die Zeilen von InkyPi und dem Tasten-Dienst aus dem Journal.

Man kommt mit Taste B von der Startseite der Wartung hierher. B wechselt zwischen „Alles“ und „Warnungen/Fehler“,
C blättert zu älteren Zeilen (nach der ältesten Seite wieder von vorn), D geht zurück zur Wartung. Filter, Seite und
der Zeitpunkt des Öffnens stehen in der Zustandsdatei der Tasten (hilfsbild.protokoll_wunsch).

Die Zeilen stehen ungekürzt um ihren Inhalt da (auch Orte und Adressen – so gewollt, das Display hängt in der
Wohnung). Sehr lange Zeilen brechen um und enden nach MAX_UMBRUCH Zeilen mit „…“. Weil die Schrift dicktengleich
ist, lässt sich in Python ausrechnen, wie viele Zeichen und Zeilen auf die Seite passen (`raster`); das Template
muss nichts messen. Die Maße müssen zu `.dg-log` in tagesdashboard.css passen.

Liest nur, wirft nie: Ohne Leserechte oder ohne journalctl steht das auf der Seite.
"""
import json
import logging
import re
from datetime import datetime

from . import hilfsdaten

logger = logging.getLogger(__name__)

EINHEITEN = ["inkypi.service", "inkypi-tasten.service"]
STUNDEN = 24          # so weit reicht das Protokoll zurück
MAX_ZEILEN = 6000     # höchstens so viele Journalzeilen lesen (Speicher: InkyPi hat nur 200 MB)
TIMEOUT = 25          # s; das Journal auf der Speicherkarte ist beim ersten Lesen langsam
ZEICHEN = 0.602       # Breite eines Zeichens der DejaVu Sans Mono, in Schriftgrößen
VORSPANN = 15         # „HH:MM:SS LEVEL “
MAX_UMBRUCH = {"landscape": 2, "portrait": 3}   # höchstens so viele Bildzeilen je Eintrag
# Maße in --u: Schriftgröße, Zeilenhöhe, Rand links/rechts, Höhe ohne Zeilen (Kopf, Filter, Abstände, Tastenleiste)
MASSE = {"landscape": (1.7, 2.5, 1.75, 16.7), "portrait": (1.8, 2.6, 1.6, 24.6)}

_FORMAT = re.compile(r"^(?:\d\d:\d\d:\d\d - )?(DEBUG|INFO|WARNING|ERROR|CRITICAL) - (\S+) - (.*)$", re.S)
_AUSNAHME = re.compile(r"^[A-Za-z_][\w.]*(Error|Exception|Timeout|Exit|Interrupt|Refused|Fehler)\b")
_PROBLEM = re.compile(r"nicht erreichbar|abgelehnt|fehlgeschlagen|unerwarteter Fehler|nicht lesbar|konnte nicht|"
                      r"Failed with result|Failed to start|Main process exited|out of memory|oom-kill", re.I)
STUFEN = {"DEBUG": ("DEBUG", ""), "INFO": ("INFO", "gut"), "WARNING": ("WARN", "bad"),
          "ERROR": ("ERROR", "bad"), "CRITICAL": ("KRIT", "bad")}


def einheit(dims):
    """--u in Pixeln, wie in tagesdashboard.css (.dg)."""
    w, h = dims
    return min(w * 0.0145, h * 0.0098) if h > w else min(w * 0.01, h * 0.01667)


def raster(dims):
    """(Zeichen für den Text, Zeilen je Seite)."""
    w, h = dims
    schrift, zeile, rand, fest = MASSE["portrait" if h > w else "landscape"]
    u = einheit(dims)
    spalten = int((w - 2 * rand * u) / (schrift * ZEICHEN * u)) - VORSPANN
    return max(20, spalten), max(4, int((h / u - fest) / zeile))


def lesen(ab=None, run=None):
    """Journal → [{"t": Unix-Zeit, "stufe": „INFO“ …, "text", "kern"}], älteste zuerst; None = nicht lesbar.

    `kern` = steht auch im Filter „Warnungen/Fehler“. Von einem Python-Traceback (eine Journalzeile je
    Textzeile, nur die erste mit Pegel) gehört dort nur die letzte Zeile mit der Ausnahme hinein."""
    run = run or hilfsdaten._run
    cmd = ["journalctl", "--no-pager", "-q", "-o", "json", "--output-fields=MESSAGE,SYSLOG_IDENTIFIER",
           "--since", f"-{STUNDEN}h", "-n", str(MAX_ZEILEN)]
    for unit in EINHEITEN:
        cmd += ["-u", unit]
    if ab:
        cmd += ["--until", f"@{int(ab)}"]
    out = run(cmd, timeout=TIMEOUT)
    if out is None:   # leer oder gescheitert? _run unterscheidet das nicht – die letzte Zeile überhaupt fragen
        lesbar = run(["journalctl", "-u", EINHEITEN[0], "-n", "1", "--no-pager", "-o", "cat"], timeout=TIMEOUT)
        return [] if lesbar else None
    zeilen, traceback = [], set()
    for roh in out.splitlines():
        try:
            d = json.loads(roh)
            t, msg, wer = int(d["__REALTIME_TIMESTAMP"]) / 1e6, d.get("MESSAGE"), d.get("SYSLOG_IDENTIFIER")
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if isinstance(msg, list):   # Journal liefert Zeilen mit Sonderzeichen als Bytes
            msg = bytes(b for b in msg if isinstance(b, int) and 0 <= b < 256).decode("utf-8", "replace")
        if not isinstance(msg, str) or not msg.strip():
            continue
        m = _FORMAT.match(msg)
        if m:
            traceback.discard(wer)
            stufe, text = m.group(1), m.group(3)
            kern = stufe in ("WARNING", "ERROR", "CRITICAL")
        elif msg.startswith("Traceback ") or wer in traceback:
            traceback.add(wer)
            stufe, text, kern = "ERROR", msg.rstrip(), bool(_AUSNAHME.match(msg))
        else:
            kern = bool(_PROBLEM.search(msg))
            stufe, text = "WARNING" if kern else "INFO", msg
        zeilen.append({"t": t, "stufe": stufe, "text": text.expandtabs(2).rstrip(), "kern": kern})
    return zeilen


def umbrechen(text, breite, hoechstens):
    """Text in höchstens `hoechstens` Zeilen zu `breite` Zeichen; der Rest wird „…“. Einzug bleibt (Traceback)."""
    text = re.sub(r"[\r\n]+\s*", " ", text)
    einzug = len(text) - len(text.lstrip())
    text = " " * min(einzug, 6) + re.sub(r"\s+", " ", text.lstrip())
    out = []
    while text:
        if len(text) <= breite:
            out.append(text)
            break
        if len(out) == hoechstens - 1:
            out.append(text[:breite - 1].rstrip() + "…")
            break
        i = text.rfind(" ", int(breite * 0.6), breite + 1)
        i = i if i > 0 else breite
        out.append(text[:i].rstrip())
        text = text[i:].lstrip()
    return out


def seiten(eintraege, breite, hoehe, hoechstens):
    """Einträge auf Seiten verteilen: Seite 1 trägt die neuesten, die jüngste Zeile steht unten. Ein Eintrag wird
    nie über zwei Seiten geteilt. -> [[(Eintrag, [Textzeilen]), …], …]"""
    alle, seite, frei = [], [], hoehe
    for e in reversed(eintraege):
        teile = umbrechen(e["text"], breite, min(hoechstens, hoehe))
        if len(teile) > frei:
            alle.append(seite[::-1])
            seite, frei = [], hoehe
        seite.append((e, teile))
        frei -= len(teile)
    if seite:
        alle.append(seite[::-1])
    return alle


def leiste(warn, seite, anzahl):
    """Was die Tasten auf dieser Seite tun."""
    if anzahl <= 1:
        c = ("Ältere", "keine weiteren")
    elif seite >= anzahl:
        c = ("Neueste", "wieder von vorn")
    else:
        c = ("Ältere", "eine Seite zurück")
    return [{"letter": a, "title": t, "sub": s, "hell": False} for a, t, s in (
        ("A", "Neu zeichnen", "schließt das Protokoll"),
        ("B", "Filter", "alles zeigen" if warn else "nur Warnungen"),
        ("C",) + c, ("D", "Zurück", "zur Wartung"))]


def build(now, wunsch, dims, run=None):
    """Alles, was das Template braucht. `wunsch` = hilfsbild.protokoll_wunsch()."""
    orientation = "portrait" if dims[1] > dims[0] else "landscape"
    warn = wunsch.get("filter") == "warn"
    try:
        zeilen = lesen(wunsch.get("ab"), run)
    except Exception:
        logger.exception("Protokoll nicht gelesen")
        zeilen = None
    leer = None
    if zeilen is None:
        zeilen, leer = [], "Journal nicht lesbar."
    if warn:
        zeilen = [z for z in zeilen if z["kern"]]
    if not zeilen and not leer:
        leer = f"Keine {'Warnungen oder Fehler' if warn else 'Zeilen'} in den letzten {STUNDEN} Stunden."
    breite, hoehe = raster(dims)
    alle = seiten(zeilen, breite, hoehe, MAX_UMBRUCH[orientation])
    anzahl = max(1, len(alle))
    nr = (max(1, wunsch.get("seite") or 1) - 1) % anzahl + 1   # nach der ältesten Seite wieder von vorn
    zeigen = []
    for e, teile in (alle[nr - 1] if alle else []):
        wort, art = STUFEN[e["stufe"]]
        zeigen.append({"zeit": datetime.fromtimestamp(e["t"], now.tzinfo).strftime("%H:%M:%S"),
                       "wort": wort, "art": art, "teile": teile})
    return {"warn": warn, "seite": nr, "seiten": anzahl, "zeit": now.strftime("%H:%M:%S"), "zeilen": zeigen,
            "leer": leer, "tasten": leiste(warn, nr, anzahl)}
