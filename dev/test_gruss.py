"""Grußkarten (tagesdashboard/gruss.py, seit 1.70).

  python dev/test_gruss.py

Prüft: Einlesen (ungültige Einträge fallen weg, Text gekürzt, Leerraum bereinigt, unbekannte Pose → Standard),
Datumslogik (einmalig nur am Tag, jährlich jedes Jahr, 29.2. in Nicht-Schaltjahren am 28.2., erster Eintrag
gewinnt), alle Posen vorhanden und mit dem echten generate_image: Karte am Tag, nicht am Vortag, Schalter,
alte Einstellungen (v30: Standard an), kaputtes JSON bringt nie das Bild zu Fall, Nachtbild ohne Karte.
"""
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DEV = ROOT / "dev"
INKYPI = Path(os.environ.get("INKYPI_DIR", ROOT.parent / "InkyPi")) / "src"
sys.path.insert(0, str(DEV))
sys.path.insert(0, str(ROOT / "tagesdashboard"))
sys.path.insert(0, str(ROOT / "dwd_wetter"))
sys.path.insert(0, str(INKYPI))  # für BasePlugin

import gruss  # noqa: E402
import katze  # noqa: E402
from PIL import Image  # noqa: E402

FAILED = []
TZ = ZoneInfo("Europe/Berlin")


def check(name, condition):
    print(f"[{'ok' if condition else 'FEHLER'}] {name}")
    if not condition:
        FAILED.append(name)


def card(**kw):
    base = {"day": 10, "month": 11, "year": None, "yearly": True, "pose": "schaffst", "text": "Du schaffst das!"}
    base.update(kw)
    return base


def parse(*cards):
    return gruss.parse_cards(json.dumps(list(cards)))


# ---------------------------------------------------------------- Einlesen
check("leer / kein JSON / falscher Typ → keine Karten",
      gruss.parse_cards("") == [] and gruss.parse_cards("{kaputt") == [] and gruss.parse_cards('{"a":1}') == []
      and gruss.parse_cards(None) == [])
check("gültiger Eintrag bleibt", len(parse(card())) == 1)
check("ohne Text fällt weg", parse(card(text="  ")) == [])
check("Tag 31.4. fällt weg", parse(card(day=31, month=4)) == [])
check("Monat 13 fällt weg", parse(card(month=13)) == [])
check("einmalig ohne Jahr fällt weg", parse(card(yearly=False, year=None)) == [])
check("einmalig 29.2.2027 fällt weg, 29.2.2028 bleibt",
      parse(card(day=29, month=2, yearly=False, year=2027)) == []
      and len(parse(card(day=29, month=2, yearly=False, year=2028))) == 1)
check("jährlich ignoriert das Jahr", parse(card(year=2020))[0]["year"] is None)
check("Text: Leerraum bereinigt", parse(card(text="  Viel \n  Glück  "))[0]["text"] == "Viel Glück")
check(f"Text auf {gruss.TEXT_MAX} Zeichen gekürzt", len(parse(card(text="x" * 400))[0]["text"]) == gruss.TEXT_MAX)
check("unbekannte Pose → Standard", parse(card(pose="drache"))[0]["pose"] == gruss.DEFAULT_POSE)
check("Zahlen als Text („10“) werden gelesen", len(parse(card(day="10", month="11"))) == 1)
check("Müll im Eintrag (Zahl statt Objekt) stört nicht", len(gruss.parse_cards('[1, null, {"day":10,"month":11,"yearly":true,"text":"a"}]')) == 1)
check(f"höchstens {gruss.MAX_CARDS} Karten", len(parse(*[card(text=f"t{i}") for i in range(50)])) == gruss.MAX_CARDS)
check("yearly als Text „true“ zählt", parse(card(yearly="true"))[0]["yearly"] is True)

# ---------------------------------------------------------------- Datum
once = parse(card(yearly=False, year=2026))
check("einmalig: am Tag", len(gruss.cards_on(date(2026, 11, 10), once)) == 1)
check("einmalig: nicht im Jahr darauf", gruss.cards_on(date(2027, 11, 10), once) == [])
check("einmalig: nicht am Vortag / Folgetag",
      gruss.cards_on(date(2026, 11, 9), once) == [] and gruss.cards_on(date(2026, 11, 11), once) == [])
yearly = parse(card())
check("jährlich: in jedem Jahr", all(gruss.cards_on(date(y, 11, 10), yearly) for y in (2026, 2027, 2040)))
leap = parse(card(day=29, month=2))
check("jährlich 29.2.: im Schaltjahr am 29.2., nicht am 28.2.",
      gruss.cards_on(date(2028, 2, 29), leap) and not gruss.cards_on(date(2028, 2, 28), leap))
