"""Transitous (MOTIS) für die Seite „Weiter“ und die Anfahrt simulieren – nie echtes Netz.

install(now, weiter_modul, anfahrt_modul): ersetzt anfahrt._get. Geocode liefert feste Orte in Bonn, plan liefert für
arriveBy=false drei Verbindungen ab `now` (jede 10 Minuten), für arriveBy=true eine Verbindung vor der Ankunft.
Alles erfunden: dev/render.py kennzeichnet es in der Fußzeile als Beispieldaten."""
from datetime import timedelta, timezone

PLACES = {"bonn hbf": (50.7323, 7.0970), "juridicum bonn": (50.7266, 7.0866), "poppelsdorfer platz": (50.7245, 7.0905),
          "poppelsdorfer allee 12": (50.7232, 7.0890), "stadthaus": (50.7352, 7.1000),
          "köln hbf": (50.9432, 6.9587)}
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
        name = next((k for k, v in PLACES.items() if abs(v[0] - to[0]) < 1e-4 and abs(v[1] - to[1]) < 1e-4), "bonn hbf")
        lines = LINES.get(name, [("BUS", "603")] * 3)
        base = now.astimezone(timezone.utc)
        if params.get("arriveBy") == "true":
            arrive = base.fromisoformat(params["time"].replace("Z", "+00:00"))
            start = arrive - timedelta(minutes=45 if name == "köln hbf" else 30)  # Köln: 45 min ab Bonn (seit 1.79)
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
