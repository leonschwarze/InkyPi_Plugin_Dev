"""Simulierter Pi für die Wartung (dev/render.py --hilfe und --protokoll, seit 1.119).

Ersetzt hilfsdaten._run/_read, die Adresse, die Speicherkarte und den Stand der signierten Updates – sonst stünden Last,
Kernel und Dienste des Entwicklungsrechners im Bild. Das Journal ist erfunden, aber im echten Format: eine
JSON-Zeile je Eintrag, darin InkyPis Protokollformat (src/config/logging.conf), Tracebacks Zeile für Zeile.

Szenarien (--diagnose):
  problem  Kalender seit 16:58 weg, CPU heiß (mit --pi warn), WLAN gut, letzter Fehler, 3 Sicherheitsupdates (mit --apt sicher)
  gut      alles in Ordnung, kein Fehler
  krank    Dienst ausgefallen, kein Netz, Uhr falsch, fünf Quellen weg, Journal nicht lesbar
"""
import json
from collections import namedtuple
from datetime import timedelta

Platte = namedtuple("Platte", "total used free")
DASH = "plugins.tagesdashboard.tagesdashboard"
RUNDE = [  # (Sekunden nach Beginn, Pegel, Logger, Text)
    (0, "INFO", "refresh_task", "Running interval refresh check. | current_time: {zeit}"),
    (1, "INFO", "plugins.tagesdashboard.bahn", "Bahn: RE 1 um 7:34 pünktlich, Gleis 1, Ausstieg 8:32"),
    (2, "INFO", "plugins.tagesdashboard.radar", "Radar: trocken bis 20:20"),
    (4, "INFO", DASH, "Dashboard: Zeiten – Wetter 2,1 s, Kalender 1,9 s, Radar 0,8 s, Nachrichten 1,2 s, gesamt 4,3 s"),
    (17, "INFO", DASH, "Bild: normal, Fokus heute, 7 Termine, Zug aus, Regenradar trocken, Katze spaziert"),
    (18, "INFO", "refresh_task", "Updating display. | refresh_info: {{'refresh_type': 'Playlist', 'playlist': 'Tag', 'plugin_id': 'tagesdashboard'}}"),
    (43, "INFO", "display.inky_display", "Displaying image to Inky display."),
]


def journal(now, kind):
    """[(Zeit, Einheit, Text)], älteste zuerst."""
    out = []
    start = (now - timedelta(hours=9)).replace(second=9)
    while start < now - timedelta(minutes=2):
        for s, lvl, name, text in RUNDE:
            t = start + timedelta(seconds=s)
            out.append((t, "python", f"{t:%H:%M:%S} - {lvl} - {name} - {text.format(zeit=t.strftime('%Y-%m-%d %H:%M:%S'))}"))
        start += timedelta(minutes=30)
    if kind == "problem":
        def z(minuten, lvl, name, text):
            t = now - timedelta(minutes=minuten)
            out.append((t, "python", f"{t:%H:%M:%S} - {lvl} - {name} - {text}"))
        z(260, "WARNING", "plugins.tagesdashboard.lib.dwd_wetter", "Wetterdienst antwortet mit Fehler 502 – neuer Versuch in 1,5 s (1/3)")
        z(132, "WARNING", "plugins.tagesdashboard.status", "Status: Kalender nicht erreichbar (Nextcloud nicht erreichbar)")
        z(71, "WARNING", "plugins.tagesdashboard.lib.dwd_wetter", "Wetterdienst antwortet mit Fehler 502 – neuer Versuch in 1,5 s (1/3)")
        z(42, "ERROR", "plugins.tagesdashboard.zielort", "Zielort: Zeitüberschreitung bei geocoding-api.open-meteo.com")
        t = now - timedelta(minutes=42)
        for k, text in enumerate(("Traceback (most recent call last):",
                                  '  File "/usr/local/inkypi/src/plugins/tagesdashboard/zielort.py", line 212, in geocode',
                                  "    r = session.get(URL, params=params, timeout=10)",
                                  "requests.exceptions.ReadTimeout: HTTPSConnectionPool(host='geocoding-api.open-meteo.com', port=443): Read timed out. (read timeout=10)")):
            out.append((t + timedelta(milliseconds=k + 1), "python", text))
    out.append((now - timedelta(seconds=8), "python", "Taste D: gedrückt"))
    out.append((now - timedelta(seconds=7), "python", "Wartung für 180 s"))
    return sorted(out, key=lambda e: e[0])


def install(now, kind, module):
    """`module(name)` liefert ein Modul des Plugins."""
    hd, dg, fg, st = module("hilfsdaten"), module("diagnose"), module("freigabe"), module("status")
    krank = kind == "krank"
    zeilen = journal(now, kind)

    def run(cmd, timeout=3):
        text = " ".join(cmd)
        if cmd[0] == "systemctl":
            return "\n\n".join(
                f"Id={u}\nLoadState=loaded\nActiveState={'failed' if krank and 'tasten' in u else 'active'}\nSubState=running"
                for u, _, _ in dg.DIENSTE)
        if cmd[0] == "timedatectl":
            return "no\n" if krank else "yes\n"
        if cmd[0] == "uname":
            return "6.12.47+rpt-rpi-v8\n"
        if cmd[0] != "journalctl" or krank:
            return None
        if "json" in cmd:
            ab = next((int(c[1:]) for c in cmd if c.startswith("@")), None)
            return "\n".join(json.dumps({"__REALTIME_TIMESTAMP": str(int(t.timestamp() * 1e6)), "SYSLOG_IDENTIFIER": u, "MESSAGE": m})
                             for t, u, m in zeilen if ab is None or t.timestamp() <= ab + 1)
        if "-g" in text:
            fehler = [(t, m) for t, _, m in zeilen if " - ERROR - " in m]
            return f"{fehler[-1][0]:%Y-%m-%dT%H:%M:%S%z} raspi python[812]: {fehler[-1][1]}\n" if fehler else None
        return "x\n"

    def read(path):
        return {"/proc/loadavg": "0.84 0.70 0.61 1/190 4711\n",
                "/proc/meminfo": "MemTotal:         438272 kB\nMemFree:           40000 kB\nMemAvailable:     118784 kB\n",
                "/proc/net/wireless": "Inter-| sta-|\n face | tus |\n wlan0: 0000   52.  -58.  -256        0      0\n"}.get(path)

    hd._run, hd._read = run, read
    hd.lokale_ip = lambda: None if krank else "192.0.2.17"   # Dokumentationsbereich (RFC 5737)
    orig = hd.zugang
    hd.zugang = lambda: orig(host="inkypi", ip=hd.lokale_ip())
    dg._platte = lambda: Platte(15.6e9, 14.4e9, 1.2e9) if kind != "gut" else Platte(31e9, 12e9, 19e9)
    fg.status = lambda version: {"eingerichtet": True, "plugin": version, "installiert": {"version": version, "von": "x", "wann": "Mi 3:40"},
                                 "lauf": {"wann": "heute 3:41", "art": "nachts", "ok": True, "text": ""}, "bereit": None, "fremd": False}
    namen = ["Wetter", "UV-Index", "Kalender", "Radar", "Pollen", "Nachrichten", "Luftsensoren"]
    weg = {"Kalender": 132} if kind == "problem" else dict(zip(namen, (300, 200, 132, 60, 20))) if krank else {}
    st.uebersicht = lambda: [(n, now - timedelta(minutes=weg[n]) if n in weg else None) for n in namen]
