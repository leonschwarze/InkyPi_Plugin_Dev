#!/usr/bin/env python3
"""
Quellen-Check: Erreicht das Dashboard Transitous (Anfahrt) und die Bahn (Zug)?

Das Skript ruft dieselben Funktionen auf wie das Dashboard (anfahrt._get, anfahrt.transit,
bahn.fetch, bahn.load), nicht nur "curl". Es zeigt also, was das Dashboard wirklich sieht.
Es schreibt nichts, ändert keine Einstellungen und gibt die API-Schlüssel nie aus.

Aufruf auf dem Pi (mit InkyPis Python, sudo nur nötig, damit die .env lesbar ist):

    sudo /usr/local/inkypi/venv_inkypi/bin/python quellen_pruefen.py

Optionen:
    --plugin ORDNER      Ordner tagesdashboard (Standard: neben diesem Skript, sonst auf dem Pi)
    --env DATEI          .env mit DB_CLIENT_ID und DB_API_KEY (Standard: wird gesucht)
    --zug "RE 5"         welche Linie für den Test des Dashboard-Wegs gesucht wird
    --bahnhof "Bonn Hbf" Einstiegsbahnhof
    --ausstieg "Düsseldorf Hbf"

Prüft nacheinander:
    1. Kontrolle (Bright Sky)       -> hat der Pi überhaupt Netz?
    2. Transitous                   -> Ortssuche, Plan-Version (v6/v5), Rad, ÖPNV
    3. Bahn (IRIS)                  -> offizielle Adresse (nur mit Schlüsseln) und öffentliche Adresse
    4. Dashboard-Weg der Bahn       -> bahn.load() für einen echten Zug der nächsten Stunden
    5. VRR-Streckenmeldungen        -> nur Erreichbarkeit (die Antwort ist ~4 MB, wird nicht geladen)

Rückgabewert: 0 = kein Fehler, 1 = mindestens ein Fehler.
"""

import argparse
import logging
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
PLUGIN_CANDIDATES = [HERE.parent / "tagesdashboard", Path("/usr/local/inkypi/src/plugins/tagesdashboard")]
ENV_CANDIDATES = [Path("/usr/local/inkypi/.env"), Path("/usr/local/inkypi/src/.env"),
                  Path.home() / ".env", Path(".env")]
HOME = (50.7374, 7.0982)  # Wetter-Ort Bonn (nur als Startort für die Ortssuche)

RESULTS = []      # (Stufe, Name, Text)
SECRETS = []      # Werte, die nie in der Ausgabe auftauchen dürfen
LOGLINES = []     # Meldungen, die das Dashboard-Modul beim Lauf ins Log geschrieben hat


# ----------------------------------------------------------------------
# Ausgabe
# ----------------------------------------------------------------------
def scrub(text):
    text = str(text)
    for secret in SECRETS:
        if secret:
            text = text.replace(secret, "***")
    return text


def report(level, name, text=""):
    """level: OK, WARN, FEHLER, INFO"""
    text = " ".join(scrub(text).split())
    RESULTS.append((level, name, text))
    print(f"[{level:<6}] {name}" + (f" – {text}" if text else ""), flush=True)


class _Collect(logging.Handler):
    def emit(self, record):
        LOGLINES.append(scrub(f"{record.levelname} {record.name}: {record.getMessage()}"))


def drain_log(title):
    """Zeigt, was das Dashboard-Modul seit dem letzten Aufruf ins Log geschrieben hätte."""
    if LOGLINES:
        print(f"         Log des Dashboards ({title}):")
        for line in LOGLINES:
            print(f"           {line}")
        LOGLINES.clear()


# ----------------------------------------------------------------------
# Einstellungen
# ----------------------------------------------------------------------
def find_plugin_dir(arg):
    for cand in ([Path(arg)] if arg else PLUGIN_CANDIDATES):
        if (cand / "bahn.py").exists() and (cand / "anfahrt.py").exists():
            return cand
    return None


def read_env_file(path):
    values = {}
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        values[key] = value.strip().strip("\"'")
    return values


def load_keys(env_arg):
    """(Client-ID, API-Key, Herkunft). Umgebungsvariablen gehen vor, dann die .env."""
    cid, key = os.environ.get("DB_CLIENT_ID", ""), os.environ.get("DB_API_KEY", "")
    if cid and key:
        return cid, key, "Umgebungsvariablen"
    for path in ([Path(env_arg)] if env_arg else ENV_CANDIDATES):
        try:
            if not path.is_file():
                continue
            values = read_env_file(path)
        except PermissionError:
            report("INFO", "Schlüssel", f"{path} ist nicht lesbar – mit sudo starten")
            continue
        if values.get("DB_CLIENT_ID") or values.get("DB_API_KEY"):
            return values.get("DB_CLIENT_ID", ""), values.get("DB_API_KEY", ""), str(path)
    return "", "", ""


