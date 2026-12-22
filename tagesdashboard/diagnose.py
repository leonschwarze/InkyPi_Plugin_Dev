"""Startseite der Wartung „Systemdiagnose“ (seit 1.119, Taste D; vorher das Hilfsbild aus hilfsdaten.abschnitte).

Fünf Kästen im Stil eines Diagnoseprogramms: Hardware (Balken), Selbsttest ([ OK ]/[FEHL]), Anzeige, Updates und
die Adresse der Weboberfläche; unten die Tastenleiste, die immer sagt, was die Tasten *gerade* tun. So technisch
es aussieht: Jeder Wert ist gemessen. Was der Pi nicht verrät, fehlt oder steht als „–“ da – nie ein erfundener
Wert, sonst taugte die Seite im Fehlerfall nichts.

Alles hier liest nur und wirft nie. Zugriffe laufen über `run` (Programme) und `read` (Dateien), Vorgabe sind
hilfsdaten._run/_read; sie werden erst beim Aufruf nachgeschlagen, damit Tests sie ersetzen können.
"""
import logging
import os
import re
import shutil
from datetime import datetime

from . import hilfsdaten, pizustand, status as anzeige

logger = logging.getLogger(__name__)

TEMP_ROT = 70        # °C; ab 80 °C drosselt der Pi
TEMP_VOLL = 85       # °C = voller Balken
KARTE_ROT = 1e9      # Byte frei: darunter rot
RAM_ROT = 92         # % belegt
WLAN_SCHWACH = -70   # dBm; schwächer = Warnung
FEHLER_STUNDEN = 24  # so weit zurück sucht der letzte Fehler im Journal
MAX_TESTS = {"landscape": 8, "portrait": 12}   # Zeilen im Kasten Selbsttest
DIENSTE = [          # (Einheit, Name im Bild, immer zeigen?) – die übrigen nur, wenn sie nicht laufen
    ("inkypi.service", "inkypi.service", True),
    ("inkypi-tasten.service", "inkypi-tasten", True),
    ("inkypi-ausschaltbild.service", "inkypi-ausschaltbild", False),
    ("inkypi-update.timer", "inkypi-update", False),
]
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
OK, WARN, FEHL, OFFEN = "ok", "warn", "fehl", "offen"
MARKE = {OK: "[ OK ]", WARN: "[WARN]", FEHL: "[FEHL]", OFFEN: "[ -- ]"}

# Tastenleisten: (Buchstabe, Titel, Zusatz, hervorgehoben?)
TASTEN_START = [("A", "Neu zeichnen", "5 s: Update", False), ("B", "Protokoll", "sonst: Wetter groß", True),
                ("C", "Telemetrie", "5 s: Ruhiges Bild", True), ("D", "Schließen", "5 s: Ausschalten", False)]
TASTE_B_ALT = ("B", "Wetter groß", "", False)   # Tasten-Dienst vor 1.6: B öffnet noch kein Protokoll
TASTE_C_ALT = ("C", "Abfahrt", "5 s: Ruhiges Bild", False)   # vor 1.7: C öffnet noch keine Telemetrie


def _tag(dt, now):
    """„15:41“ heute, „gestern 22:40“, sonst „Mo 22:40“ (innerhalb einer Woche) oder „3.11. 22:40“."""
    hm = f"{dt.hour}:{dt.minute:02d}"
    days = (dt.date() - now.date()).days
    if days == 0:
        return hm
    if days == -1:
        return f"gestern {hm}"
    if days == 1:
        return f"morgen {hm}"
    return f"{WOCHENTAGE[dt.weekday()]} {hm}" if -6 <= days <= 6 else f"{dt.day}.{dt.month}. {hm}"


def _lokal(dt, now):
    try:
        return dt.astimezone(now.tzinfo) if dt.tzinfo is not None and now.tzinfo is not None else dt
    except (ValueError, OSError):
        return dt


def _komma(x, stellen=1):
    return f"{x:.{stellen}f}".replace(".", ",")


def _row(name, wert, art=""):
    """art: "" (Textfarbe), "gut" (grün), "bad" (rot)."""
    return {"name": name, "wert": wert, "art": art}


# ---------------------------------------------------------------------------------------------- Hardware
def _platte():
    return shutil.disk_usage("/")


