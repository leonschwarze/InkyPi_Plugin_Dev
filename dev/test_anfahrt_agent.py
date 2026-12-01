"""Anfahrt: eigener User-Agent bei Transitous (tagesdashboard/anfahrt.py).

  python dev/test_anfahrt_agent.py

Hintergrund: Transitous antwortet auf allgemeine Kennungen wie "python-requests/x.y" mit HTTP 403
("Generic user-agent headers are not allowed"). Bis 1.59 setzte `_session` die eigene Kennung nur per
`setdefault`; eine frische `requests.Session()` hat aber schon eine, also wurde sie nie ersetzt.
Prüft: neue Sitzung, übergebene Sitzung mit Standardkennung, bewusst gesetzte fremde Kennung,
und dass die Kennung wirklich im Aufruf an Transitous ankommt (Mock verhält sich wie der Server).
"""
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tagesdashboard"))

import anfahrt  # noqa: E402

FAILED = []


def check(name, condition):
    print(("OK     " if condition else "FEHLER ") + name)
    if not condition:
        FAILED.append(name)


class Resp:
    def __init__(self, code, data):
        self.status_code, self._data = code, data

    def json(self):
        return self._data


def fake_get(self, url, params=None, **kw):
    """Wie Transitous: allgemeine Kennung -> 403, sonst eine Ortsliste."""
    if self.headers.get("User-Agent", "").lower().startswith("python-requests"):
        return Resp(403, {})
    return Resp(200, [{"lat": 50.73, "lon": 7.09}])


check("neue Sitzung bekommt die Dashboard-Kennung", anfahrt._session(None).headers["User-Agent"] == anfahrt.USER_AGENT)
check("übergebene Sitzung mit Standardkennung wird ersetzt",
      anfahrt._session(requests.Session()).headers["User-Agent"] == anfahrt.USER_AGENT)
fremd = requests.Session()
fremd.headers["User-Agent"] = "Mein-Agent/1"
check("bewusst gesetzte fremde Kennung bleibt", anfahrt._session(fremd).headers["User-Agent"] == "Mein-Agent/1")

original = requests.Session.get
requests.Session.get = fake_get
try:
    cfg = {"places": [], "home": (50.7374, 7.0982)}
    pos = anfahrt.resolve(anfahrt._session(None), "Juridicum\nBonn", cfg)
    check("Ortssuche kommt durch (kein 403)", pos == (50.73, 7.09))
    anfahrt._GEO.clear()
    pos = anfahrt.resolve(requests.Session(), "Juridicum\nBonn", cfg)  # ohne _session: so war der Fehler
    check("Gegenprobe: ungeglättete Standardsitzung bekommt 403 (Mock verhält sich wie Transitous)", pos is None)
finally:
    requests.Session.get = original

print("\n" + ("ALLES OK" if not FAILED else f"{len(FAILED)} FEHLER: {FAILED}"))
sys.exit(1 if FAILED else 0)
