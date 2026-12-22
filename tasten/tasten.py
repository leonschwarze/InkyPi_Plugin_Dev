"""Tasten für InkyPi: Die vier Tasten A bis D des Inky Impression 7,3″ (seit 1.0).

InkyPi kennt keine Tasten. Dieser kleine Dienst läuft deshalb neben InkyPi (systemd-Dienst
`inkypi-tasten.service`), liest die Tasten und spricht InkyPi über dessen Weboberfläche an – genau wie der
Knopf „Display“ dort. Das Display selbst gehört weiter InkyPi; der Dienst fasst es nie an.

Belegung (kurz = unter 1 s, lang = 5 s halten):
  A  kurz  Jetzt neu zeichnen – das Dashboard zeichnet mit frischen Daten, ohne seinen Bild-Cache
     lang  Update jetzt       – startet `inkypi-update` (signiertes Update, wie der Knopf in den Einstellungen)
  B  kurz  Wetterseite        – „Wetter groß“ (Dashboard, seit 1.56); noch einmal B schließt sie, sonst nach 3 Minuten
  C  kurz  Seite Abfahrt      – Verbindungen von zu Hause zu festen Haltestellen und Aufbruchzeiten (Dashboard, seit 1.64 / Tasten 1.5); noch einmal C schließt sie, sonst nach 3 Minuten
     lang  Ruhiges Bild       – Tageskunst mit Wetterkarte (Dashboard, seit 1.57); noch einmal C lang schließt es, ebenso der Beginn des Nachtbilds (kein Zeitablauf)
  D  kurz  Wartung            – Systemdiagnose: Hardware, Selbsttest, Updates; noch einmal D schließt sie, sonst nach 3 Minuten
     lang  Ausschalten        – `systemctl poweroff` (das Ausschaltbild zeigt dann „Bis bald“); die LED bleibt an
Solange die Wartung offen ist, führt B kurz ins Protokoll (seit 1.6, braucht Dashboard 1.119): die Zeilen aus dem
Journal. Dort wechselt B den Filter (alles / nur Warnungen und Fehler), C blättert zu älteren Zeilen, D geht zurück
zur Wartung, A zeichnet neu und schließt. C kurz führt aus der Wartung zur Telemetrie (seit 1.7, braucht Dashboard
1.121): Zeiten, Verläufe, Prozessor. Dort geht C zurück zur Wartung, B ins Protokoll, D schließt. Jeder Druck gibt
wieder 3 Minuten. Was die Tasten gerade tun, steht unten im Bild.
Der lange Druck (seit 1.1): Wer eine Taste länger als 1 s hält, bei dem blinkt die LED – das heißt „langer Druck
läuft“. Loslassen vor 5 s bricht ab (es passiert nichts); nach 5 s löst die Aktion aus, noch bevor man loslässt.
Nachts (im Nachtbild des Dashboards) tun die Tasten nichts, auch nicht lang.

Die Antwort von InkyPi kommt erst, wenn das Display fertig ist (Zeichnen plus Bildwechsel, grob 30–60 s).
Die LED des Boards (GPIO 13) leuchtet in dieser Zeit. Tasten, die währenddessen gedrückt werden, zählen
nicht – sonst stauten sich Aufträge, und das Display zeichnete minutenlang weiter.

Wie das Dashboard erfährt, was es tun soll: über die kleine Datei `tasten_zustand.json` neben InkyPis
device.json (siehe tagesdashboard/hilfsbild.py). Der Dienst schreibt sie, das Dashboard liest sie.

Aufrufe:
  tasten.py                 der Dienst (systemd): Tasten lesen, Aufträge ausführen
  tasten.py --druck A|B|D   die Aktion einer Taste ausführen, ohne die Taste zu drücken (Test des Weges bis
                            zum Display; der Dienst darf dabei laufen); mit --lang die des langen Drucks
                            (Achtung: D --lang fährt den Pi wirklich herunter)
  tasten.py --probe         Prüfung bei der Installation: Einstellungen, Dashboard in der Playlist, GPIO-Chip
  tasten.py --version

Fehler halten den Dienst nie an: Jeder wird protokolliert (journalctl -u inkypi-tasten -f).
"""
import argparse
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, time as dtime
from pathlib import Path

VERSION = "1.7"
INKYPI = Path("/usr/local/inkypi")
DEVICE_JSON = INKYPI / "src" / "config" / "device.json"
STATE_FILE = DEVICE_JSON.with_name("tasten_zustand.json")   # muss zu hilfsbild.STATE_FILE im Dashboard passen
INKYPI_URL = "http://127.0.0.1:80"
REQUEST_TIMEOUT = 240      # s, InkyPi antwortet erst, wenn das Display fertig ist
DASHBOARD_ID = "tagesdashboard"

