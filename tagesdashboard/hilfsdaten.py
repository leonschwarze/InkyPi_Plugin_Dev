"""Daten für den Wartungsbildschirm (seit 1.50, Taste D): Zugang zur Weboberfläche und die apt-Updates des Pi
(seit 1.53). Die Kästen der Seite baut diagnose.py, das Protokoll logseite.py (beide seit 1.119).

Alles hier liest nur und wirft nie: Fehlt etwas (anderer Rechner, keine Rechte, Programm nicht installiert),
fehlt einfach die Zeile. Die Wartung ist ein Werkzeug für den Fehlerfall und darf selbst nie einer sein.

Zugriffe auf das System laufen über `_run` (Programme) und `_read` (Dateien); Tests ersetzen beide.
"""
import json
import logging
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
from datetime import datetime

try:
    from . import livestream
except ImportError:  # Tests importieren die Module ohne Paket
    import livestream

logger = logging.getLogger(__name__)

PORT = 80                      # InkyPis Weboberfläche (der Tasten-Dienst ruft dieselbe Adresse auf)
RUN_TIMEOUT = 3                # s je Programm; das Hilfsbild soll schnell sein
APT_TIMEOUT = 180              # s; `apt-get -s` braucht auf dem Pi länger als 20 s (Journal 25.11.: Abbruch nach 20,2 s)
APT_BEFEHL = ["nice", "-n", "19", "env", "LC_ALL=C", "apt-get", "-s", "dist-upgrade"]  # nice: die Zeichenrunde geht vor
APT_HINTERGRUND = True         # Abfrage in einem Hintergrund-Thread (Tests schalten es aus)
APT_INTERVALL_STD = 8          # Stunden zwischen zwei Abfragen → dreimal am Tag (seit 1.55)
APT_FEHLER_STD = 1             # nach einem Fehlschlag früher wieder versuchen
APT_ALT_STD = 30               # Zahl älter als das (Abfrage fällt aus) → „Zahl vom 24.11.“ in Rot
APT_DATEI = "tagesdashboard_apt.json"   # neben InkyPis device.json: überlebt Neustarts
APT_LESEN_VERSUCHE = 4         # Lesen, während die Datei gerade neu geschrieben wird: kurz warten, dann nochmal
APT_LESEN_PAUSE = 0.15         # s
LISTEN_ALT_TAGE = 7            # ältere Paketlisten → „Zahl unsicher“
_apt_zuletzt = {}              # letzter gut gelesener Dateiinhalt: Rückfall, wenn das Lesen scheitert; Tests leeren es
_apt_sperre = threading.Lock()  # gehalten, solange eine Abfrage läuft (nie zwei gleichzeitig)


def _run(cmd, timeout=RUN_TIMEOUT):
    """Programm ausführen, Standardausgabe als Text oder None (nicht da, Fehler, zu langsam, leer)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 and r.stdout.strip() else None


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def _line(name, wert, bad=False):
    return {"name": name, "wert": wert, "bad": bool(bad)}


# ---------------------------------------------------------------------------------------------- Zugang
def lokale_ip():
    """Die IPv4-Adresse, mit der der Pi ins Heimnetz geht. Ein UDP-Socket „verbindet“ sich mit einer
    Adresse aus dem Dokumentationsbereich (RFC 5737): Das schickt kein Paket, lässt aber das Betriebssystem
    die ausgehende Schnittstelle wählen. Ohne Netz → None."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.settimeout(1)
        s.connect(("192.0.2.1", 9))
        ip = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    return None if ip.startswith("127.") or ip == "0.0.0.0" else ip