# ----------------------------------------------------------------------
# Prüfungen
# ----------------------------------------------------------------------
def timed(fn):
    start = time.time()
    try:
        return fn(), time.time() - start, None
    except Exception as exc:  # noqa: BLE001 – hier soll jeder Fehler gemeldet werden
        return None, time.time() - start, exc


def why(exc):
    """Kurze, lesbare Fehlerursache."""
    name = type(exc).__name__
    text = str(exc)
    if "Name or service not known" in text or "Temporary failure in name resolution" in text \
            or "NameResolutionError" in text:
        return f"{name}: DNS – Name lässt sich nicht auflösen (Netz/WLAN am Pi?)"
    if "timed out" in text.lower() or "Timeout" in name:
        return f"{name}: Zeitüberschreitung (Netz, Firewall oder IPv6 hängt?)"
    return f"{name}: {text[:160]}"


def check_control(session):
    r, sec, exc = timed(lambda: session.get(
        "https://api.brightsky.dev/current_weather", params={"lat": HOME[0], "lon": HOME[1]}, timeout=15))
    if exc:
        report("FEHLER", "Kontrolle Bright Sky", why(exc) + " – der Pi hat offenbar kein Internet; alles Weitere ist dann folgenlos")
        return False
    if r.status_code != 200:
        report("WARN", "Kontrolle Bright Sky", f"HTTP {r.status_code} ({sec:.1f}s)")
        return True
    report("OK", "Kontrolle Bright Sky", f"HTTP 200 in {sec:.1f}s – Internet ist da")
    return True