PINS = {"A": 5, "B": 6, "C": 16, "D": 24}   # BCM-Nummern, von oben nach unten (beim 13,3″ liegt C auf 25)
LED_PIN = 13                                # LED des Boards (Pimoroni-Beispiel: an, solange das Display arbeitet)
DEBOUNCE_MS = 20                            # Kontaktprellen
HILFE_SEKUNDEN = 180                        # muss zu hilfsbild.HILFE_SEKUNDEN im Dashboard passen
PROTOKOLL_SEKUNDEN = 180                    # ebenso hilfsbild.PROTOKOLL_SEKUNDEN (Protokoll der Wartung, seit 1.6)
TELEMETRIE_SEKUNDEN = 180                   # ebenso hilfsbild.TELEMETRIE_SEKUNDEN (Telemetrie der Wartung, seit 1.7)
WETTER_SEKUNDEN = 180                       # ebenso hilfsbild.WETTER_SEKUNDEN (Wetterseite, Taste B, seit 1.1)
WEITER_SEKUNDEN = 180                       # ebenso hilfsbild.WEITER_SEKUNDEN (Seite „Weiter“, Taste C kurz, seit 1.5)
RUHIG_SEKUNDEN = 10 * 365 * 86400               # „ohne Ende“ (zehn Jahre): das ruhige Bild (Taste C) bleibt, bis C noch einmal gedrückt wird (seit 1.3); ebenso hilfsbild.RUHIG_SEKUNDEN
LANG_SEKUNDEN = 5                           # so lange hält man für den langen Druck; muss zu hilfsbild.LANG_SEKUNDEN passen
KURZ_MAX = 1.0                              # s: kürzer = kurzer Druck; ab hier blinkt die LED („langer Druck läuft“)
BLINK_TAKT = 0.25                           # s, Wechsel der LED beim Warnblinken
UPDATE_BEFEHL = Path("/usr/local/bin/inkypi-update")
UPDATE_UNIT = "inkypi-update-jetzt"         # wie freigabe.UNIT im Dashboard (zwei Läufe zugleich lehnt systemd ab)
POLL = 1.0                                  # s, höchstens so lange wartet die Schleife auf eine Taste

# Nachtfenster so lesen wie das Dashboard (Standardwerte und Regeln aus tagesdashboard.py: DEFAULTS, SINCE_VERSION, _opt)
NIGHT_DEFAULTS = {"nightEnabled": "true", "nightFrom": "23:00", "nightTo": "06:00"}
NIGHT_SINCE = 5            # cfgVersion, ab der es den Schalter nightEnabled gibt


def log(msg):
    print(msg, flush=True)   # landet im Journal (journalctl -u inkypi-tasten)


# ------------------------------------------------------------------ device.json und Playlists
def load_device(path=DEVICE_JSON):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def local_now(device):
    tz = (device or {}).get("timezone") or "Europe/Berlin"
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(tz))
    except Exception:
        return datetime.now()


def _playlists(device):
    return ((device.get("playlist_config") or {}).get("playlists")) or []


def active_playlist(device, now):
    """Die Playlist, die InkyPi gerade abspielt (wie PlaylistManager.determine_active_playlist und
    ausschaltbild.active_instance): aktive Playlists (start ≤ jetzt < end, auch über Mitternacht), die kürzeste
    gewinnt. Auch eine aktive Playlist ohne Plugins gilt – InkyPi zeigt dann nichts, wir dann auch nicht."""
    hm = now.strftime("%H:%M")

    def active(p):
        start, end = p.get("start_time", "00:00"), p.get("end_time", "24:00")
        return start <= hm < end if start <= end else (hm >= start or hm < end)

    def minutes(p):
        h1, m1 = map(int, p.get("start_time", "00:00").split(":"))
        h2, m2 = map(int, p.get("end_time", "24:00").split(":"))
        d = (h2 * 60 + m2) - (h1 * 60 + m1)
        return d if d > 0 else d + 24 * 60

    candidates = sorted((p for p in _playlists(device) if active(p)), key=minutes)
    return candidates[0] if candidates else None


def active_instance(device, now):
    """Die Instanz, die InkyPi gerade zeigt: (Playlist, Plugin-ID, Name, Einstellungen) oder None."""
    p = active_playlist(device, now)
    if not p or not p.get("plugins"):
        return None
    idx = p.get("current_plugin_index")
    inst = p["plugins"][idx] if isinstance(idx, int) and 0 <= idx < len(p["plugins"]) else p["plugins"][0]
    return p["name"], inst["plugin_id"], inst["name"], inst.get("plugin_settings") or {}


def dashboard_instance(device, now):
    """Die Dashboard-Instanz: die gerade gezeigte, wenn sie das Dashboard ist, sonst die erste in der aktiven
    Playlist, zuletzt die erste in irgendeiner Playlist (dann kennt man wenigstens seine Einstellungen).
    -> (Playlist, Plugin-ID, Name, Einstellungen, in_aktiver_Playlist) oder None."""
    current = active_instance(device, now)
    if current and current[1] == DASHBOARD_ID:
        return current + (True,)
    p = active_playlist(device, now)
    for pl, in_active in ((p, True),) + tuple((q, False) for q in _playlists(device) if q is not p):
        for inst in (pl or {}).get("plugins") or []:
            if inst.get("plugin_id") == DASHBOARD_ID:
                return pl["name"], inst["plugin_id"], inst["name"], inst.get("plugin_settings") or {}, in_active
    return None