def zugang(host=None, ip=None, port=PORT):
    """Adresse der Weboberfläche, automatisch aus Hostname und IP. -> {"namen": [Text, …], "qr": URL | None}.
    Der QR-Code trägt die IP-Adresse, weil sie überall geht; „raspi.local“ scheitert an manchen Handys und
    Netzen (mDNS). Ohne IP trägt er den .local-Namen. Ohne beides gibt es keinen Zugang zu zeigen (None)."""
    try:
        if host is None:
            host = socket.gethostname()
        if ip is None:
            ip = lokale_ip()
    except OSError:
        host = host or ""
    host = (host or "").split(".")[0].strip()
    suffix = "" if port == 80 else f":{port}"
    namen, qr = [], None
    if host and host.lower() != "localhost":
        namen.append(f"{host.lower()}.local{suffix}")
        qr = f"http://{host.lower()}.local{suffix}"
    if ip:
        namen.append(f"{ip}{suffix}")
        qr = f"http://{ip}{suffix}"   # die IP geht vor
    if not namen:
        return None
    return {"namen": namen, "qr": qr}


def zugang_mit_qr(daten):
    """Ergänzt den QR-Code als SVG (`svg.qr`, `data-n` für fitQr im Template). Fehler → ohne Code."""
    if not daten:
        return None
    out = dict(daten)
    try:
        out["svg"], _ = livestream.qr_svg(daten["qr"], error="l")  # kleinster Code; das E-Ink-Bild ist scharf
    except Exception:  # segno-Fehler dürfen das Hilfsbild nicht kosten
        logger.exception("QR-Code fürs Hilfsbild nicht erzeugt")
        out["svg"] = None
    return out


# ---------------------------------------------------------------------------------------------- Pi-Updates (apt)
def apt_auswerten(text):
    """Ausgabe von `apt-get -s dist-upgrade` (mit LC_ALL=C) → (Updates, davon Sicherheit) oder None.
    Die Zahl steht in der Schlusszeile („12 upgraded, 2 newly installed, …“); fehlt sie, war die Ausgabe
    unbrauchbar (None statt „0 Updates“). Sicherheit: Zeilen `Inst <Paket> [alt] (neu Quelle1, Quelle2 [arch])`,
    in denen irgendeine Quelle „security“ heißt (Debian-Security:12/stable-security). Neu installierte Pakete
    (ohne `[alt]`, z. B. ein neuer Kernel) zählen nicht als Update."""
    if not text:
        return None
    m = re.search(r"^(\d+) upgraded, \d+ newly installed", text, re.M)
    if not m:
        return None
    sicher = sum(1 for ln in text.splitlines()
                 if re.match(r"Inst \S+ \[[^\]]+\] \(", ln) and re.search(r"security", ln, re.I))
    return int(m.group(1)), sicher


def _kernel_schluessel(name):
    """„6.6.51+rpt-rpi-v8“ → ((6, 6, 51), 0, „+rpt-rpi-v8“); „6.1.0-13-arm64“ → ((6, 1, 0), 13, „-arm64“)."""
    m = re.match(r"(\d+(?:\.\d+)*)(?:-(\d+))?(.*)$", name)
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split(".")), int(m.group(2) or 0), m.group(3)


def neustart_grund(run=None, read=None):
    """Warum ein Neustart aussteht: „kernel“ (unter /lib/modules liegt ein neuerer Kernel derselben Art als der
    laufende), „hinweis“ (das System hat /run/reboot-required angelegt) oder None. Kernel vergleichen wir selbst,
    weil Raspberry Pi OS die Hinweisdatei nicht anlegt."""
    run, read = run or _run, read or _read
    mein = _kernel_schluessel((run(["uname", "-r"]) or "").strip())
    if mein:
        for name in (run(["ls", "/lib/modules"]) or "").split():
            k = _kernel_schluessel(name)
            if k and k[2] == mein[2] and k[:2] > mein[:2]:
                return "kernel"
    if read("/run/reboot-required") is not None or read("/var/run/reboot-required") is not None:
        return "hinweis"
    return None