def check_transitous(anfahrt, session, tz, now):
    print("\n--- Transitous (Anfahrt) ---")
    # 0) Ursachen-Test für HTTP 403: gleiche Ortssuche in vier Schreibweisen.
    #    Termine liefern Orte oft mehrzeilig ("Juridicum\nBonn, …"); das Dashboard schickt sie bisher unverändert.
    import requests as _rq
    variants = [
        ("einzeilig, Dashboard-User-Agent", "Juridicum, Bonn", None),
        ("MEHRZEILIG, Dashboard-User-Agent", "Juridicum\nBonn, Nordrhein-Westfalen, Deutschland", None),
        ("mehrzeilig, ohne Zeilenumbruch (Umbruch -> Komma)", "Juridicum, Bonn, Nordrhein-Westfalen, Deutschland", None),
        ("einzeilig, Standard-requests-User-Agent", "Juridicum, Bonn", "python-requests"),
    ]
    codes = {}
    for label, text, ua in variants:
        s = _rq.Session() if ua else session
        if ua:
            s.headers["User-Agent"] = f"python-requests/{_rq.__version__}"
        r, sec, exc = timed(lambda: s.get(anfahrt.API + "/api/v1/geocode",
                                          params={"text": text, "language": "de", "numResults": 1}, timeout=anfahrt.TIMEOUT))
        codes[label] = "Fehler" if exc else r.status_code
        report("OK" if not exc and r.status_code == 200 else "INFO", f"Ursachen-Test 403: {label}",
               why(exc) if exc else f"HTTP {r.status_code} in {sec:.1f}s"
               + ("" if r.status_code == 200 else f" · Antwort: {snippet(r)} · Server: {r.headers.get('server', '?')}"))
    dash, multi, plain_ua = codes[variants[0][0]], codes[variants[1][0]], codes[variants[3][0]]
    if dash == 200 and plain_ua == 403:
        report("OK", "Kennung", "Transitous lehnt allgemeine Kennungen (python-requests) ab, die Kennung des Dashboards kommt durch – so ist es richtig")
    elif dash == 403 and plain_ua == 403:
        report("FEHLER", "Kennung", "das Dashboard sendet noch die allgemeine Kennung python-requests (Fehler bis 1.59 in anfahrt._session) "
                                    "oder Transitous sperrt auch die eigene – Antworttext oben lesen")
    elif dash == 200 and multi == 403:
        report("FEHLER", "Ortstext", "Zeilenumbrüche im Ortstext lösen HTTP 403 aus – Text vor der Suche glätten")
    elif dash == 403:
        report("FEHLER", "Ursache offen", "auch die einfache Suche liefert 403 – Sperre der IP/des Netzes oder Transitous-Störung")
    # 1) Ortssuche, genau wie anfahrt.resolve (aber mit sichtbarem Fehler)
    positions = {}
    for name in ("Bonn Hbf", "Düsseldorf Hbf"):
        params = {"text": name, "language": "de", "numResults": 1, "place": f"{HOME[0]},{HOME[1]}"}
        found, sec, exc = timed(lambda: anfahrt._get(session, "/api/v1/geocode", params))
        if exc:
            report("FEHLER", f"Ortssuche „{name}“", why(exc))
        elif not found:
            report("WARN", f"Ortssuche „{name}“", f"Transitous antwortet ({sec:.1f}s), kennt den Ort aber nicht")
        else:
            positions[name] = (float(found[0]["lat"]), float(found[0]["lon"]))
            report("OK", f"Ortssuche „{name}“", f"{positions[name][0]:.4f}, {positions[name][1]:.4f} in {sec:.1f}s")
    if len(positions) < 2:
        report("INFO", "Plan/Rad/ÖPNV", "übersprungen, weil die Ortssuche scheiterte")
        drain_log("Transitous")
        return
    hbf, dus = positions["Bonn Hbf"], positions["Düsseldorf Hbf"]
    arrive = (now + timedelta(hours=2)).replace(second=0, microsecond=0)

    # 2) Welche Plan-Version antwortet? (Dashboard probiert v6, bei 404 v5)
    params = {"fromPlace": anfahrt._key(hbf), "toPlace": anfahrt._key(dus), "time": anfahrt._utc(arrive),
              "arriveBy": "true", "directModes": "WALK", "maxDirectTime": 1800, "searchWindow": 3600,
              "detailedLegs": "false"}
    working = []
    for path in anfahrt.PLAN_PATHS:
        data, sec, exc = timed(lambda: anfahrt._get(session, path, params))
        if exc:
            report("FEHLER" if path == anfahrt.PLAN_PATHS[0] else "INFO", f"Plan {path}", why(exc) + ("" if path == anfahrt.PLAN_PATHS[0] else " (unkritisch, solange v6 läuft)"))
        else:
            working.append(path)
            report("OK", f"Plan {path}", f"{len(data.get('itineraries') or [])} Verbindungen in {sec:.1f}s")
    if not working:
        report("FEHLER", "Plan", "keine Plan-Version antwortet – die Anfahrt fällt auf Schätzungen zurück")
    elif working[0] != anfahrt.PLAN_PATHS[0]:
        report("WARN", "Plan", f"nur {working[0]} funktioniert – das Dashboard weicht dorthin aus, v6 ist offenbar weg")

    # 3) Radroute und ÖPNV über die echten Funktionen des Dashboards
    (minutes_est), sec, exc = timed(lambda: anfahrt.bike_minutes(session, hbf, HOME, arrive, tz))
    if exc:
        report("FEHLER", "Radroute", why(exc))
    else:
        minutes, estimated = minutes_est
        if estimated:
            report("FEHLER", "Radroute", "Transitous lieferte nichts – das Dashboard würde nur schätzen (Grund im Log unten)")
        else:
            report("OK", "Radroute", f"Bonn Hbf → Wetter-Ort: {minutes} min in {sec:.1f}s")
    best, sec, exc = timed(lambda: anfahrt.transit(session, hbf, dus, arrive, tz, now))
    if exc:
        report("FEHLER", "ÖPNV-Verbindung", why(exc))
    elif not best:
        report("WARN", "ÖPNV-Verbindung", f"Transitous antwortet ({sec:.1f}s), fand aber keine rechtzeitige Verbindung")
    elif best.get("walk"):
        report("WARN", "ÖPNV-Verbindung", f"nur Fußweg ({best['minutes']:.0f} min) – keine Bahn/Bus gefunden")
    else:
        rt = "mit Echtzeit" if best.get("realtime") else "ohne Echtzeit"
        report("OK", "ÖPNV-Verbindung",
               f"Bonn Hbf → Düsseldorf Hbf: ab {best['depart']:%H:%M} mit {best['line']} ({rt}) in {sec:.1f}s")
    drain_log("Transitous")


def snippet(response):
    try:
        return " ".join(response.text.split())[:140]
    except Exception:  # noqa: BLE001
        return ""


def count_stops(xml_bytes, with_dp=False):
    root = ET.fromstring(xml_bytes)
    return sum(1 for s in root.iter("s") if not with_dp or s.find("dp") is not None)