def hardware(system=None, read=None, platte=None, kerne=None):
    """Balken: [{"name", "wert", "pct", "bad"}]. CPU-Temperatur, Last, Arbeitsspeicher, Speicherkarte."""
    read = read or hilfsdaten._read
    system = pizustand.read_system() if system is None else system
    out = []

    def bar(name, wert, pct, bad=False):
        out.append({"name": name, "wert": wert, "pct": max(1, min(100, round(pct))), "bad": bool(bad)})

    if system.get("temp") is not None:
        t = system["temp"]
        bar("CPU", f"{t:.0f} °C", t / TEMP_VOLL * 100, t >= TEMP_ROT)
    try:
        last, k = float(read("/proc/loadavg").split()[0]), kerne or os.cpu_count() or 1
        bar("LAST", _komma(last, 2), last / k * 100, last > 2 * k)   # voller Balken = alle Kerne ausgelastet
    except (AttributeError, IndexError, ValueError):
        pass
    try:
        mem = dict(re.findall(r"^(\w+):\s+(\d+) kB", read("/proc/meminfo"), re.M))
        ges, frei = int(mem["MemTotal"]) / 1024, int(mem["MemAvailable"]) / 1024
        bar("RAM", f"{ges - frei:.0f}/{ges:.0f} MB", (ges - frei) / ges * 100, (ges - frei) / ges * 100 >= RAM_ROT)
    except (TypeError, KeyError, ZeroDivisionError):
        pass
    try:
        p = (platte or _platte)()
        bar("KARTE", pizustand.free_text(p.free), (p.total - p.free) / p.total * 100, p.free < KARTE_ROT)
    except (OSError, ZeroDivisionError):
        pass
    return out


# ---------------------------------------------------------------------------------------------- Selbsttest
def _dienste(run):
    """[(Name, Text, Zustand)]; nicht installierte Einheiten (LoadState=not-found) fehlen."""
    out = run(["systemctl", "show", "-p", "Id", "-p", "LoadState", "-p", "ActiveState", "-p", "SubState"]
              + [u for u, _, _ in DIENSTE])
    werte = {}
    for block in re.split(r"\n\s*\n", (out or "").strip()):
        kv = dict(ln.split("=", 1) for ln in block.splitlines() if "=" in ln)
        werte[kv.get("Id")] = kv
    tests = []
    for unit, name, immer in DIENSTE:
        kv = werte.get(unit)
        if not kv or kv.get("LoadState") == "not-found":
            continue
        aktiv = kv.get("ActiveState", "")
        if aktiv in ("active", "activating", "reloading"):
            if immer:
                tests.append((name, "aktiv", OK))
        else:
            text = {"failed": "fehlgeschlagen", "inactive": "gestoppt", "deactivating": "wird beendet"}
            tests.append((name, text.get(aktiv, aktiv or "unbekannt"), FEHL))
    return tests


def _netz(read, ip):
    """WLAN mit Signalstärke, sonst die Adresse im Kabelnetz."""
    for ln in (read("/proc/net/wireless") or "").splitlines()[2:]:
        teile = ln.split()
        try:
            dbm = int(float(teile[3].rstrip(".")))
        except (IndexError, ValueError):
            continue
        if ip:
            return ("WLAN", f"{dbm} dBm", OK if dbm >= WLAN_SCHWACH else WARN)
    return ("Netzwerk", ip, OK) if ip else ("Netzwerk", "keine Verbindung", FEHL)


def _strom(volt):
    if not volt:
        return None
    if volt.get("now"):
        return ("Stromversorgung", "Unterspannung", FEHL)
    if volt.get("since_boot"):
        return ("Stromversorgung", "war zu schwach", WARN)
    return ("Stromversorgung", "stabil", OK)


def _signatur(info):
    if not info or not info.get("eingerichtet"):
        return ("Signatur", "nicht eingerichtet", OFFEN)
    if info.get("fremd"):
        return ("Signatur", f"v{info.get('plugin')} nicht signiert", WARN)
    inst = info.get("installiert")
    return ("Signatur", f"v{inst['version']} gültig", OK) if inst else ("Signatur", "noch kein Stand", OFFEN)


