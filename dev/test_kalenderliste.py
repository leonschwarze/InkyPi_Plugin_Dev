"""Gemerkte Kalenderliste (seit 1.111), ohne Rendern.

  python dev/test_kalenderliste.py

Prüft load_calendar gegen den CalDAV-Testserver: Der zweite Abruf spart die drei PROPFIND-Anfragen und liefert dasselbe,
neue Termine erscheinen trotzdem sofort. Klappt etwas mit der gemerkten Liste nicht (Server weg, 401, Kalender gelöscht,
gewünschter Kalender fehlt), wird neu gefragt; ein Ausfall bleibt ein Fehler und wird nie zum leeren Kalender. Dazu:
andere Adresse, Ablauf nach einer Stunde, eingeschleuste fremde Adresse, „Jetzt aktualisieren“ im echten generate_image."""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
INKYPI = Path(os.environ.get("INKYPI_DIR", ROOT.parent / "InkyPi")) / "src"
sys.path.insert(0, str(ROOT / "dev"))
sys.path.insert(0, str(INKYPI))

import render  # noqa: E402

render.link_plugins(INKYPI)
os.chdir(INKYPI)

import requests  # noqa: E402
import caldav_server  # noqa: E402

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 12, 8, 20, tzinfo=TZ)
URL, USER, PASSWORD = caldav_server.start(NOW.date())
HOME = f"{URL}/remote.php/dav/{USER}/"

db = __import__("plugins.tagesdashboard.tagesdashboard", fromlist=["x"])
SETTINGS = dict(render.BASE_SETTINGS, nextcloudUrl=URL, username=USER, cfgVersion=str(db.CFG_VERSION), calendars="")
SECRETS = {"NEXTCLOUD_APP_PASSWORD": PASSWORD}
fails = 0


def check(name, got, want=True):
    global fails
    if got == want:
        print(f"ok     {name}")
    else:
        fails += 1
        print(f"FEHLER {name}\n       bekommen {got!r}, erwartet {want!r}")


# Anfragen mitschreiben; stoerung(method, url) darf stattdessen einen Fehler werfen
ANFRAGEN, echt = [], requests.Session.request
stoerung = None


def mitschreiben(self, method, url, *args, **kwargs):
    if method in ("PROPFIND", "REPORT"):
        ANFRAGEN.append((method, url))
        if stoerung:
            stoerung(method, url)
    return echt(self, method, url, *args, **kwargs)


requests.Session.request = mitschreiben


def laden(passwort=PASSWORD, **aenderung):
    """(Titel, Kalendernamen, PROPFINDs, REPORTs); bei RuntimeError steht die Meldung an erster Stelle."""
    ANFRAGEN.clear()
    settings = dict(SETTINGS, **aenderung)
    plugin = db.Tagesdashboard({"id": "tagesdashboard"})
    cfg = render.DevConfig((800, 480), "horizontal", dict(SECRETS, NEXTCLOUD_APP_PASSWORD=passwort))
    try:
        events, cals = plugin.load_calendar(settings, cfg, TZ, NOW.date(), lambda k: plugin._opt(settings, k) == "true")
        titel, namen = sorted(e["title"] for e in events), [c["name"] for c in cals]
    except RuntimeError as exc:
        titel, namen = str(exc), None
    arten = [m for m, _ in ANFRAGEN]
    return titel, namen, arten.count("PROPFIND"), arten.count("REPORT")


print("— Anfragen und Ergebnis")
erst = laden()
check("erster Abruf fragt die Kalenderliste (3 PROPFIND)", erst[2:], (3, len(erst[1])))
zweit = laden()
check("zweiter Abruf: gleiche Termine und Kalender (auch abgelehnte bleiben weg)", zweit[:2], erst[:2])
check("zweiter Abruf: nur noch die Termine", zweit[2:], (0, len(erst[1])))

auth = requests.Session()
auth.auth = (USER, PASSWORD)
tag = NOW.strftime("%Y%m%d")
auth.put(HOME + "personal/neu.ics", headers={"Content-Type": "text/calendar"}, data=(
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//dev//EN\r\nBEGIN:VEVENT\r\nUID:neu\r\nDTSTAMP:20260101T000000Z\r\n"
    f"SUMMARY:Ganz neu\r\nDTSTART:{tag}T140000Z\r\nDTEND:{tag}T150000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")).raise_for_status()