def check_db_sources(bahn, session, cid, key, now):
    print("\n--- Bahn (Timetables / IRIS) ---")
    srcs = bahn.sources(cid, key)
    if not (cid and key):
        report("INFO", "Schlüssel", "keine DB-Schlüssel gefunden – die offizielle Adresse wird (wie im Dashboard) nicht abgefragt")
    eva = bahn.KNOWN_STATIONS["bonn hbf"]
    slot = now.strftime("%y%m%d"), now.strftime("%H")
    usable = []
    for base, headers in srcs:
        label = "offiziell" if base == bahn.OFFICIAL else "öffentlich"
        url = f"{base}/station/{quote('Bonn Hbf')}"
        r, sec, exc = timed(lambda: session.get(url, headers=headers, timeout=bahn.TIMEOUT))
        if exc:
            report("FEHLER" if label == "öffentlich" else "WARN", f"DB {label}: Bahnhofssuche", why(exc))
            continue
        if r.status_code != 200 or not r.content.strip():
            body = snippet(r)
            hint = ""
            if r.status_code in (401, 403) and label == "offiziell":
                hint = " – Schlüssel abgelehnt oder Timetables-API nicht abonniert (im DB-Portal prüfen)"
            elif r.status_code == 404 and label == "offiziell":
                hint = " – Adresse im Code vermutlich veraltet"
            elif r.status_code == 429:
                hint = " – Anfrage-Limit erreicht"
            report("WARN" if label == "offiziell" else "FEHLER", f"DB {label}: Bahnhofssuche",
                   f"HTTP {r.status_code} in {sec:.1f}s{hint}" + (f" · Antwort: {body}" if body else ""))
            continue
        report("OK", f"DB {label}: Bahnhofssuche", f"HTTP 200 in {sec:.1f}s")
        usable.append(((base, headers), label))
    if not usable:
        report("FEHLER", "Bahn", "keine Adresse liefert Daten – das Dashboard zeigt dann „Bahn nicht erreichbar“")
        return
    if usable[0][1] != "offiziell" and cid and key:
        report("WARN", "Bahn", "das Dashboard nutzt wegen des Fehlers oben die öffentliche Adresse (läuft, ist aber inoffiziell)")
    for src, label in usable:
        for what, path in (("Sollfahrplan", f"plan/{eva}/{slot[0]}/{slot[1]}"), ("Änderungen", f"fchg/{eva}")):
            data, sec, exc = timed(lambda: bahn.fetch(session, [src], path))
            if exc:
                report("FEHLER", f"DB {label}: {what}", why(exc))
                continue
            try:
                n = count_stops(data, with_dp=(what == "Sollfahrplan"))
            except ET.ParseError as err:
                report("FEHLER", f"DB {label}: {what}", f"Antwort ist kein gültiges XML ({err})")
                continue
            level = "OK" if n else "WARN"
            report(level, f"DB {label}: {what}", f"{n} Halte in {sec:.1f}s" + ("" if n else " – leer"))
    drain_log("Bahn")


def pick_train(bahn, session, srcs, station, wanted, now, tz):
    """Sucht einen echten Zug der nächsten drei Stunden ab `station` (Linie `wanted`, sonst irgendeinen RE)."""
    eva, _ = bahn.station(session, srcs, station)
    cat_num = bahn.split_line(wanted)
    fallback = None
    pick_train.seen = set()
    for h in range(4):
        t = now + timedelta(hours=h)
        data = bahn.fetch(session, srcs, f"plan/{eva}/{t:%y%m%d}/{t:%H}")
        for s in ET.fromstring(data).iter("s"):
            dp, tl = s.find("dp"), s.find("tl")
            if dp is None or tl is None or not dp.get("pt"):
                continue
            dep = bahn.iris_time(dp.get("pt"), tz)
            if dep < now:
                continue
            cat, num = (tl.get("c") or "").upper(), dp.get("l") or tl.get("n") or ""
            pick_train.seen.add(f"{cat} {num}".strip())
            hit = (dep, cat, num)
            if cat_num and (cat, num) == cat_num:
                return hit
            if fallback is None and cat == "RE":
                fallback = hit
    return fallback


