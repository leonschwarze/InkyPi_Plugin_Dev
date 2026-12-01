"""Simulierte OpenBoards-Antworten (Aufbau wie die echte Antwort vom 1.12.2026, gekürzt).

    mock_openboards.install(now, scenario)   # ok, spaet, ausfall, gleis, stoerung, down, 403, leer

Ersetzt requests.Session.post; alles andere (get) läuft unverändert weiter.
Bonn Hbf (8000044) -> RE5 um 7:42, Düsseldorf Hbf (8000085) als Ausstieg, ca. 52 min Fahrzeit."""
import json
from datetime import timedelta

import requests

BONN, DUS, KOELN = "8000044", "8000085", "8000207"
NAMES = {BONN: "Bonn Hbf", DUS: "Düsseldorf Hbf", KOELN: "Köln Hbf", "8000191": "Koblenz Hbf"}


class Resp:
    def __init__(self, code, data=None):
        self.status_code, self._d = code, data
        self.content = json.dumps(data).encode() if data is not None else b""

    def json(self):
        if self._d is None:
            raise ValueError("kein JSON")
        return self._d


def _stops():
    return [{"evaNumber": e, "localizedNames": [{"language": "deu", "name": n}]} for e, n in NAMES.items()]


def install(now, scenario="ok"):
    dep = now.replace(hour=7, minute=42, second=0, microsecond=0)
    delay = {"spaet": 12, "stoerung": 12}.get(scenario, 0)
    block = {"attributes": [], "disruptions": [], "risCauseCodes": []}
    ids = []
    if scenario == "stoerung":
        block["risCauseCodes"].append({"messageID": 111, "code": "36", "descriptions": [
            {"language": "deu", "text": "Technische Störung am Zug"}]})
        block["disruptions"].append({"messageID": 222, "effect": "SIGNIFICANT_DELAYS", "descriptions": [
            {"language": "deu", "text": "Signalstörung zwischen Köln und Düsseldorf. Es kommt zu Verspätungen."}]})
        ids = [111, 222]

    def entry(kind, eva, sched):
        e = {"journeyId": "j-re5-1", "evaNumber": eva, "timeSchedule": sched.isoformat(),
             "time": (sched + timedelta(minutes=delay)).isoformat(),
             "timeType": "REAL" if delay or scenario == "ok" else "PREVIEW",
             "platformSchedule": {"name": "1"}, "platform": {"name": "4" if scenario == "gleis" else "1"},
             "journeyInfo": {"destination": {"evaNumber": "8000191"}, "headerJourneyNumber": 28526},
             "transport": {"category": "NX", "journeyNumber": 28526, "journeyDescription": "RE5",
                           "line": {"name": "RE5"}, "type": "TRAIN",
                           "via": [{"evaNumber": KOELN, "displayPriority": 1},
                                   {"evaNumber": DUS, "displayPriority": 2}]},
             "messages": ids}
        if scenario == "ausfall":
            e["cancelled"] = True
        return {kind: e}

    def post(self, url, headers=None, json=None, timeout=None, **kw):
        if scenario == "down":
            raise requests.ConnectionError("simuliert")
        if scenario == "403":
            return Resp(403, {"message": "not registered"})
        if not (headers or {}).get("DB-Api-Key"):
            return Resp(401, {})
        board = url.rsplit("/", 1)[-1]
        eva = json["stopPlaceOrStation"]["evaNumbers"][0]
        start = requests.utils and __import__("datetime").datetime.fromisoformat(json["timeWindow"]["timeStart"])
        body = {"messages": block, "stopPlaces": _stops(), "departures": [], "arrivals": []}
        if scenario == "leer":
            return Resp(200, body)
        if board == "departures" and eva == BONN:
            e = entry("departures", eva, dep)["departures"]
            if start <= dep <= start + timedelta(minutes=30):
                body["departures"] = [dict(e, departureId="d1")]
        if board == "arrivals" and eva == DUS:
            arr = dep + timedelta(minutes=52)
            if start <= arr <= start + timedelta(minutes=30):
                body["arrivals"] = [dict(entry("arrivals", eva, arr)["arrivals"], arrivalId="a1")]
        return Resp(200, body)

    requests.Session.post = post