def listen_alter_tage(now, run=None):
    """Alter der Paketlisten in Tagen (neuester Zeitstempel von update-success-stamp und den *Release-Dateien in
    /var/lib/apt/lists) oder None. `apt-get -s` rechnet nur mit dem, was die Listen wissen: Hat niemand
    `apt update` ausgeführt, ist die Zahl veraltet – das Hilfsbild sagt es dann dazu."""
    out = (run or _run)(["find", "/var/lib/apt/lists", "/var/lib/apt/periodic", "-maxdepth", "1", "(",
                         "-name", "*Release", "-o", "-name", "update-success-stamp", ")", "-printf", "%T@\\n"])
    zeiten = []
    for ln in (out or "").split():
        try:
            zeiten.append(float(ln))
        except ValueError:
            pass
    return max(0.0, (now.timestamp() - max(zeiten)) / 86400) if zeiten else None


def apt_pfad(device_config):
    """Datei neben InkyPis device.json. Ohne InkyPi-Konfiguration (Entwicklungsrechner) None: dann gibt es weder
    Abfrage noch Zeilen – der Entwicklungsrechner fragt nie sein eigenes apt."""
    cfg = getattr(device_config, "config_file", None)
    return os.path.join(os.path.dirname(cfg), APT_DATEI) if isinstance(cfg, str) and cfg else None


def apt_speichern(pfad, daten):
    """Atomar: erst in eine eigene Nebendatei im selben Ordner, dann umbenennen – ein Leser sieht nie eine halbe Datei."""
    tmp = f"{pfad}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(daten, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, pfad)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def apt_lesen(pfad):
    """Gespeicherter Stand (dict) oder None. Ist die Datei gerade im Umbau oder unlesbar, kurz warten und neu
    versuchen; hilft das nicht, gilt der letzte gut gelesene Stand. Wirft nie."""
    if not pfad:
        return None
    for versuch in range(APT_LESEN_VERSUCHE):
        try:
            with open(pfad, encoding="utf-8") as f:
                daten = json.load(f)
            if isinstance(daten, dict) and daten.get("v") == 1:
                _apt_zuletzt["d"] = daten
                return daten
        except FileNotFoundError:
            return _apt_zuletzt.get("d")           # noch nie geschrieben (oder gelöscht)
        except (OSError, ValueError):
            pass                                    # halb geschrieben oder beschädigt
        if versuch + 1 < APT_LESEN_VERSUCHE:
            time.sleep(APT_LESEN_PAUSE)
    logger.warning("Pi-Updates: %s nicht lesbar – letzter bekannter Stand", pfad)
    return _apt_zuletzt.get("d")


def apt_faellig(daten, jetzt):
    """Ist eine neue Abfrage dran? Nie abgefragt → ja; sonst nach `APT_INTERVALL_STD`, nach einem Fehlschlag
    nach `APT_FEHLER_STD` Stunden."""
    if not daten:
        return True
    letzter = daten.get("versuch") or daten.get("t") or 0
    return jetzt - letzter >= (APT_INTERVALL_STD if daten.get("ok") else APT_FEHLER_STD) * 3600


def _apt_lauf(pfad, run):
    """Eine Abfrage ausführen und das Ergebnis speichern; hält dabei `_apt_sperre`."""
    try:
        t0 = time.time()
        erg = apt_auswerten(run(APT_BEFEHL, timeout=APT_TIMEOUT))
        alt = apt_lesen(pfad) or {}
        jetzt = time.time()
        apt_speichern(pfad, {"v": 1, "versuch": jetzt, "ok": bool(erg),
                             "t": jetzt if erg else alt.get("t"),
                             "n": erg[0] if erg else alt.get("n"),
                             "sicher": erg[1] if erg else alt.get("sicher", 0)})
        logger.info("Pi-Updates: %s in %.1f s",
                    f"{erg[0]} ({erg[1]} Sicherheit)" if erg else "nicht ermittelt", jetzt - t0)
    except Exception:
        logger.exception("Pi-Updates nicht ermittelt")
        try:  # den Versuch trotzdem vermerken, sonst fragt jede Runde neu
            alt = apt_lesen(pfad) or {}
            apt_speichern(pfad, {"v": 1, "versuch": time.time(), "ok": False,
                                 "t": alt.get("t"), "n": alt.get("n"), "sicher": alt.get("sicher", 0)})
        except Exception:
            logger.exception("Pi-Updates: Fehlversuch nicht gespeichert")
    finally:
        _apt_sperre.release()