def check_dashboard_train(bahn, session, cid, key, args, tz, now):
    print("\n--- Dashboard-Weg der Bahn (bahn.load) ---")
    srcs = bahn.sources(cid, key)
    hit, sec, exc = timed(lambda: pick_train(bahn, session, srcs, args.bahnhof, args.zug, now, tz))
    if exc:
        report("FEHLER", "Zug suchen", why(exc))
        drain_log("Bahn")
        return
    if not hit:
        seen = ", ".join(sorted(pick_train.seen)[:12]) or "keine Abfahrten"
        report("WARN", "Zug suchen", f"in den nächsten 3 Stunden kein RE ab {args.bahnhof}; gesehen: {seen}")
        return
    dep, cat, num = hit
    if args.zug and bahn.split_line(args.zug) != (cat, num):
        report("INFO", "Zug suchen", f"{args.zug} fährt in den nächsten 3 Stunden nicht – stattdessen {cat} {num} um {dep:%H:%M}")
    cfg = {"station": args.bahnhof, "cat": cat, "num": num, "label": f"{cat} {num}", "dep": dep.time(),
           "target": args.ausstieg, "alerts": True, "route": False}
    out, sec, exc = timed(lambda: bahn.load(cfg, now, tz, cid or None, key or None, session))
    if exc:
        report("FEHLER", "bahn.load", why(exc))
    elif out.get("badge") in ("keine Daten", "ohne Live-Daten"):
        report("FEHLER", f"{cat} {num} ab {dep:%H:%M}", f"Dashboard zeigt „{out['badge']}“ – {out.get('note') or 'siehe Log'}")
    else:
        arr = out.get("arrival") or {}
        extra = f", Ankunft {args.ausstieg} {arr.get('actual') or arr.get('planned')}" if arr else ""
        report("OK", f"{cat} {num} ab {dep:%H:%M}",
               f"Zustand {out.get('state')} (+{out.get('delay', 0)} min), Gleis {out.get('platform') or '?'}, "
               f"Richtung {out.get('dest') or '?'}{extra}, {len(out.get('alerts') or [])} Meldungen, {sec:.1f}s")
    drain_log("Bahn")


def check_vrr(strecke, session):
    print("\n--- VRR-Streckenmeldungen (Zug-Vorwarnung) ---")

    def head():
        r = session.get(strecke.URL, params=strecke.PARAMS, headers=strecke.HEADERS,
                        timeout=strecke.TIMEOUT, stream=True)
        try:
            return r.status_code, r.headers.get("Content-Length") or r.headers.get("content-length")
        finally:
            r.close()

    res, sec, exc = timed(head)
    if exc:
        report("WARN", "VRR Open Service", why(exc) + " – nur die Vorwarnung vor Streckenstörungen fehlt dann")
    elif res[0] != 200:
        report("WARN", "VRR Open Service", f"HTTP {res[0]} in {sec:.1f}s")
    else:
        size = f", {int(res[1]) // 1024} kB" if res[1] and str(res[1]).isdigit() else ""
        report("OK", "VRR Open Service", f"HTTP 200 in {sec:.1f}s{size}")


# ----------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="Prüft Transitous und die Bahn-Schnittstellen so, wie das Dashboard sie nutzt.")
    ap.add_argument("--plugin")
    ap.add_argument("--env")
    ap.add_argument("--zug", default="RE 5")
    ap.add_argument("--bahnhof", default="Bonn Hbf")
    ap.add_argument("--ausstieg", default="Düsseldorf Hbf")
    args = ap.parse_args(argv)

    plugin = find_plugin_dir(args.plugin)
    if not plugin:
        print("Ordner tagesdashboard nicht gefunden – mit --plugin ORDNER angeben "
              "(auf dem Pi: /usr/local/inkypi/src/plugins/tagesdashboard).")
        return 2
    sys.path.insert(0, str(plugin))
    import requests  # noqa: E402
    import anfahrt, bahn, strecke  # noqa: E402,E401

    handler = _Collect()
    handler.setLevel(logging.INFO)
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    tz = ZoneInfo("Europe/Berlin")
    now = datetime.now(tz)
    print(f"Quellen-Check {now:%d.%m.%Y %H:%M} · Dashboard-Code aus {plugin}\n")

    cid, key, origin = load_keys(args.env)
    SECRETS.extend([cid, key])
    if cid or key:
        report("INFO", "Schlüssel", f"aus {origin}: DB_CLIENT_ID {'vorhanden' if cid else 'FEHLT'} ({len(cid)} Zeichen), "
                                  f"DB_API_KEY {'vorhanden' if key else 'FEHLT'} ({len(key)} Zeichen)")
    session = requests.Session()
    session.headers["User-Agent"] = anfahrt.USER_AGENT

    if check_control(session):
        check_transitous(anfahrt, anfahrt._session(None), tz, now)
        check_db_sources(bahn, session, cid, key, now)
        check_dashboard_train(bahn, session, cid, key, args, tz, now)
        check_vrr(strecke, session)

    bad = [r for r in RESULTS if r[0] == "FEHLER"]
    warn = [r for r in RESULTS if r[0] == "WARN"]
    print("\n=== Ergebnis ===")
    print(f"{sum(1 for r in RESULTS if r[0] == 'OK')} in Ordnung, {len(warn)} Hinweise, {len(bad)} Fehler")
    for level, name, text in bad + warn:
        print(f"  {level}: {name}" + (f" – {text}" if text else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