neu = laden()
check("neuer Termin sofort da, ohne neue Kalenderliste", ("Ganz neu" in neu[0], neu[2]), (True, 0))

print("— Liste gilt nicht mehr")
db._KALENDER_LISTE["t"] -= db.KALENDER_LISTE_SEKUNDEN + 1
check("nach einer Stunde wird neu gefragt", laden()[2], 3)

body = ('<?xml version="1.0"?><C:mkcalendar xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav"><D:set><D:prop>'
        '<D:displayname>Verein</D:displayname></D:prop></D:set></C:mkcalendar>')
auth.request("MKCALENDAR", HOME + "verein/", data=body).raise_for_status()
check("neuer Kalender fehlt noch in der gemerkten Liste", "Verein" in laden()[1], False)
check("in den Einstellungen genannt: sofort gefunden", laden(calendars="Verein")[1:3], (["Verein"], 3))
check("danach steht er in der Liste", ("Verein" in laden()[1], laden()[2]), (True, 0))
auth.delete(HOME + "verein/").raise_for_status()
weg = laden()
check("gelöschter Kalender: neu gefragt, Termine vollständig", (weg[0], "Verein" in weg[1], weg[2]), (neu[0], False, 3))
check("anderes Konto nutzt die gemerkte Liste nicht", laden(username="fremd")[2] > 0)

print("— Ausfall ist nie ein leerer Kalender")
laden()
check("Ausgangslage: Liste gemerkt", bool(db._KALENDER_LISTE))


def offline(method, url):
    raise requests.exceptions.ConnectionError("weg")


stoerung = offline
aus = laden()
check("Server weg: Fehler wie ohne Speicher", aus[:2], ("Nextcloud nicht erreichbar: ConnectionError", None))
check("Server weg: nach dem ersten Fehler keine weiteren Terminabfragen", aus[3] <= 3)
stoerung = None
check("Server wieder da: neu gefragt, alles da", (laden()[0], bool(db._KALENDER_LISTE)), (neu[0], True))
falsch = laden(passwort="falsch")
check("falsches Passwort: Meldung zur Anmeldung", "Anmeldung fehlgeschlagen" in str(falsch[0]))
check("falsches Passwort: nichts gemerkt", db._KALENDER_LISTE, {})


def einer_kaputt(method, url):
    if method == "REPORT" and "arbeit" in url:
        raise requests.exceptions.ConnectionError("weg")


laden()
stoerung = einer_kaputt
teil = laden()
check("ein Kalender kaputt: übrige Termine da, Liste nicht gemerkt",
      ("Ganz neu" in teil[0], "Projektsitzung" in teil[0], db._KALENDER_LISTE), (True, False, {}))
stoerung = None

print("— Sicherheit")
laden()
for cal in db._KALENDER_LISTE["found"]:
    cal["url"] = "http://127.0.0.1:9/fremd/"
fremd = laden()
check("fremde Adresse in der Liste: nie angefragt, Liste verworfen",
      ([u for _, u in ANFRAGEN if ":9/" in u], fremd[0]), ([], neu[0]))

print("— „Jetzt aktualisieren“")


class ManualRefresh:  # Name wie in InkyPi, siehe _manual_refresh
    def execute(self, fn):
        return fn()


class Halt(Exception):
    pass


def halt(*args, **kwargs):  # direkt nach der Entscheidung über den Bild-Cache anhalten
    raise Halt


db.Tagesdashboard.current_time = lambda self, tz: NOW.astimezone(tz)
db.nina.load = lambda *a, **k: None
aufgaben, db.parallel.Aufgaben.start = db.parallel.Aufgaben.start, halt


def bild():
    plugin = db.Tagesdashboard({"id": "tagesdashboard"})
    try:
        plugin.generate_image(dict(SETTINGS, ninaEnabled="false"), render.DevConfig((800, 480), "horizontal", SECRETS))
    except Halt:
        return True
    return False


laden()
check("normaler Takt behält die Liste", (bild(), bool(db._KALENDER_LISTE)), (True, True))
check("„Jetzt aktualisieren“ leert sie", (ManualRefresh().execute(bild), db._KALENDER_LISTE), (True, {}))
db.parallel.Aufgaben.start = aufgaben

print("Alles in Ordnung." if not fails else f"{fails} Fehler.")
sys.exit(1 if fails else 0)
