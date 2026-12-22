"""Transitous (MOTIS) für die Seite „Weiter“ und die Anfahrt simulieren – nie echtes Netz.

install(now, weiter_modul, anfahrt_modul): ersetzt anfahrt._get. Geocode liefert feste Orte in Bonn, plan liefert für
arriveBy=false drei Verbindungen ab `now` (jede 10 Minuten), für arriveBy=true eine Verbindung vor der Ankunft.
Alles erfunden: dev/render.py kennzeichnet es in der Fußzeile als Beispieldaten."""
from datetime import timedelta, timezone

PLACES = {"bonn hbf": (50.7323, 7.0970), "juridicum bonn": (50.7266, 7.0866), "poppelsdorfer platz": (50.7245, 7.0905),
          "poppelsdorfer allee 12": (50.7232, 7.0890), "stadthaus": (50.7352, 7.1000),
          "köln hbf": (50.9432, 6.9587), "düsseldorf hbf": (51.2200, 6.7943)}
LINES = {"bonn hbf": [("BUS", "62"), ("TRAM", "16"), ("BUS", "62")],
         "juridicum bonn": [("BUS", "603")] * 3,
         "poppelsdorfer platz": [("TRAM", "63"), ("BUS", "603"), ("TRAM", "63")]}


STOPS = {"bonn hbf": ["Bonn Hbf", "Bonn Hbf", "Bonn Hbf"], "juridicum bonn": ["Bonn, Rosental"] * 3,
         "poppelsdorfer platz": ["Bonn, Rosental", "Bonn, Rosental", "Bonn, Rosental"]}


STOP_POS = {"Bonn Hbf": (50.7328, 7.0955), "Bonn, Rosental": (50.7344, 7.1022)}   # Lage der Einstiegshaltestellen (erfunden)


import os  # noqa: E402