def apt_anstossen(pfad, run=None, jetzt=None):
    """Startet die Abfrage im Hintergrund, wenn sie dran ist (alle `APT_INTERVALL_STD` Stunden) und keine läuft.
    Kehrt sofort zurück, wirft nie. True = gestartet."""
    if not pfad:
        return False
    try:
        if not apt_faellig(apt_lesen(pfad), jetzt if jetzt is not None else time.time()):
            return False
        if not _apt_sperre.acquire(blocking=False):
            return False
        run = run or _run
        try:
            if APT_HINTERGRUND:
                threading.Thread(target=_apt_lauf, args=(pfad, run), name="pi-updates", daemon=True).start()
            else:
                _apt_lauf(pfad, run)
        except Exception:
            if _apt_sperre.locked():
                _apt_sperre.release()
            raise
        return True
    except Exception:
        logger.exception("Pi-Updates nicht angestoßen")
        return False


def apt_lage(now, run=None, read=None, pfad=None):
    """Alles über die Updates des Pi: {"n": Updates oder None, "sicher": davon Sicherheit, "stand_alt": Datum, wenn
    die Zahl älter als `APT_ALT_STD` Stunden ist, "fehler": letzte Abfrage ohne Ergebnis und nie eine Zahl,
    "laeuft": Abfrage läuft gerade, "neustart": Grund oder None, "alter": Alter der Paketlisten in Tagen}.
    Die Zahl kommt aus der Datei (`apt_anstossen` schreibt sie) – hier wird nie auf apt gewartet."""
    run = run or _run
    daten = apt_lesen(pfad) or {}
    stand = daten.get("t")
    stand_alt = None
    if stand and time.time() - stand > APT_ALT_STD * 3600:
        d = datetime.fromtimestamp(stand, now.tzinfo)
        stand_alt = f"{d.day}.{d.month}."
    return {"n": daten.get("n"), "sicher": daten.get("sicher") or 0, "stand_alt": stand_alt,
            "fehler": bool(daten) and daten.get("n") is None and not daten.get("ok"),
            "laeuft": _apt_sperre.locked(),
            "neustart": neustart_grund(run, read), "alter": listen_alter_tage(now, run)}


def apt_zeilen(lage):
    """Zeilen für den Kasten „Updates“ (seit 1.119 in zwei Spalten: Name, Wert). `bad` = rot: Sicherheitsupdates,
    Neustart, veraltete Listen."""
    lines = []
    n = lage.get("n")
    if n is None and lage.get("laeuft"):
        lines.append(_line("Raspberry Pi", "wird geprüft"))
    elif n is None and lage.get("fehler"):
        lines.append(_line("Raspberry Pi", "nicht ermittelt"))
    if n is not None:
        lines.append(_line("Raspberry Pi", f"{n} offen" if n else "aktuell"))
        if n and lage.get("sicher"):
            lines.append(_line("davon Sicherheit", str(lage["sicher"]), bad=True))
        alter = lage.get("alter")
        if alter is not None and alter > LISTEN_ALT_TAGE:
            lines.append(_line("Paketlisten", f"{int(alter)} Tage alt", bad=True))   # die Zahl ist dann unsicher
        if lage.get("stand_alt"):
            lines.append(_line("Zahl vom", lage["stand_alt"], bad=True))             # die Abfrage klemmt
    if lage.get("neustart"):
        lines.append(_line("Neustart nötig", "Kernel" if lage["neustart"] == "kernel" else "ja", bad=True))
    return lines