check("jährlich 29.2.: sonst am 28.2.", bool(gruss.cards_on(date(2027, 2, 28), leap)))
two = parse(card(text="erste", pose="glück"), card(text="zweite", pose="danke"))
got = gruss.card(date(2026, 11, 10), two)
check("zwei Karten am selben Tag: die erste gewinnt, „more“ zählt", got["text"] == "erste" and got["more"] == 1)
check("kein Treffer → None", gruss.card(date(2026, 3, 3), two) is None)

# ---------------------------------------------------------------- Posen und Überschriften
check("jede Anlass-Pose gibt es in katze.POSES", all(k in katze.POSES for k, _ in gruss.OCCASIONS))
check("jeder Anlass hat eine Überschrift", all(label for _, label in gruss.OCCASIONS))
check("Standard-Pose ist ein Anlass", gruss.DEFAULT_POSE in gruss.LABELS)
check("Anlass-Posen sind nie zufällige Alltagsposen", not any(k in katze.EVERYDAY for k, _ in gruss.OCCASIONS))
got = gruss.card(date(2026, 11, 10), yearly)
check("Karte: Überschrift, Text, SVG mit Klasse cat",
      got["label"] == "Du schaffst das" and got["text"] == "Du schaffst das!" and got["cat"]["svg"].startswith('<svg class="cat"'))

# ---------------------------------------------------------------- mit dem echten generate_image
os.chdir(INKYPI)
sys.path.insert(0, str(INKYPI))
import caldav_server  # noqa: E402
import mock_brightsky  # noqa: E402
import mock_news  # noqa: E402
import mock_radar  # noqa: E402
import mock_luft  # noqa: E402
import mock_pollen  # noqa: E402
import mock_nina  # noqa: E402
import mock_xkcd  # noqa: E402

link = INKYPI / "plugins" / "tagesdashboard"
if not link.exists():
    link.symlink_to(ROOT / "tagesdashboard")
from plugins.tagesdashboard import tagesdashboard as td  # noqa: E402

seen = {}


class Cfg:
    def get_resolution(self):
        return (800, 480)

    def get_config(self, key, default=None):
        return {"timezone": "Europe/Berlin", "orientation": "horizontal"}.get(key, default)

    def load_env_key(self, key):
        return seen.get("pw") if key == "NEXTCLOUD_APP_PASSWORD" else None


def run(t, **extra):
    """Parameter, die ans Template gingen (render_image abgefangen)."""
    mock_brightsky.install(t, "trocken")
    mock_news.install(t, "normal")
    mock_radar.install(t, "trocken")
    for mod in (mock_luft, mock_pollen, mock_nina):
        mod.install(t)
    mock_xkcd.install(t, "normal")
    import mock_ziel  # merkt sich den vorigen get, deshalb zuletzt
    mock_ziel.install(t)
    url, user, pw = caldav_server.start(t.date())
    seen["pw"] = pw
    td._IMAGE_CACHE.clear()
    td._NIGHT_CACHE.clear()
    p = td.Tagesdashboard({"id": "tagesdashboard"})
    p.current_time = lambda tz: t.astimezone(tz)
    got = {}
    p.render_image = lambda dims, html, css, params: got.update(params) or Image.new("RGB", dims, "white")
    settings = {"nextcloudUrl": url, "username": user, "latitude": "50.73", "longitude": "7.10", "einkSnap": "false",
                "verifySSL": "false", **extra}
    p.generate_image(settings, Cfg())
    return got


T = datetime(2026, 11, 10, 15, 7, tzinfo=TZ)
LIST = json.dumps([card(pose="glück", text="Viel Glück bei der Ratssitzung!")])
got = run(T, grussCards=LIST)
check("Karte am Tag", bool(got.get("gruss")) and got["gruss"]["text"] == "Viel Glück bei der Ratssitzung!")
check("… mit Überschrift „Viel Glück“", got["gruss"]["label"] == "Viel Glück")
got = run(T.replace(day=9), grussCards=LIST)
check("Vortag: keine Karte", not got.get("gruss"))
got = run(T, grussCards=LIST, cfgVersion="31")
check("cfgVersion 31, Schalter nicht gesetzt = aus", not got.get("gruss"))
got = run(T, grussCards=LIST, cfgVersion="31", grussEnabled="true")
check("cfgVersion 31, Schalter an: Karte", bool(got.get("gruss")))
got = run(T, grussCards=LIST, cfgVersion="30")
check("alte Einstellungen (v30): Standard an", bool(got.get("gruss")))
got = run(T, grussCards="{kaputt")
check("kaputtes JSON: kein Fehler, keine Karte", not got.get("gruss") and bool(got))
got = run(T)
check("ohne Einträge: keine Karte", not got.get("gruss"))
got = run(T.replace(hour=23, minute=40), grussCards=LIST)
check("Nachtbild: keine Karte", not got.get("gruss"))

print()
print("Alles in Ordnung." if not FAILED else f"{len(FAILED)} Fehler: {', '.join(FAILED)}")
sys.exit(1 if FAILED else 0)