if os.environ.get("DEV_ABFAHRT_WECHSEL"):  # Szenario „Haltestellenwechsel“ (seit 1.75): in jeder Karte wechselt die Einstiegshaltestelle –
    # jede Karte bekommt eine zusätzliche Zeile (A/B/C/D mit Fußweg). Das war der Überschneidungsfehler der Seite „Abfahrt“.
    LINES = {"bonn hbf": [("BUS", "605"), ("TRAM", "61"), ("BUS", "605")],
             "juridicum bonn": [("TRAM", "16"), ("BUS", "605"), ("BUS", "605")],
             "poppelsdorfer platz": [("BUS", "605"), ("BUS", "605"), ("BUS", "605")]}
    STOPS = {"bonn hbf": ["Heerstr.", "Stadthaus", "Heerstr."], "juridicum bonn": ["West", "Heerstr.", "Heerstr."],
             "poppelsdorfer platz": ["Heerstr.", "Herwarthstr.", "Heerstr."]}
    STOP_POS.update({"Heerstr.": (50.7385, 7.0995), "Stadthaus": (50.7352, 7.1002), "West": (50.7370, 7.0925),
                     "Herwarthstr.": (50.7335, 7.1013)})


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _plan_dus(now, scenario):
    """Plan B (seit 1.83): Verbindungen von zu Hause nach Düsseldorf Hbf, Uhrzeiten fest für den Dienstagmorgen am
    Renderdatum. scenario: beide (ICE 9:07 und schnellere Umsteigeverbindung 9:03), ice (nur ICE), nichts (nur der RE 5
    selbst und eine gestrichene Fahrt), down wird in install() über `fail` abgebildet."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def t(h, m):
        return _iso(day.replace(hour=h, minute=m))

    def leg(mode, short, h, m, frm, sched=None, **extra):
        return dict({"mode": mode, "routeShortName": short, "startTime": t(h, m), "scheduledStartTime": t(*(sched or (h, m))),
                     "realTime": True, "from": {"name": frm}}, **extra)
    ice = {"startTime": t(7, 52), "endTime": t(9, 7), "transfers": 1, "legs": [
        {"mode": "WALK", "duration": 240},
        leg("TRAM", "66", 7, 56, "Bonn, Rosental"),
        leg("HIGHSPEED_RAIL", "ICE 521", 8, 21, "Siegburg/Bonn")]}
    umsteigen = {"startTime": t(7, 50), "endTime": t(9, 3), "transfers": 1, "legs": [
        {"mode": "WALK", "duration": 300},
        leg("BUS", "62", 7, 55, "Bonn, Rosental"),
        leg("REGIONAL_RAIL", "RB 48", 8, 9, "Bonn Hbf"), leg("REGIONAL_RAIL", "RE 1", 8, 33, "Köln Hbf")]}
    eigener = {"startTime": t(7, 50), "endTime": t(9, 6), "transfers": 0, "legs": [
        {"mode": "WALK", "duration": 300},
        leg("BUS", "62", 7, 55, "Bonn, Rosental"), leg("REGIONAL_RAIL", "RE5", 8, 11, "Bonn Hbf", sched=(8, 4))]}
    spaeter = {"startTime": t(8, 22), "endTime": t(9, 29), "transfers": 0, "legs": [
        {"mode": "WALK", "duration": 300},
        leg("TRAM", "16", 8, 28, "Bonn, Rosental"), leg("REGIONAL_RAIL", "RE 5", 8, 34, "Bonn Hbf")]}
    gestrichen = {"startTime": t(8, 0), "endTime": t(8, 50), "transfers": 0, "legs": [
        {"mode": "WALK", "duration": 240}, leg("HIGHSPEED_RAIL", "ICE 819", 8, 15, "Siegburg/Bonn", cancelled=True)]}
    if scenario == "ice":
        return {"itineraries": [ice, eigener, spaeter], "direct": []}
    if scenario == "nichts":
        return {"itineraries": [eigener, gestrichen], "direct": []}
    return {"itineraries": [ice, umsteigen, eigener, spaeter, gestrichen], "direct": []}


def _plan_sperrung(day, scenario):
    """Plan B bei gesperrtem Köln Hbf (seit 1.93): Verbindungen von zu Hause nach Düsseldorf Hbf am Morgen des Tages `day`
    (Berliner Ortszeit). Die Zwischenhalte (`intermediateStops`) sind erfunden, aber so, wie MOTIS sie liefert (Orte mit Namen).
    sperrung: ICE und RB 48 über Köln Hbf (müssen herausfallen), dazu S 13 + RE 1 über Köln Messe/Deutz (bleibt);
    ungeprueft: dieselben Verbindungen ohne Zwischenhalte (Transitous liefert sie nicht); vollsperr: alle über Köln Hbf."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Berlin")

    def t(h, m):
        return _iso(day.replace(hour=h, minute=m, second=0, microsecond=0, tzinfo=tz))

    def stops(*names):
        return [{"name": n} for n in names]

    def ride(mode, short, h, m, frm, to, via, sched=None, **extra):
        leg = {"mode": mode, "routeShortName": short, "startTime": t(h, m), "scheduledStartTime": t(*(sched or (h, m))),
               "realTime": True, "from": {"name": frm}, "to": {"name": to}}
        if scenario != "ungeprueft":
            leg["intermediateStops"] = stops(*via)
        leg.update(extra)
        return leg
    ice = {"startTime": t(7, 52), "endTime": t(9, 7), "transfers": 1, "legs": [
        {"mode": "WALK", "duration": 240},
        ride("TRAM", "66", 7, 56, "Bonn, Rosental", "Siegburg/Bonn", ["Bonn, Ramersdorf"]),
        ride("HIGHSPEED_RAIL", "ICE 521", 8, 21, "Siegburg/Bonn", "Düsseldorf Hbf", ["Köln Messe/Deutz", "Köln Hbf"])]}
    rb48 = {"startTime": t(7, 50), "endTime": t(9, 3), "transfers": 1, "legs": [
        {"mode": "WALK", "duration": 300},
        ride("BUS", "62", 7, 55, "Bonn, Rosental", "Bonn Hbf", []),
        ride("REGIONAL_RAIL", "RB 48", 8, 9, "Bonn Hbf", "Köln Hbf", ["Roisdorf", "Brühl"]),
        ride("REGIONAL_RAIL", "RE 1", 8, 33, "Köln Hbf", "Düsseldorf Hbf", ["Köln Messe/Deutz", "Leverkusen Mitte"])]}
    umweg = {"startTime": t(7, 41), "endTime": t(9, 21), "transfers": 2, "legs": [
        {"mode": "WALK", "duration": 240},
        ride("TRAM", "66", 7, 45, "Bonn, Rosental", "Siegburg/Bonn", ["Bonn, Ramersdorf"]),
        ride("SUBURBAN", "S 13", 8, 15, "Siegburg/Bonn", "Köln Messe/Deutz", ["Troisdorf", "Köln/Bonn Flughafen", "Köln Frankfurter Str."]),
        ride("REGIONAL_RAIL", "RE 1", 8, 36, "Köln Messe/Deutz", "Düsseldorf Hbf", ["Köln-Mülheim", "Leverkusen Mitte"])]}
    eigener = {"startTime": t(7, 50), "endTime": t(9, 6), "transfers": 0, "legs": [
        {"mode": "WALK", "duration": 300},
        ride("BUS", "62", 7, 55, "Bonn, Rosental", "Bonn Hbf", []),
        ride("REGIONAL_RAIL", "RE5", 8, 11, "Bonn Hbf", "Düsseldorf Hbf", ["Köln Hbf", "Köln Messe/Deutz"], sched=(8, 4))]}
    if scenario == "vollsperr":
        return {"itineraries": [ice, rb48, eigener], "direct": []}
    return {"itineraries": [ice, rb48, umweg, eigener], "direct": []}