def _quellen(uebersicht, now, platz, breite=34):
    """Datenquellen der letzten Zeichenrunde: Ausfälle einzeln, danach die übrigen – einzeln, solange `platz`
    reicht, sonst die letzten in einer Zeile zusammen."""
    if not uebersicht:
        return [("Datenquellen", "noch kein Abruf", OFFEN)]
    platz = max(1, platz)
    weg = [(n, f"seit {anzeige.since_text(s, now)}", FEHL) for n, s in uebersicht if s]
    gut = [n for n, s in uebersicht if not s]
    if len(weg) > platz or (len(weg) == platz and gut):
        halt = platz - 1
        return weg[:halt] + [(f"{len(weg) - halt} weitere Quellen", "nicht erreichbar", FEHL)] if len(weg) > halt else weg
    frei = platz - len(weg)
    if len(gut) <= frei:
        return weg + [(n, "erreichbar", OK) for n in gut]
    einzeln, rest = gut[:frei - 1], gut[frei - 1:]
    namen = ", ".join(rest)
    if len(namen) > breite:
        namen = f"{len(rest)} {'weitere ' if einzeln or weg else ''}Datenquellen"
    return weg + [(n, "erreichbar", OK) for n in einzeln] + [(namen, "erreichbar", OK)]


def selbsttest(now, uebersicht, update_info=None, volt=None, ip=None, run=None, read=None, zeilen=8):
    """Zeilen [{"name", "wert", "marke", "zustand"}], höchstens `zeilen` viele (die Quellen teilen sich den Rest)."""
    run, read = run or hilfsdaten._run, read or hilfsdaten._read
    vorn = _dienste(run)
    uhr = (run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"]) or "").strip().lower()
    if uhr in ("yes", "no"):   # Antwort unklar → keine Behauptung
        vorn.append(("Zeitserver", "synchron" if uhr == "yes" else "nicht abgeglichen", OK if uhr == "yes" else FEHL))
    vorn.append(_netz(read, ip))
    strom = _strom(volt)
    if strom:
        vorn.append(strom)
    hinten = [_signatur(update_info)]
    tests = vorn + _quellen(uebersicht, now, zeilen - len(vorn) - len(hinten)) + hinten
    return [{"name": n, "wert": w, "zustand": z, "marke": MARKE[z]} for n, w, z in tests]


# ---------------------------------------------------------------------------------------------- Anzeige
def _laufzeit(sek):
    """„4 d 02:11“."""
    m = int(sek // 60)
    d, h, m = m // 1440, m // 60 % 24, m % 60
    return (f"{d} d " if d else "") + f"{h:02d}:{m:02d}"


def bild(now, draw, night_win=None, uptime=None, run=None):
    """Wann zuletzt gezeichnet wurde, wann das nächste Bild kommt, Takt, Nachtbild, Laufzeit, Kernel.

    `draw` = hilfsbild.last_draw(): der letzte *echte* Zeichenvorgang des Dashboards. Bewusst nicht InkyPis
    `refresh_time`: InkyPi zählt jeden Aufruf (z. B. alle 5 min), auch wenn das Dashboard nur sein gemerktes
    Bild zurückgibt und das Display in Ruhe bleibt."""
    draw = draw or {}
    at, nxt, every = draw.get("at"), draw.get("next"), draw.get("every")
    out = [_row("zuletzt", _tag(_lokal(at, now), now) if isinstance(at, datetime) else "–")]
    if isinstance(nxt, datetime):
        nxt = _lokal(nxt, now)
        out.append(_row("nächstes Bild", "gleich" if nxt <= now else f"≈ {_tag(nxt, now)}"))
    if isinstance(every, (int, float)) and not isinstance(every, bool) and every > 0:
        out.append(_row("Takt", f"{round(every)} min" if every < 120 else f"{round(every) // 60} Std."))
    if night_win:
        out.append(_row("Nachtbild", f"{night_win[0].hour}:{night_win[0].minute:02d}"))
    if uptime is not None:
        out.append(_row("Laufzeit", _laufzeit(uptime)))
    m = re.match(r"\d+(?:\.\d+)*", ((run or hilfsdaten._run)(["uname", "-r"]) or "").strip())
    if m:
        out.append(_row("Kernel", m.group(0)))
    return out


# ---------------------------------------------------------------------------------------------- Updates, Fehler
def updates(info, lage):
    """Dashboard (signierte Freigabe) und Raspberry Pi (apt)."""
    out = []
    if info and info.get("eingerichtet"):
        lauf = info.get("lauf")
        if info.get("bereit"):
            out.append(_row("Dashboard", f"{info['bereit']} bereit"))
        elif lauf and not lauf["ok"]:
            out.append(_row("Dashboard", "Update-Fehler", "bad"))
        elif info.get("installiert") and not info.get("fremd"):
            out.append(_row("Dashboard", "aktuell", "gut"))
        else:
            out.append(_row("Dashboard", f"v{info.get('plugin')}"))
    for z in hilfsdaten.apt_zeilen(lage):
        out.append(_row(z["name"], z["wert"], "bad" if z["bad"] else "gut" if z["wert"] == "aktuell" else ""))
    return out


def letzter_fehler(now, run=None):
    """{"wann", "text"} der neuesten Fehlerzeile der letzten 24 Stunden, {"wann": None, "text": „Kein Fehler …“}
    oder None (Journal nicht lesbar: „kein Fehler“ wäre dann eine Behauptung ohne Grundlage).

    Gesucht wird der Pegelname in InkyPis Zeilenformat; `-p err` fände nichts, weil systemd die Pegel der
    Python-Ausgabe nicht kennt. „Traceback“ allein zählt nicht mit: Die Zeile steht im Journal nach der
    ERROR-Zeile und gewänne bei `-r` immer, sagt aber nichts."""
    run = run or hilfsdaten._run
    out = run(["journalctl", "-u", "inkypi.service", "--since", f"-{FEHLER_STUNDEN}h", "--no-pager",
               "-o", "short-iso", "-r", "-n", "1", "-g", " - (ERROR|CRITICAL) - "], timeout=8)
    m = re.search(r"^(\S+)\s+\S+\s+\S+?\[\d+\]:\s*(.*)", out or "", re.M)
    if not m:
        lesbar = run(["journalctl", "-u", "inkypi.service", "-n", "1", "--no-pager", "-o", "cat"], timeout=8)
        return {"wann": None, "text": f"Kein Fehler in {FEHLER_STUNDEN} Stunden"} if lesbar else None
    try:
        wann = _tag(_lokal(datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S%z"), now), now)
    except ValueError:
        wann = ""
    text = re.sub(r"^(?:\d\d:\d\d:\d\d - )?(?:ERROR|CRITICAL) - \S+ - ", "", m.group(2).strip())
    return {"wann": wann, "text": re.sub(r"\s+", " ", text)}


# ---------------------------------------------------------------------------------------------- Zusammenbau
def _sicher(was, fn, ersatz):
    try:
        return fn()
    except Exception:  # ein Kasten weniger ist besser als keine Wartungsseite
        logger.exception("Wartung: %s nicht gelesen", was)
        return ersatz


def tasten(protokoll_moeglich=True, telemetrie_moeglich=True):
    alt = {} if protokoll_moeglich else {"B": TASTE_B_ALT}
    if not telemetrie_moeglich:
        alt["C"] = TASTE_C_ALT
    return [{"letter": a, "title": t, "sub": s, "hell": h} for a, t, s, h in (alt.get(k[0], k) for k in TASTEN_START)]


def build(version, now, orientation="landscape", draw=None, night_win=None, update_info=None, uebersicht=(),
          apt_datei=None, protokoll_moeglich=True, telemetrie_moeglich=True):
    """Alles, was das Template für die Startseite braucht."""
    system = _sicher("Messwerte", pizustand.read_system, {})
    zugang = _sicher("Zugang", lambda: hilfsdaten.zugang_mit_qr(hilfsdaten.zugang()), None)
    ip = _sicher("Adresse", hilfsdaten.lokale_ip, None)
    lage = _sicher("Pi-Updates", lambda: hilfsdaten.apt_lage(now, pfad=apt_datei), {})
    return {
        "version": version or "", "host": next((n for n in (zugang or {}).get("namen", []) if ".local" in n), ""),
        "zeit": now.strftime("%H:%M:%S"), "zugang": zugang,
        "adresse": (zugang or {}).get("namen", [""])[-1],   # die IP, wenn es eine gibt
        "hardware": _sicher("Hardware", lambda: hardware(system), []),
        "tests": _sicher("Selbsttest", lambda: selbsttest(now, uebersicht, update_info, system.get("volt"), ip,
                                                          zeilen=MAX_TESTS[orientation]), []),
        "anzeige": _sicher("Anzeige", lambda: bild(now, draw, night_win, system.get("uptime")), []),
        "updates": _sicher("Updates", lambda: updates(update_info, lage), []),
        "fehler": _sicher("Letzter Fehler", lambda: letzter_fehler(now), None),
        "tasten": tasten(protokoll_moeglich, telemetrie_moeglich),
    }