# ------------------------------------------------------------------ Nacht
def parse_hhmm(text):
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", text or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return dtime(int(m.group(1)), int(m.group(2)))


def night_opt(settings, key):
    """Einstellung wie Tagesdashboard._opt: Mit cfgVersion bedeutet ein fehlender Schalter „aus“ (ab der Version,
    die ihn kennt), sonst gilt der Standard."""
    default = NIGHT_DEFAULTS[key]
    if key == "nightEnabled" and "cfgVersion" in settings:
        saved = int(settings["cfgVersion"]) if str(settings["cfgVersion"]).isdigit() else 1
        if saved < NIGHT_SINCE:
            return settings.get(key) or default
        return settings.get(key, "false")
    return settings.get(key) or default


def is_night(settings, now):
    """Liegt `now` im Nachtfenster des Dashboards (wie ansichten.in_window)? Ohne Dashboard-Einstellungen
    (leeres Wörterbuch) gelten die Standardwerte des Dashboards."""
    if night_opt(settings, "nightEnabled") != "true":
        return False
    start, end = parse_hhmm(night_opt(settings, "nightFrom")), parse_hhmm(night_opt(settings, "nightTo"))
    if not start or not end or start == end:
        return False
    t = now.time().replace(second=0, microsecond=0)
    return (start <= t < end) if start <= end else (t >= start or t < end)