def _plan_koeln(now, scenario):
    """Plan B für die RB 48 (seit 1.85): Verbindungen von zu Hause nach Köln Hbf, Uhrzeiten fest für den Morgen am
    Renderdatum. beide: ICE ab Siegburg/Bonn (an 9:20) und RE 5 (an 9:31); ice: nur der ICE; nichts: nur die RB 48
    selbst und eine gestrichene Fahrt."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def t(h, m):
        return _iso(day.replace(hour=h, minute=m))

    def leg(mode, short, h, m, frm, sched=None, **extra):
        return dict({"mode": mode, "routeShortName": short, "startTime": t(h, m), "scheduledStartTime": t(*(sched or (h, m))),
                     "realTime": True, "from": {"name": frm}}, **extra)
    ice = {"startTime": t(8, 42), "endTime": t(9, 20), "transfers": 1, "legs": [
        {"mode": "WALK", "duration": 240},
        leg("TRAM", "66", 8, 46, "Bonn, Rosental"),
        leg("HIGHSPEED_RAIL", "ICE 523", 9, 1, "Siegburg/Bonn")]}
    re5 = {"startTime": t(8, 44), "endTime": t(9, 31), "transfers": 0, "legs": [
        {"mode": "WALK", "duration": 300},
        leg("BUS", "62", 8, 49, "Bonn, Rosental"), leg("REGIONAL_RAIL", "RE 5", 8, 57, "Bonn Hbf")]}
    eigener = {"startTime": t(8, 44), "endTime": t(9, 47), "transfers": 0, "legs": [
        {"mode": "WALK", "duration": 300},
        leg("BUS", "62", 8, 49, "Bonn, Rosental"), leg("REGIONAL_RAIL", "RB48", 9, 19, "Bonn Hbf", sched=(8, 54))]}
    gestrichen = {"startTime": t(8, 40), "endTime": t(9, 15), "transfers": 0, "legs": [
        {"mode": "WALK", "duration": 240}, leg("HIGHSPEED_RAIL", "ICE 819", 8, 55, "Siegburg/Bonn", cancelled=True)]}
    if scenario == "ice":
        return {"itineraries": [ice, eigener], "direct": []}
    if scenario == "nichts":
        return {"itineraries": [eigener, gestrichen], "direct": []}
    return {"itineraries": [ice, re5, eigener, gestrichen], "direct": []}


def install(now, anfahrt, fail=None):
    def fake_get(session, path, params):
        if fail:
            import requests
            raise requests.ConnectionError("simuliert")
        if path.endswith("/geocode"):
            key = params["text"].strip().lower()
            pos = PLACES.get(key)
            return [{"lat": pos[0], "lon": pos[1], "name": params["text"]}] if pos else []
        to = tuple(float(x) for x in params["toPlace"].split(","))
        if abs(to[0] - 51.22) < 1e-3 and params.get("arriveBy") != "true" \
                and os.environ.get("DEV_PLANB") in ("sperrung", "ungeprueft", "vollsperr"):
            from datetime import datetime as _dt
            from zoneinfo import ZoneInfo
            when = _dt.fromisoformat(params["time"].replace("Z", "+00:00")).astimezone(ZoneInfo("Europe/Berlin"))
            return _plan_sperrung(when, os.environ["DEV_PLANB"])
        if abs(to[0] - 51.22) < 1e-3 and params.get("arriveBy") != "true":
            return _plan_dus(now, os.environ.get("DEV_PLANB", "beide"))
        if abs(to[0] - 50.9432) < 1e-3 and params.get("arriveBy") != "true" and os.environ.get("DEV_PLANB"):
            return _plan_koeln(now, os.environ.get("DEV_PLANB", "beide"))
        name = next((k for k, v in PLACES.items() if abs(v[0] - to[0]) < 1e-4 and abs(v[1] - to[1]) < 1e-4), "bonn hbf")
        lines = LINES.get(name, [("BUS", "603")] * 3)
        base = now.astimezone(timezone.utc)
        if params.get("arriveBy") == "true":
            arrive = base.fromisoformat(params["time"].replace("Z", "+00:00"))
            start = arrive - timedelta(minutes=45 if name == "köln hbf" else 30)  # Köln: 45 min ab Bonn (seit 1.79)
            if os.environ.get("DEV_TROCKEN"):  # seit 1.112: auch frühere Verbindungen (je 10 min), mit Fußwegen
                def itin(k):
                    st = start - timedelta(minutes=10 * k)
                    return {"startTime": _iso(st), "endTime": _iso(arrive - timedelta(minutes=5 + 10 * k)), "transfers": 0,
                            "legs": [{"mode": "WALK", "duration": 360},
                                     {"mode": "BUS", "routeShortName": "603" if k != 1 else "605", "startTime": _iso(st + timedelta(minutes=8)),
                                      "from": {"name": "Bonn, Rosental"}},
                                     {"mode": "WALK", "duration": 180}]}
                return {"itineraries": [itin(0), itin(1), itin(2)], "direct": []}
            return {"itineraries": [{"startTime": _iso(start), "endTime": _iso(arrive - timedelta(minutes=5)), "transfers": 0,
                                     "legs": [{"mode": "BUS", "routeShortName": "603", "startTime": _iso(start + timedelta(minutes=4)),
                                               "from": {"name": "Bonn Hbf"}}]}], "direct": []}
        its = []
        for i, (mode, short) in enumerate(lines):
            go = base + timedelta(minutes=4 + 10 * i + (3 if i == 1 else 0))
            ride = go + timedelta(minutes=5)
            its.append({"startTime": _iso(go), "endTime": _iso(ride + timedelta(minutes=14 + (4 if i == 1 and name == "poppelsdorfer platz" else 0))),
                        "transfers": 1 if (i == 1 and name == "poppelsdorfer platz") else 0,
                        "legs": [{"mode": "WALK", "duration": 300},
                                 {"mode": mode, "routeShortName": short, "startTime": _iso(ride + timedelta(minutes=3 if i == 1 and name == "bonn hbf" else 0)),
                                  "scheduledStartTime": _iso(ride), "realTime": True,
                                  "from": {"name": STOPS.get(name, "Bonn Hbf")[i], **dict(zip(("lat", "lon"), STOP_POS.get(STOPS.get(name, ["Bonn Hbf"] * 3)[i], (50.73, 7.1))))}}]})
        return {"itineraries": its, "direct": []}
    anfahrt._get = fake_get