# ------------------------------------------------------------------ Zustandsdatei
def read_state(path=STATE_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(state, path=STATE_FILE):
    """Atomar schreiben (Zwischendatei + os.replace): Das Dashboard liest sie mitten im Zeichnen, nie halb."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ------------------------------------------------------------------ InkyPi ansprechen
def _http(url, data=None, timeout=10):
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                 headers={"Content-Type": "application/json"} if data is not None else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


SEITEN = {  # Schlüssel in der Zustandsdatei -> (Name im Protokoll und im Rückgabewort, Dauer in s)
    "hilfe_bis": ("hilfe", "Wartung", lambda: HILFE_SEKUNDEN),
    "protokoll_bis": ("protokoll", "Protokoll", lambda: PROTOKOLL_SEKUNDEN),   # seit 1.6, nur aus der Wartung heraus
    "telemetrie_bis": ("telemetrie", "Telemetrie", lambda: TELEMETRIE_SEKUNDEN),   # seit 1.7, nur aus der Wartung heraus
    "wetter_bis": ("wetter", "Wetterseite", lambda: WETTER_SEKUNDEN),
    "weiter_bis": ("weiter", "Seite Abfahrt", lambda: WEITER_SEKUNDEN),
    "ruhig_bis": ("ruhig", "Ruhiges Bild", lambda: RUHIG_SEKUNDEN),
}
BELEGUNG = {   # (Taste, lang?) -> Aktion; alles andere ist nicht belegt
    ("A", False): "neu", ("A", True): "update",
    ("B", False): "wetter",
    ("C", False): "weiter", ("C", True): "ruhig",   # seit 1.5: C kurz = Weiter, C lang = ruhiges Bild
    ("D", False): "hilfe", ("D", True): "ausschalten",
}
KONTEXT = {    # offene Seite -> was ein kurzer Druck dort stattdessen tut (seit 1.6); alles andere wie in BELEGUNG
    "hilfe_bis": {"B": "protokoll", "C": "telemetrie"},                        # C seit 1.7
    "telemetrie_bis": {"B": "protokoll", "C": "hilfe", "D": "telemetrie"},     # C zurück zur Wartung, D schließt
    "protokoll_bis": {"B": "filter", "C": "aelter", "D": "hilfe"},
}


class Dienst:
    """Die Aktionen der Tasten, ohne GPIO (so lässt sich alles ohne Hardware prüfen).

    led(an: bool) schaltet die LED; clock() liefert die Unix-Zeit; post(url, daten, timeout) ruft InkyPi;
    run_cmd(args, ...) startet Programme (systemd-run, systemctl); sleep(s) wartet beim LED-Blinken."""

    def __init__(self, device_path=DEVICE_JSON, state_path=STATE_FILE, base=INKYPI_URL, led=None, clock=time.time,
                 post=_http, now=None, run_cmd=subprocess.run, sleep=time.sleep, update_cmd=UPDATE_BEFEHL):
        self.device_path, self.state_path, self.base = device_path, state_path, base
        self.led = led or (lambda on: None)
        self.clock, self.post = clock, post
        self.run_cmd, self.sleep, self.update_cmd = run_cmd, sleep, update_cmd
        self.now = now or None           # Tests: feste Ortszeit; sonst aus der Zeitzone in device.json
        # Unix-Zeit, zu der die jeweilige Seite abläuft (dann noch einmal frisch zeichnen); es steht nur eine zugleich
        self.ends = dict.fromkeys(SEITEN)
        state = read_state(state_path)
        for key in SEITEN:
            until = state.get(key)
            if isinstance(until, (int, float)) and not isinstance(until, bool) and until > self.clock():
                self.ends[key] = float(until)  # nach einem Neustart des Dienstes das Ende der laufenden Seite nicht verlieren

    @property
    def help_end(self):
        """Ende der Wartung (wie bis 1.0; die Wetterseite hat `ends["wetter_bis"]`)."""
        return self.ends["hilfe_bis"]

    @help_end.setter
    def help_end(self, value):
        self.ends["hilfe_bis"] = value

    # -- Hilfen
    def _local_now(self, device):
        return self.now() if callable(self.now) else (self.now or local_now(device))

    def _set_state(self, **changes):
        state = read_state(self.state_path)
        state["v"] = 1
        state["dienst"] = VERSION   # daran erkennt das Dashboard, ob es „B Protokoll“ (ab 1.6) und „C Telemetrie“ (ab 1.7) anbieten darf
        state.update(changes)
        write_state(state, self.state_path)
        return state

    def _bump(self, **changes):
        """Zähler `neu` um eins erhöhen (das Dashboard zeichnet dann ohne Bild-Cache)."""
        n = read_state(self.state_path).get("neu")
        return self._set_state(neu=(n if isinstance(n, int) and not isinstance(n, bool) else 0) + 1, **changes)

    def _seiten_zu(self):
        """Alle Seiten als beendet merken -> die Änderungen für die Zustandsdatei (alle Enden auf 0)."""
        self.ends = dict.fromkeys(SEITEN)
        return dict.fromkeys(SEITEN, 0)

    def _display(self, playlist, plugin_id, name):
        """InkyPis Knopf „Display“: zeigt die Instanz, antwortet erst nach dem Bildwechsel. LED an, solange das läuft."""
        body = json.dumps({"playlist_name": playlist, "plugin_id": plugin_id, "plugin_instance": name}).encode()
        t0 = time.monotonic()
        self.led(True)
        try:
            self.post(self.base + "/display_plugin_instance", body, REQUEST_TIMEOUT)
        except urllib.error.HTTPError as e:
            reason = e.read().decode("utf-8", "replace")[:200].strip()
            log(f"InkyPi hat abgelehnt ({e.code}): {reason}")
            return False
        except Exception as e:
            log(f"InkyPi nicht erreichbar: {type(e).__name__}: {e}")
            return False
        finally:
            self.led(False)
        log(f"Display fertig: {name} ({plugin_id}, Playlist {playlist}) nach {time.monotonic() - t0:.1f} s")
        return True

    def _blink(self, n, dauer=0.15):
        """Rückmeldung an der LED: n-mal kurz an und aus."""
        for _ in range(n):
            self.led(True)
            self.sleep(dauer)
            self.led(False)
            self.sleep(dauer)

    # -- Tasten
    def press(self, letter, lang=False):
        """Aktion einer Taste (lang = 5 s gehalten). Gibt ein Stichwort zurück (fürs Protokoll und die Tests):
        „neu“, „hilfe-auf“, „hilfe-zu“, „wetter-auf“, „wetter-zu“, „weiter-auf“, „weiter-zu“, „ruhig-auf“, „ruhig-zu“, „update“, „update-laeuft“, „kein-update“, „aus“,
        „protokoll-auf“, „protokoll-filter“, „protokoll-aelter“, „nacht“, „frei“, „keine-playlist“, „kein-dashboard“, „fehler“."""
        art = "lang" if lang else "kurz"
        aktion = BELEGUNG.get((letter, bool(lang)))
        if not aktion:
            log(f"Taste {letter} ({art}): nicht belegt")
            return "frei"
        try:
            device = load_device(self.device_path)
        except (OSError, ValueError) as e:
            log(f"Taste {letter} ({art}): device.json nicht lesbar ({e})")
            return "fehler"
        now = self._local_now(device)
        dash = dashboard_instance(device, now)
        if dash and is_night(dash[3], now):   # ohne Dashboard gibt es kein Nachtbild, an dem man sich richten könnte
            log(f"Taste {letter} ({art}): Nachtbild – nichts getan")
            return "nacht"
        aktion = aktion if lang else self._kontext(letter, aktion)
        if aktion in ("protokoll", "filter", "aelter"):
            return self._protokoll(aktion, dash)
        if aktion == "neu":
            return self._neu(device, now)
        if aktion == "update":
            return self._update()
        if aktion == "ausschalten":
            return self._ausschalten()
        return self._seite(f"{aktion}_bis", dash)  # „hilfe“ -> hilfe_bis, „wetter“ -> wetter_bis, „ruhig“ -> ruhig_bis

    def _kontext(self, letter, aktion):
        """Auf manchen Seiten tut ein kurzer Druck etwas anderes als sonst (KONTEXT)."""
        for key, tasten in KONTEXT.items():
            if self.ends[key] and self.ends[key] > self.clock():
                return tasten.get(letter, aktion)
        return aktion

    def _protokoll(self, aktion, dash):
        """Protokoll der Wartung: öffnen, Filter wechseln oder zu älteren Zeilen blättern (seit 1.6).

        `protokoll_ab` hält den Zeitpunkt des Öffnens fest: Das Dashboard zeigt nur Zeilen bis dahin. Sonst rückten
        beim Blättern ständig neue nach (jeder Druck schreibt selbst welche), und Seite 2 finge jedes Mal woanders an.
        Die Seitenzahl zählt einfach hoch; wie viele Seiten es gibt, weiß nur das Dashboard (es fängt danach vorn an)."""
        if not dash or not dash[4]:
            log("Protokoll: kein Dashboard in der aktiven Playlist – keine Seite")
            return "kein-dashboard"
        now_ts = self.clock()
        alt = read_state(self.state_path)
        filter_, seite, ab = alt.get("protokoll_filter"), alt.get("protokoll_seite"), alt.get("protokoll_ab")
        filter_ = filter_ if filter_ in ("alle", "warn") else "alle"
        seite = seite if isinstance(seite, int) and not isinstance(seite, bool) and seite > 0 else 1
        if aktion == "protokoll":
            filter_, seite, ab = "alle", 1, now_ts
        elif aktion == "filter":
            filter_, seite = "warn" if filter_ == "alle" else "alle", 1
        else:
            seite += 1
        changes = self._seiten_zu()
        self.ends["protokoll_bis"] = changes["protokoll_bis"] = now_ts + PROTOKOLL_SEKUNDEN
        self._set_state(**changes, protokoll_filter=filter_, protokoll_seite=seite, protokoll_ab=ab)
        log(f"Protokoll: {'nur Warnungen und Fehler' if filter_ == 'warn' else 'alles'}, Seite {seite}")
        if not self._display(*dash[:3]):
            self.ends["protokoll_bis"] = None
            self._set_state(protokoll_bis=0)
            return "fehler"
        return {"protokoll": "protokoll-auf", "filter": "protokoll-filter", "aelter": "protokoll-aelter"}[aktion]

    def _neu(self, device, now):
        target = active_instance(device, now)
        if not target:
            log("Taste A: keine aktive Playlist mit Plugins – nichts zu zeichnen")
            return "keine-playlist"
        playlist, plugin_id, name, _ = target
        self._bump(**self._seiten_zu())   # auch eine offene Seite schließt A
        log(f"Taste A: neu zeichnen ({name})")
        return "neu" if self._display(playlist, plugin_id, name) else "fehler"

    def _seite(self, key, dash):
        """Wartung (Taste D) oder Wetterseite (Taste B): auf, wenn zu; zu, wenn schon offen. Es steht nur eine."""
        wort, titel, dauer = SEITEN[key]
        if not dash or not dash[4]:
            log(f"{titel}: kein Dashboard in der aktiven Playlist – keine Seite")
            return "kein-dashboard"
        playlist, plugin_id, name = dash[:3]
        now_ts = self.clock()
        if self.ends[key] and self.ends[key] > now_ts:   # läuft schon → schließen
            self._bump(**self._seiten_zu())
            log(f"{titel} schließen")
            return f"{wort}-zu" if self._display(playlist, plugin_id, name) else "fehler"
        changes = self._seiten_zu()   # die andere Seite (falls offen) fällt weg, das Dashboard zeigt nur eine
        self.ends[key] = now_ts + dauer()
        changes[key] = self.ends[key]
        self._set_state(**changes)
        log(f"{titel} für {dauer()} s" if dauer() < 86400 else f"{titel} bis zum nächsten Druck")
        ok = self._display(playlist, plugin_id, name)
        if not ok:
            self.ends[key] = None
            self._set_state(**{key: 0})
        return f"{wort}-auf" if ok else "fehler"

    def _update(self):
        """A lang: das signierte Update jetzt starten – dasselbe wie der Knopf in den Einstellungen des Dashboards
        (freigabe.starten): als eigene systemd-Einheit, weil `inkypi-update` InkyPi neu startet und ein Kindprozess
        dieses Dienstes dabei nicht sicher wäre. Rückmeldung an der LED: dreimal kurz = gestartet."""
        if not Path(self.update_cmd).exists():
            log("Taste A (lang): Update – signierte Updates sind nicht eingerichtet (/usr/local/bin/inkypi-update fehlt)")
            self._blink(2, 0.6)
            return "kein-update"
        programm = shutil.which("systemd-run") or "/usr/bin/systemd-run"
        try:
            r = self.run_cmd([programm, f"--unit={UPDATE_UNIT}", "--collect", "--quiet",
                              "--description=InkyPi: signiertes Update (Taste A)", str(self.update_cmd)],
                             capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as e:
            log(f"Taste A (lang): Update konnte nicht gestartet werden ({type(e).__name__}: {e})")
            self._blink(2, 0.6)
            return "fehler"
        if r.returncode != 0:
            text = (r.stderr or "").strip()[:160]
            log(f"Taste A (lang): Update nicht gestartet: {text}")
            self._blink(2, 0.6)
            return "update-laeuft" if "already" in text else "fehler"
        log("Taste A (lang): Update gestartet (inkypi-update-jetzt)")
        self._blink(3)
        return "update"

    def _ausschalten(self):
        """D lang: den Pi herunterfahren. Das ist das normale Ausschalten (wie „Shutdown“ in InkyPi): Das Ausschaltbild
        des Ausschaltbild-Dienstes reagiert darauf. Die LED bleibt an, bis das System sie ausmacht."""
        log("Taste D (lang): Pi wird heruntergefahren")
        self.led(True)
        try:
            r = self.run_cmd(["systemctl", "poweroff"], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as e:
            self.led(False)
            log(f"Taste D (lang): Herunterfahren fehlgeschlagen ({type(e).__name__}: {e})")
            return "fehler"
        if r.returncode != 0:
            self.led(False)
            log(f"Taste D (lang): systemctl poweroff meldet: {(r.stderr or '').strip()[:160]}")
            return "fehler"
        return "aus"

    # -- Zeit
    def due(self):
        """Fällige Arbeit ohne Tastendruck: Eine Seite (Wartung, Wetter) ist abgelaufen → das Dashboard einmal frisch
        zeichnen. Der Zeitpunkt sitzt in der Zustandsdatei; hier muss nur noch jemand InkyPi anstoßen."""
        now_ts = self.clock()
        if self.ends.get("ruhig_bis"):   # das ruhige Bild hat kein Ablaufdatum – aber die Nacht beendet es (seit 1.4)
            try:
                device = load_device(self.device_path)
                dash = dashboard_instance(device, self._local_now(device))
                nacht = bool(dash) and is_night(dash[3], self._local_now(device))
            except (OSError, ValueError):
                nacht = False
            if nacht:   # still beenden: das Dashboard zeigt nachts ohnehin das Nachtbild, ein Neuzeichnen wäre zu viel
                self.ends["ruhig_bis"] = None
                self._set_state(ruhig_bis=0)
                log("Ruhiges Bild: Nachtbild beginnt – beendet")
                return "ruhig-nacht"
        abgelaufen = [k for k, v in self.ends.items() if v is not None and now_ts >= v]
        if not abgelaufen:
            return None
        key = abgelaufen[0]
        wort, titel, _ = SEITEN[key]
        self.ends[key] = None
        try:
            device = load_device(self.device_path)
        except (OSError, ValueError) as e:
            log(f"{titel} abgelaufen, device.json nicht lesbar ({e})")
            return "fehler"
        now = self._local_now(device)
        dash = dashboard_instance(device, now)
        if not dash or not dash[4]:
            return "kein-dashboard"
        self._bump(**{key: 0})
        log(f"{titel} abgelaufen: Dashboard zeichnet neu")
        return f"{wort}-ende" if self._display(*dash[:3]) else "fehler"

    def next_deadline(self):
        """Sekunden bis zur nächsten Aufgabe ohne Taste (None = keine)."""
        ends = [v for v in self.ends.values() if v is not None]
        return max(0.0, min(ends) - self.clock()) if ends else None


class Halter:
    """Wer hält welche Taste, seit wann? (ohne GPIO; Zeiten in Sekunden einer monotonen Uhr)

    Eine Taste löst erst beim Loslassen aus (kurz, unter KURZ_MAX), außer beim langen Druck: Der löst nach
    LANG_SEKUNDEN aus, ohne dass man loslässt. Dazwischen (KURZ_MAX bis LANG_SEKUNDEN) blinkt die LED, und
    Loslassen bricht ab. Ein Loslassen ohne Druck (der Druck ging in einem Auftrag verloren) zählt nicht."""

    def __init__(self, lang=LANG_SEKUNDEN, kurz_max=KURZ_MAX):
        self.lang, self.kurz_max = lang, kurz_max
        self.runter_seit = {}    # Taste -> Zeit des Drückens
        self.ausgeloest = set()  # Tasten, deren langer Druck schon ausgelöst hat (das Loslassen danach zählt nicht)

    def runter(self, letter, t):
        self.runter_seit[letter] = t   # ein neuer Druck ersetzt einen alten (dessen Loslassen ging verloren)
        self.ausgeloest.discard(letter)

    def hoch(self, letter, t):
        """-> "kurz", "abbruch" oder None (nichts zu tun)."""
        t0 = self.runter_seit.pop(letter, None)
        if t0 is None:
            return None
        if letter in self.ausgeloest:
            self.ausgeloest.discard(letter)
            return None
        dauer = t - t0
        if dauer < self.kurz_max:
            return "kurz"
        return "abbruch" if dauer < self.lang else "lang"   # „lang“ nur, wenn faellig() ihn verpasst hat

    def faellig(self, jetzt):
        """Eine Taste, die jetzt lang genug gehalten wurde (und noch nicht ausgelöst hat), sonst None."""
        for letter, t0 in self.runter_seit.items():
            if letter not in self.ausgeloest and jetzt - t0 >= self.lang:
                self.ausgeloest.add(letter)
                return letter
        return None

    def blinken(self, jetzt):
        """Läuft gerade ein langer Druck (länger als KURZ_MAX gehalten, noch nicht ausgelöst)?"""
        return any(jetzt - t0 >= self.kurz_max for l, t0 in self.runter_seit.items() if l not in self.ausgeloest)

    def naechste(self, jetzt):
        """Sekunden bis zum nächsten Ereignis ohne GPIO-Flanke (Blinken beginnt/wechselt, langer Druck fällig), sonst None."""
        waits = []
        for letter, t0 in self.runter_seit.items():
            if letter in self.ausgeloest:
                continue
            waits.append(t0 + self.lang - jetzt)
            waits.append(BLINK_TAKT if jetzt - t0 >= self.kurz_max else t0 + self.kurz_max - jetzt)
        return max(0.0, min(waits)) if waits else None

    def vergessen(self):
        """Nach einem Auftrag: alles Gemerkte verwerfen (die Flanken dazu wurden mit drain() verworfen)."""
        self.runter_seit.clear()
        self.ausgeloest.clear()


# ------------------------------------------------------------------ GPIO
HINT_PYTHON = "Mit InkyPis Python starten: sudo /usr/local/inkypi/venv_inkypi/bin/python tasten.py"


def import_gpiod():
    try:
        import gpiod
    except ImportError as e:
        raise SystemExit(f"Das Paket gpiod fehlt ({e}).\n{HINT_PYTHON}")
    try:
        from gpiod.line import Bias, Direction, Edge, Value  # noqa: F401
    except ImportError:
        raise SystemExit(f"Dieses gpiod ist zu alt (Version 1.x, es fehlt gpiod.line).\n{HINT_PYTHON}")
    return gpiod


def find_chip(gpiod):
    """Den GPIO-Chip der 40-poligen Leiste suchen (Label „pinctrl-…“ bei Pi 3, 4 und 5)."""
    problems = []
    for path in sorted(glob.glob("/dev/gpiochip*")):
        try:
            if not gpiod.is_gpiochip_device(path):
                continue
            chip = gpiod.Chip(path)
            label = chip.get_info().label
        except PermissionError:
            raise SystemExit(f"{path}: keine Berechtigung. Mit sudo starten.")
        except OSError as e:
            problems.append(f"{path}: {e}")
            continue
        if re.match(r"pinctrl-", label):
            return chip
        chip.close()
    raise SystemExit("Kein GPIO-Chip „pinctrl-…“ gefunden. " + " ".join(problems))


def request_buttons(gpiod, chip, pins):
    from gpiod.line import Bias, Direction, Edge
    settings = gpiod.LineSettings(direction=Direction.INPUT, bias=Bias.PULL_UP, edge_detection=Edge.BOTH,
                                  debounce_period=timedelta(milliseconds=DEBOUNCE_MS))
    try:
        return chip.request_lines(consumer="inkypi-tasten", config=dict.fromkeys(pins.values(), settings))
    except OSError as e:
        raise SystemExit(f"Tasten-Leitungen konnten nicht angefordert werden: {e}\n"
                         "Läuft schon ein Tasten-Dienst oder ein Tastentest?")


def request_led(gpiod, chip):
    """LED des Boards als Ausgang (aus). Ohne LED (Leitung belegt) läuft der Dienst trotzdem; led() tut dann nichts."""
    from gpiod.line import Direction, Value
    try:
        req = chip.request_lines(consumer="inkypi-tasten-led",
                                 config={LED_PIN: gpiod.LineSettings(direction=Direction.OUTPUT,
                                                                     output_value=Value.INACTIVE)})
    except OSError as e:
        log(f"LED (GPIO {LED_PIN}) nicht verfügbar, weiter ohne: {e}")
        return lambda on: None

    def led(on):
        try:
            req.set_value(LED_PIN, Value.ACTIVE if on else Value.INACTIVE)
        except OSError as e:
            log(f"LED: {e}")
    return led


def drain(req):
    """Alles verwerfen, was sich in der Warteschlange angesammelt hat (Tasten, die während eines Auftrags gedrückt
    wurden – sonst liefe jeder davon hinterher noch einmal ab). Gibt die verworfenen Ereignisse zurück."""
    events = []
    while req.wait_edge_events(timedelta(0)):
        events += req.read_edge_events()
    return events


def run(dienst_factory=Dienst, mono=time.monotonic):
    gpiod = import_gpiod()
    chip = find_chip(gpiod)
    by_pin = {pin: letter for letter, pin in PINS.items()}
    req = request_buttons(gpiod, chip, PINS)
    led = request_led(gpiod, chip)
    dienst = dienst_factory(led=led)
    halter = Halter()
    state = {"blink": False}
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    signal.signal(signal.SIGINT, lambda *_: stop.append(1))
    FALLING, RISING = gpiod.EdgeEvent.Type.FALLING_EDGE, gpiod.EdgeEvent.Type.RISING_EDGE

    def ausfuehren(letter, lang):
        led(False)
        state["blink"] = False
        try:
            dienst.press(letter, lang=lang)
        except Exception as e:  # Zusatz: der Dienst läuft weiter, was auch passiert
            log(f"Taste {letter}: unerwarteter Fehler {type(e).__name__}: {e}")
        skipped = [e for e in drain(req) if e.event_type == FALLING]
        if skipped:   # Loslassen zählt nicht mit, nur Drücke
            log(f"{len(skipped)} Tastendrücke während des Auftrags verworfen")
        halter.vergessen()

    log(f"Tasten {VERSION}: A=GPIO {PINS['A']} neu zeichnen/Update, B=GPIO {PINS['B']} Wetter, "
        f"C=GPIO {PINS['C']} Weiter/ruhiges Bild, D=GPIO {PINS['D']} Wartung/Ausschalten – bereit")
    try:
        while not stop:
            timeout = POLL
            wait = dienst.next_deadline()
            if wait is not None:
                timeout = min(timeout, max(0.05, wait))
            hold = halter.naechste(mono())
            if hold is not None:
                timeout = min(timeout, max(0.02, hold))
            if req.wait_edge_events(timedelta(seconds=timeout)):
                for ev in req.read_edge_events():
                    letter = by_pin.get(ev.line_offset)
                    t = ev.timestamp_ns / 1e9   # Zeit der Flanke selbst (monotone Uhr wie time.monotonic), nicht der Verarbeitung
                    if ev.event_type == FALLING:
                        halter.runter(letter, t)
                    elif ev.event_type == RISING:
                        art = halter.hoch(letter, t)
                        if art in ("kurz", "lang"):
                            ausfuehren(letter, art == "lang")
                            break   # der Rest dieser Lieferung gehört zum Auftrag und ist verworfen
                        if art == "abbruch":
                            log(f"Taste {letter}: langer Druck abgebrochen (vor {LANG_SEKUNDEN} s losgelassen)")
            lang = halter.faellig(mono())
            if lang:
                log(f"Taste {lang}: {LANG_SEKUNDEN} s gehalten")
                ausfuehren(lang, True)
            blink = halter.blinken(mono())   # LED blinkt, solange ein langer Druck läuft
            if blink:
                an = int(mono() / BLINK_TAKT) % 2 == 0
                led(an)
                state["blink"] = True
            elif state["blink"]:
                led(False)
                state["blink"] = False
            try:
                if dienst.due() is not None:
                    drain(req)   # während des Neuzeichnens Gedrücktes zählt nicht
                    halter.vergessen()
            except Exception as e:
                log(f"Ablauf einer Seite: unerwarteter Fehler {type(e).__name__}: {e}")
    finally:
        led(False)
        req.release()
        chip.close()
    log("Tasten: beendet")
    return 0


# ------------------------------------------------------------------ Aufrufe
def probe():
    """Installationsprüfung: gelingt alles, was der Dienst braucht? (ohne etwas zu zeichnen)"""
    ok = True
    try:
        device = load_device()
        now = local_now(device)
        print(f"device.json: gelesen, Zeitzone {device.get('timezone') or 'Europe/Berlin'}, Ortszeit {now:%H:%M}")
    except (OSError, ValueError) as e:
        print(f"device.json: NICHT lesbar ({e}) – ist InkyPi unter {INKYPI} installiert?")
        return 1
    dash = dashboard_instance(device, now)
    if dash:
        where = "in der aktiven Playlist" if dash[4] else "nur in einer inaktiven Playlist (D braucht die aktive)"
        print(f"Dashboard: Instanz „{dash[2]}“ {where}")
        print(f"Nachtbild jetzt: {'ja – die Tasten ruhen' if is_night(dash[3], now) else 'nein'}")
        ok &= bool(dash[4])
    else:
        print("Dashboard: keine Instanz in den Playlists – A funktioniert, D nicht")
    cur = active_instance(device, now)
    print("Aktive Instanz: " + (f"{cur[2]} ({cur[1]}, Playlist {cur[0]})" if cur else "keine – A hätte nichts zu zeichnen"))
    if os.access(STATE_FILE.parent, os.W_OK):
        print(f"Zustandsdatei: {STATE_FILE} kann geschrieben werden")
    else:
        print(f"Zustandsdatei: {STATE_FILE.parent} ist NICHT beschreibbar (mit sudo starten)")
        ok = False
    try:
        _http(INKYPI_URL + "/", timeout=5)
        print("InkyPi-Weboberfläche: antwortet")
    except Exception as e:
        print(f"InkyPi-Weboberfläche: antwortet nicht ({e}) – läuft inkypi.service? (A und D brauchen sie)")
    gpiod = import_gpiod()
    chip = find_chip(gpiod)
    req = request_buttons(gpiod, chip, PINS)
    req.release()
    chip.close()
    print("GPIO: Chip gefunden, Tasten-Leitungen frei")
    print("Update (A lang): " + ("inkypi-update ist eingerichtet" if UPDATE_BEFEHL.exists()
                                 else "inkypi-update fehlt – A lang tut dann nichts (siehe README, signierte Updates)"))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Tasten A–D des Inky Impression für InkyPi",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--druck", choices=["A", "B", "C", "D"], help="Aktion dieser Taste ausführen, ohne die Taste zu drücken")
    ap.add_argument("--lang", action="store_true", help="mit --druck: die Aktion des langen Drucks (D --lang fährt den Pi herunter!)")
    ap.add_argument("--probe", action="store_true", help="Installationsprüfung")
    ap.add_argument("--version", action="store_true")
    args = ap.parse_args(argv)
    if args.version:
        print(VERSION)
        return 0
    if args.probe:
        return probe()
    if args.druck:
        print(Dienst().press(args.druck, lang=args.lang))
        return 0
    return run()


if __name__ == "__main__":
    sys.exit(main())
