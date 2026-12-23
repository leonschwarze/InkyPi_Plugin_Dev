"""
Tagesdashboard – Wetter (DWD) und Nextcloud-Kalender auf einem Bild.

Das Plugin ist eigenständig. Im Unterordner lib/ liegen die Bausteine der
beiden Einzel-Plugins:
  lib/dwd_wetter.py, lib/dwd_icons.py   Wetterdaten, Symbole, Warnungen
  lib/nextcloud_kalender.py             CalDAV-Abruf, Serientermine
Die Einzel-Plugins müssen dafür nicht installiert sein.

Was das Dashboard selbst hinzufügt:
  * Fokus-Tag: tagsüber das Wetter von heute, abends (einstellbar) das von morgen
  * Tageskurve 6–24 Uhr mit "jetzt"-Linie
  * Kleidungsempfehlung für die Zeit, in der man unterwegs ist (aus den Terminen)
  * Regenwahrscheinlichkeit direkt an den Terminen
  * Live-Daten eines Pendelzuges in einem Zeitfenster (bahn.py)
  * morgens Schlagzeilen für Bonn, NRW und Bund (nachrichten.py)
  * abends: Wäsche vom Balkon holen? (waesche.py)
  * nachts ein ruhiges Nachtbild, sonntagabends eine Wochenvorschau (ansichten.py)
  * Anfahrt zu Terminen: Rad oder ÖPNV je nach Wetter, und wann man los muss (anfahrt.py)
  * Festtage: Gruß im Kopf und Festbild an Heiligabend und Silvester; Geburtstage (festtage.py)
  * Statusanzeige im Kopf, wenn eine Datenquelle ausfällt, nach ~2 h mit „seit …“ (status.py)
"""

import json
import logging
import math
import os
import sys
import threading
import time as time_mod
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import requests

from plugins.base_plugin.base_plugin import BasePlugin

logger = logging.getLogger(__name__)

try:
    from .lib import dwd_wetter as dwd
    from .lib import dwd_icons as icons
    from .lib import nextcloud_kalender as nc
    from .lib import eink
    from .lib import zeichensatz
    IMPORT_ERROR = None
except Exception as exc:  # Plugin soll InkyPi beim Start nicht blockieren
    logger.exception("Bausteine des Tagesdashboards konnten nicht geladen werden")
    dwd = icons = nc = eink = zeichensatz = None
    IMPORT_ERROR = exc

try:
    from . import (kleidung, bahn, nachrichten, waesche, ansichten, nachtgrafik, anfahrt, festtage, radar, luft,
                   katze, pollen, meteore, finsternisse, planeten, status, urlaub, wahlkampf, iss, ostereier, livestream,
                   pegel, pizustand, advent, zielort, laufen, kurzraus, umschwung, glaette, polarlicht, nina, wochenlast, laufbilanz, monat,
                   xkcd, klima, schnee, freigabe, feierabend, hilfsbild, hilfsdaten, diagnose, logseite, telemetrie, tageskunst, weiter, ort,
                   kartenausschnitt, gruss, foto, reise, planb, streckenlage, sperrung, protokoll, parallel, zugbilanz, trocken, geschenkt)
except ImportError:  # pragma: no cover
    from plugins.tagesdashboard import (kleidung, bahn, nachrichten, waesche, ansichten, nachtgrafik, anfahrt,
                                        festtage, radar, luft, katze, pollen, meteore, finsternisse, planeten,
                                        status, urlaub, wahlkampf, iss, ostereier, livestream, pegel, pizustand, advent,
                                        zielort, laufen, kurzraus, umschwung, glaette, polarlicht, nina, wochenlast,
                                        laufbilanz, monat, xkcd, klima, schnee, freigabe, feierabend, hilfsbild,
                                        hilfsdaten, diagnose, logseite, telemetrie, tageskunst, weiter, ort, kartenausschnitt, gruss, foto, reise,
                                        planb, streckenlage, sperrung, protokoll, parallel, zugbilanz, trocken, geschenkt)

# Wahlurne (Stimmzettel mit Kreuz steckt im Schlitz)
WAHL_ICON = ('<svg class="{cls}" viewBox="0 0 32 32" aria-hidden="true">'
             '<path d="M10 3 H22 V17 H10 Z" fill="#FFFFFF" stroke="#000" stroke-width="2.2"/>'
             '<path d="M13 6.5 l6 6 M19 6.5 l-6 6" stroke="#E3001B" stroke-width="2.4" stroke-linecap="round"/>'
             '<rect x="3.5" y="15" width="25" height="14" rx="2" fill="#E3001B" stroke="#000" stroke-width="2.2"/>'
             '<rect x="8" y="17.6" width="16" height="2.6" fill="#000"/></svg>')

# Läufer (Lauf-Fenster, seit 1.37) und Eiskristall (Glätte-Hinweis, seit 1.37), 48er-ViewBox wie die Karten-Icons
# Wetterumschwung (seit 1.100): Thermometer mit Pfeil nach unten und Böenstrich
UMSCHWUNG_ICON = ('<svg class="{cls}" viewBox="0 0 48 48" aria-hidden="true">'
                  '<path d="M16 6h8v24a8 8 0 1 1-8 0z" fill="#FFFFFF" stroke="#000" stroke-width="3" stroke-linejoin="round"/>'
                  '<circle cx="20" cy="36" r="4.6" fill="#E3001B"/><path d="M20 34V16" stroke="#E3001B" stroke-width="3.4" '
                  'stroke-linecap="round"/><path d="M34 12v22M28 28l6 7 6-7" fill="none" stroke="#0082C9" stroke-width="3.6" '
                  'stroke-linecap="round" stroke-linejoin="round"/></svg>')
# Sperrung vorbei (seit 1.100): Haus mit Haken
OFFEN_ICON = ('<svg class="{cls}" viewBox="0 0 48 48" aria-hidden="true">'
              '<path d="M6 22 L24 6 L42 22 V42 H6 Z" fill="#FFFFFF" stroke="#000" stroke-width="3" stroke-linejoin="round"/>'
              '<path d="M15 28 L22 35 L34 20" fill="none" stroke="#2E9E3F" stroke-width="5" stroke-linecap="round" '
              'stroke-linejoin="round"/></svg>')
# Kurz raus (seit 1.95): Sonne über einer Bank
KURZ_ICON = ('<svg class="{cls}" viewBox="0 0 48 48" aria-hidden="true">'
             '<circle cx="24" cy="17" r="7" fill="#FFC400" stroke="#000" stroke-width="3"/>'
             '<path d="M24 3v4M24 27v4M10 17h4M34 17h4M14 7l3 3M34 7l-3 3" stroke="#000" stroke-width="3" '
             'stroke-linecap="round"/>'
             '<path d="M6 40h36M10 40v-6h28v6" fill="none" stroke="#2E9E3F" stroke-width="3.4" stroke-linecap="round" '
             'stroke-linejoin="round"/></svg>')
RUN_ICON = ('<svg class="{cls}" viewBox="0 0 48 48" aria-hidden="true">'
            '<circle cx="31" cy="7.5" r="4.6" fill="#000"/>'
            '<path d="M27.5 15 L21 28.5 M26 17.5 L33.5 22.5 L39 18.5 M26 17.5 L17.5 20 L13 26 '
            'M21 28.5 L29.5 33.5 L27 43 M21 28.5 L15 36.5 L7 36" fill="none" stroke="#000" stroke-width="3.8" '
            'stroke-linecap="round" stroke-linejoin="round"/><path d="M4 46 H44" stroke="#2E9E3F" stroke-width="3.2" '
            'stroke-linecap="round"/></svg>')
ICE_ICON = ('<svg class="{cls}" viewBox="0 0 48 48" aria-hidden="true"><g fill="none" stroke="#0082C9" stroke-width="3.6" '
            'stroke-linecap="round" stroke-linejoin="round"><path d="M24 4 V44 M6.7 14 L41.3 34 M6.7 34 L41.3 14"/>'
            '<path d="M18.5 7.5 L24 13 L29.5 7.5 M18.5 40.5 L24 35 L29.5 40.5 M5.5 21.5 L13 20 L10.5 12.5 '
            'M42.5 26.5 L35 28 L37.5 35.5 M5.5 26.5 L13 28 L10.5 35.5 M42.5 21.5 L35 20 L37.5 12.5"/></g></svg>')

# Kamera (Fotowetter-Karte, seit 1.78), 48er-ViewBox wie die Karten-Icons: Gehäuse, Objektiv mit gelbem Kern, roter Auslöser
FOTO_ICON = ('<svg class="{cls}" viewBox="0 0 48 48" aria-hidden="true">'
             '<path d="M4 16 Q4 12 8 12 H15 L18 7 H30 L33 12 H40 Q44 12 44 16 V37 Q44 41 40 41 H8 Q4 41 4 37 Z" '
             'fill="#FFFFFF" stroke="#000" stroke-width="3" stroke-linejoin="round"/>'
             '<circle cx="24" cy="27" r="9.5" fill="#FFFFFF" stroke="#000" stroke-width="3"/>'
             '<circle cx="24" cy="27" r="4" fill="#FFC400" stroke="#000" stroke-width="2.4"/>'
             '<rect x="35" y="15.5" width="5" height="3.4" fill="#E3001B"/></svg>')

# Schneewolke mit zwei Flocken (Schnee-Karte, seit 1.42), 48er-ViewBox wie die Karten-Icons; Flocken als
# Sternchen aus drei Strichen – kleine Kreise oder Kristalle mit Seitenästen laufen bei 30 px zu
SNOW_ICON = ('<svg class="{cls}" viewBox="0 0 48 48" aria-hidden="true">'
             '<path d="M8 24 Q2 24 2 18.5 Q2 13 8.5 13 Q10.5 4 20.5 4 Q29.5 4 31.5 11 Q34.5 8.5 38.5 9.5 Q45.5 11 45 17.5 '
             'Q46 24 38 24 Z" fill="#FFFFFF" stroke="#000" stroke-width="2.8" stroke-linejoin="round"/>'
             '<g stroke="#0082C9" stroke-width="3.6" stroke-linecap="round">'
             '<path d="M14 29 V45 M7.1 33 L20.9 41 M7.1 41 L20.9 33"/>'
             '<path d="M34 29 V45 M27.1 33 L40.9 41 M27.1 41 L40.9 33"/></g></svg>')

# Einzelne Flocke für Tageskurve und Legende (seit 1.42): Sternchen aus drei Strichen, Blau wie die Regenbalken
FLAKE_SVG = ('<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.6 V14.4 M2.5 4.8 L13.5 11.2 M2.5 11.2 L13.5 4.8" '
             'stroke="#0082C9" stroke-width="2.4" stroke-linecap="round" fill="none"/></svg>')

# Sirene mit Blinklicht (Warnungen aus NINA, seit 1.38), 48er-ViewBox wie die Karten-Icons
NINA_ICON = ('<svg class="{cls}" viewBox="0 0 48 48" aria-hidden="true">'
             '<path d="M12 36 V26 A12 12 0 0 1 36 26 V36 Z" fill="#E3001B" stroke="#000" stroke-width="3" stroke-linejoin="round"/>'
             '<path d="M18.5 26 A5.5 5.5 0 0 1 24 20.5" fill="none" stroke="#FFFFFF" stroke-width="3" stroke-linecap="round"/>'
             '<rect x="7" y="36" width="34" height="7" rx="1.5" fill="#000"/>'
             '<path d="M24 3.5 V9 M8.5 9.5 L12.5 13.5 M39.5 9.5 L35.5 13.5 M2.5 24 H7.5 M40.5 24 H45.5" stroke="#000" '
             'stroke-width="3.4" stroke-linecap="round"/></svg>')

KALENDER_CACHE_SEKUNDEN = 300  # Seite „Abfahrt“ (seit 1.76): Kalender so lange im Speicher halten (Taste C mehrfach hintereinander)
_WEITER_KALENDER = {}          # {"key", "t", "events", "calendars"} – nur für die Seite „Abfahrt“
_RENDER_MESSEN = threading.Lock()  # render_gemessen (seit 1.77): höchstens eine Messung zugleich (siehe dort)
KALENDER_LISTE_SEKUNDEN = 3600  # Adressen, Namen und Farben der Kalender so lange merken (seit 1.111), Termine nie
_KALENDER_LISTE = {}            # {"key", "t", "found", "own"}; siehe load_calendar
_HISTORY = {}  # Wochenlast: Termine der vergangenen Wochen, einmal am Tag abgefragt (seit 1.38)

WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
WOCHENTAGE_KURZ = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
MONATE = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
          "August", "September", "Oktober", "November", "Dezember"]

DEFAULTS = {
    "homeState": "",   # Bundesland des Wetter-Orts (Kürzel, aus der Ortssuche); leer = NW in Bonn, sonst unbekannt (ort.py)
    "sensitivity": "empfindlich",
    "switchHour": "20",
    "calendarDays": "7",
    "showAlerts": "true",
    "showWear": "true",
    "showGraph": "true",
    "rainOnEvents": "true",
    "useColors": "true",
    "showLocation": "true",
    "showPast": "false",
    "verifySSL": "true",
    "einkSnap": "true",
    # Zug (seit cfgVersion 2)
    "trainEnabled": "false",
    "trainStation": "Bonn Hbf",
    "trainLine": "RE 5",
    "trainTime": "08:04",
    "trainFrom": "06:30",
    "trainTo": "08:15",
    "trainMo": "false", "trainDi": "true", "trainMi": "false", "trainDo": "false",
    "trainFr": "false", "trainSa": "false", "trainSo": "false",
    "quietMinutes": "15",
    # Ausstieg und Störungsmonitor (seit cfgVersion 7)
    "trainTarget": "Düsseldorf Hbf",
    "trainAlerts": "true",
    "trainRoute": "true",       # Streckenmeldungen der VRR-Auskunft (seit cfgVersion 12)
    "trainPlanB": "true",       # Plan B bei Störung oder Verspätung (seit cfgVersion 34)
    "planbRecoverMin": "20", "planbRecoverDelay": "5",   # pünktlicher Zug überstimmt die Lage (seit 1.96)
    "trainPlanBQr": "true",     # QR-Code zur Verbindungssuche der Bahn unter Plan B (seit cfgVersion 35)
    "trainClosure": "true",     # Sperrung auf dem Weg erkennen, Vorabend-Karte und Nachtbild-Hinweis (seit cfgVersion 36)
    "trainClosureKnown": "",    # eigene Sperrung als Rückfall: „Köln Hbf; 8.1.2027 21:00 – 19.1.2027 21:00“ (leer erlaubt)
    # Zugfahrten aus dem Kalender (seit cfgVersion 33)
    "reiseEnabled": "true", "reiseLead": "30", "reiseBuffer": "5",
    # Nachrichten (seit cfgVersion 3)
    "newsEnabled": "true",
    "newsFrom": "06:00", "newsTo": "09:30",
    "newsWeekendFrom": "08:00", "newsWeekendTo": "10:30",
    "newsBonnUrl": nachrichten.DEFAULT_FEEDS["bonn"][2],
    "newsBonnFilter": "/bonn/",
    "newsNrwUrl": nachrichten.DEFAULT_FEEDS["nrw"][2],
    "newsBundUrl": nachrichten.DEFAULT_FEEDS["bund"][2],
    # Frankreich (seit cfgVersion 10)
    "newsFrEnabled": "false",
    "newsFrUrl": nachrichten.DEFAULT_FEEDS["fr"][2],
    # Wäsche (seit cfgVersion 4)
    "laundryEnabled": "true",
    "laundryFrom": "17:00", "laundryTo": "23:00",
    "laundryCovered": "false",
    # Nachtbild und Wochenvorschau (seit cfgVersion 5)
    "nightEnabled": "true", "nightFrom": "23:00", "nightTo": "06:00", "nightFreeze": "true",
    "weekEnabled": "true", "weekFrom": "18:00", "weekTo": "23:00",
    # Bonner Silhouette im Nachtbild (seit cfgVersion 6)
    "nightArt": "true",
    # Anfahrt zu Terminen (seit cfgVersion 8)
    "tripEnabled": "false",
    "tripHome": "false",
    "tripBuffer": "5",
    "tripRainProb": "30",
    "tripBikeMax": "30",   # längster Radweg in Minuten, 0 = keine Grenze (seit 1.92; Text, deshalb keine cfgVersion nötig)
    "tripMaxGap": "90",
    "tripLead": "120",
    "tripStart": "",
    "tripPlaces": "",
    "weiterStops": weiter.DEFAULT_STOPS,   # Ziele der Seite „Weiter“ (Taste C, seit 1.64); Text, deshalb keine cfgVersion nötig
    "tripSkip": anfahrt.DEFAULT_SKIP,
    # Festtage und Geburtstage (seit cfgVersion 9)
    "festXmas": "true",
    "festNye": "true",
    "festBday": "true",
    "birthdays": "",
    # Grußkarten (seit cfgVersion 31): Schalter und Liste (JSON, leer erlaubt)
    "grussEnabled": "true",
    "grussCards": "",
    # Fotowetter-Karte (seit cfgVersion 32)
    "fotoEnabled": "true",
    # Regenradar (seit cfgVersion 10)
    "radarEnabled": "true",
    # Luftqualität (seit cfgVersion 11)
    "airEnabled": "true",
    "airLevel": "3",            # 3 = ab mäßig, 4 = ab schlecht
    "airRadius": "3",           # km um den Wetter-Ort
    "airGases": "false",        # Ozon und NO2 der Messstation mitbewerten
    "airStation": luft.DEFAULT_STATION,
    # Katze (seit cfgVersion 13)
    "catEnabled": "true",
    "catWeather": "true",       # Pose passt sich dem Wetter an
    "catNight": "true",         # schläft im Nachtbild auf dem Mond (seit cfgVersion 14)
    # Pollenflug (seit cfgVersion 15)
    "pollenEnabled": "true",
    "pollenLevel": "1",         # 1 = ab gering, 2 = ab mittel, 3 = ab hoch
    "pollenRegion": "",         # leer = Bonn (Teilregion 41, Rhein.-Westf. Tiefland)
    "pollenHasel": "true", "pollenErle": "true", "pollenEsche": "true", "pollenBirke": "true",
    "pollenGraeser": "true", "pollenRoggen": "true", "pollenBeifuss": "true", "pollenAmbrosia": "true",
    # Sternschnuppenströme im Nachtbild (seit cfgVersion 16)
    "meteorEnabled": "true",
    # Mondfinsternisse im Nachtbild (seit cfgVersion 17)
    "eclipseEnabled": "true",
    # Helle Planeten im Nachtbild (seit cfgVersion 18)
    "planetEnabled": "true",
    # Urlaubsbild, Wahlkampf-Modus, ISS-Überflug (seit cfgVersion 19)
    "urlaubEnabled": "true",
    "urlaubWords": urlaub.DEFAULT_KEYWORDS,
    "urlaubMinDays": str(urlaub.MIN_DAYS),
    "wahlEnabled": "true",
    "wahlArt": wahlkampf.DEFAULT_ART,   # landtag | bundestag | europa | kommunal
    "wahlTag": "",                       # leer: nur für die Landtagswahl NRW bekannt (25.04.2027)
    "wahlWords": wahlkampf.DEFAULT_WORDS,
    "issEnabled": "true",
    # Livestream-Karte während einer Ratssitzung (seit cfgVersion 20)
    "liveEnabled": "true",
    "liveWords": livestream.DEFAULT_WORDS,
    "liveUrl": livestream.DEFAULT_URL,
    # Rhein auf echtem Pegel im Nachtbild, Zustand des Pi in der Wochenvorschau (seit cfgVersion 21)
    "pegelEnabled": "true",
    "piEnabled": "true",
    # Freie Abende in der Wochenvorschau, Adventskranz im Kopf (seit cfgVersion 22)
    "freeEnabled": "true", "freeFrom": "18:00", "freeTo": "22:00",
    "adventEnabled": "true",
    # Wetter am Zielort: Zeile an auswärtigen Terminen (seit cfgVersion 23)
    "zielEnabled": "true",
    # Lauf-Fenster, Glätte-Hinweis, Polarlicht im Nachtbild (seit cfgVersion 24)
    "runEnabled": "true", "runMinutes": str(laufen.DAUER),
    "kurzEnabled": "true",      # Kurz raus: Lücke zwischen zwei Terminen bei gutem Wetter (seit cfgVersion 37)
    "umschwungEnabled": "true",  # Wetterumschwung-Karte eine Stunde vorher (seit cfgVersion 38)
    "tripDry": "true",          # Trocken ankommen: Radar + Anfahrt, früher losgehen (seit cfgVersion 40)
    "trainGift": "true",        # Geschenkte Minuten: bei sicherer Zugverspätung später losgehen (seit cfgVersion 41)
    "trainLogEnabled": "true",  # Zugbilanz: Strecke den ganzen Tag mitschreiben, auch ohne festen Zug (seit cfgVersion 42)
    "trainLogFrom": "Bonn Hbf", "trainLogTo": "Düsseldorf Hbf",
    "verboseLog": "false",       # ausführliches Protokoll der Entscheidungen im Journal (seit cfgVersion 39)
    "iceEnabled": "true",
    "polarEnabled": "true",
    # Warnungen aus NINA, Wochenlast, Laufbuch, Monatsbild (seit cfgVersion 25)
    "ninaEnabled": "true", "ninaArs": nina.DEFAULT_ARS,
    "loadEnabled": "true",
    "runLogEnabled": "true", "runFile": laufbilanz.DEFAULT_PATH,
    "monthEnabled": "true", "monthFrom": "06:00", "monthTo": "10:00",
    # Sonntagscomic: xkcd statt der leeren Terminliste (seit cfgVersion 26)
    "comicEnabled": "true",
    "fbEnabled": "true",  # seit 1.47: Feierabend-Zeile unter „Heute“ und Sessel-Katze
    # Klimaeinordnung (Kurve, Karte) und Wetter-Meilensteine (seit cfgVersion 27)
    "climCurve": "true", "climCard": "true", "mileEnabled": "true",
    # Schnee-Radar: Karte, Schneekappen im Nachtbild, Schnee in der Wochenvorschau (seit cfgVersion 28)
    "snowCard": "true", "snowNight": "true", "snowWeek": "true",
    # Lebende Stadt im Nachtbild (seit cfgVersion 29)
    "liveCity": "true",
}
# Ab welcher cfgVersion es einen Schlüssel gibt. Ist die gespeicherte Version älter, gilt für
# Checkboxen der Standardwert statt "fehlt = aus" (sonst wären neue Funktionen stumm aus).
SINCE_VERSION = {k: 2 for k in DEFAULTS if k.startswith("train") or k == "quietMinutes"}
SINCE_VERSION.update({k: 3 for k in DEFAULTS if k.startswith("news")})
SINCE_VERSION.update({k: 4 for k in DEFAULTS if k.startswith("laundry")})
SINCE_VERSION.update({k: 5 for k in DEFAULTS if k.startswith(("night", "week"))})
SINCE_VERSION["nightArt"] = 6
SINCE_VERSION.update({"trainTarget": 7, "trainAlerts": 7})
SINCE_VERSION.update({k: 8 for k in DEFAULTS if k.startswith("trip")})
SINCE_VERSION.update({k: 9 for k in DEFAULTS if k.startswith("fest")})
SINCE_VERSION.update({"radarEnabled": 10, "newsFrEnabled": 10, "newsFrUrl": 10})
SINCE_VERSION.update({k: 11 for k in DEFAULTS if k.startswith("air")})
SINCE_VERSION["trainRoute"] = 12
SINCE_VERSION.update({k: 13 for k in DEFAULTS if k.startswith("cat")})
SINCE_VERSION["catNight"] = 14
SINCE_VERSION.update({k: 15 for k in DEFAULTS if k.startswith("pollen")})
SINCE_VERSION["meteorEnabled"] = 16
SINCE_VERSION["eclipseEnabled"] = 17
SINCE_VERSION["planetEnabled"] = 18
SINCE_VERSION.update({"urlaubEnabled": 19, "wahlEnabled": 19, "issEnabled": 19})
SINCE_VERSION["liveEnabled"] = 20
SINCE_VERSION.update({"pegelEnabled": 21, "piEnabled": 21})
SINCE_VERSION.update({"freeEnabled": 22, "adventEnabled": 22})
SINCE_VERSION["zielEnabled"] = 23
SINCE_VERSION.update({"runEnabled": 24, "iceEnabled": 24, "polarEnabled": 24})
SINCE_VERSION.update({"ninaEnabled": 25, "loadEnabled": 25, "runLogEnabled": 25, "monthEnabled": 25})
SINCE_VERSION["comicEnabled"] = 26
SINCE_VERSION.update({"climCurve": 27, "climCard": 27, "mileEnabled": 27})
SINCE_VERSION.update({"snowCard": 28, "snowNight": 28, "snowWeek": 28})
SINCE_VERSION.update({"liveCity": 29})
SINCE_VERSION["fbEnabled"] = 30
SINCE_VERSION["grussEnabled"] = 31
SINCE_VERSION["fotoEnabled"] = 32
SINCE_VERSION["trainPlanB"] = 34
SINCE_VERSION["trainPlanBQr"] = 35
SINCE_VERSION["trainClosure"] = 36
SINCE_VERSION["kurzEnabled"] = 37
SINCE_VERSION["umschwungEnabled"] = 38
SINCE_VERSION["tripDry"] = 40
SINCE_VERSION["trainGift"] = 41
SINCE_VERSION["trainLogEnabled"] = 42
SINCE_VERSION["reiseEnabled"] = 33
CFG_VERSION = 42  # muss zu cfgVersion in settings.html passen (dev/test_settings.py prüft das)
WEEK_DAY = 6  # Wochenvorschau sonntags

# Das Nachtbild wird einmal gezeichnet und bis zum Ende der Nacht wiederverwendet
_NIGHT_CACHE = {}

# Außerhalb des Zug-Zeitfensters wird ein fertiges Bild wiederverwendet (siehe generate_image)
_IMAGE_CACHE = {}
# Zuletzt gute Daten (seit 1.83): fallen Wetter UND Kalender aus (Router weg, Internet weg), zeichnet das Dashboard damit weiter
# und sagt im Kopf, seit wann keine Verbindung besteht und von wann die Daten sind. Nur im Speicher.
_LAST_GOOD = {}
STALE_MAX = timedelta(hours=12)  # ältere Daten zeigt das Dashboard nicht mehr (dann wie bisher: kein Bild)


def usable_weather(item, focus, days, now):
    """Taugt das zuletzt gute Wetter als Ersatz? (seit 1.91) Es muss jung genug sein und für denselben Fokustag und
    mindestens so viele Tage geholt worden sein: Ein Wetter von gestern Abend („morgen“) oder aus der normalen Ansicht
    (2 Tage) ist für die Wochenvorschau (8 Tage) bzw. nach dem Tageswechsel falsch."""
    return bool(item) and now - item[0] <= STALE_MAX and item[2] == focus and item[3] >= days
EDGE_TOLERANCE = timedelta(minutes=1)


def cycle_seconds(device_config):
    """InkyPis Playlist-Takt in Sekunden (Einstellungen → Plugin Cycle Interval), sonst None."""
    try:
        value = int(device_config.get_config("plugin_cycle_interval_seconds", default=None))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def cache_fresh(now, quiet_until, edge, takt):
    """Darf das gemerkte Bild jetzt noch einmal ausgeliefert werden?

    edge: nächste Fenstergrenze (Nachrichten, Zug, Wäsche …). Ab da muss ein neues Bild her;
    1 Minute Toleranz, damit ein Aufruf knapp davor nicht bis zum nächsten Takt wartet.
    quiet_until: Ende von „Sonst alle … min“. InkyPi fragt nur im eigenen Takt; neu gezeichnet
    wird beim Aufruf, der am nächsten an quiet_until liegt (ab einem halben Takt davor). So wird
    aus 5-min-Takt + 15 min Ruhe alle 15 min, und ein Takt von 15 oder 20 min bleibt, wie er ist
    (der Fehler aus 1.3 – 15-min-Takt wurde zu 30 min – kann nicht wiederkommen).
    """
    if edge and now >= edge - EDGE_TOLERANCE:
        return False
    slack = max(EDGE_TOLERANCE, timedelta(seconds=takt / 2)) if takt else EDGE_TOLERANCE
    return now < quiet_until - slack
SENSITIVITY_LABEL = {"normal": "normal", "empfindlich": "kälteempfindlich", "sehr": "sehr kälteempfindlich"}
GRAPH_START, GRAPH_END = 6, 24  # Tageskurve von 6 bis 24 Uhr
UV_MIN_SHOWN = 3  # UV-Kachel erst ab „mittel“ (Sonnenschutz empfohlen), seit 1.36
# Regenstärke in mm pro Stunde. Bewusst alltagsnah gewählt; die offizielle DWD-Einteilung
# (leicht < 2,5, mäßig bis 10, stark > 10 mm/Std.) würde fast jeden Regen "leicht" nennen.
RAIN_LEVELS = [(1.0, "leicht"), (4.0, "maessig"), (float("inf"), "stark")]
RAIN_SCALE = 4.0  # mm/Std.: ab hier ist der Balken voll hoch (feste Skala, Tage bleiben vergleichbar)

# UV-Gefahrenindex des DWD: tägliche Höchstwerte für ausgewählte Orte (heute, morgen, übermorgen)
UVI_URL = "https://opendata.dwd.de/climate_environment/health/alerts/uvi.json"
# Zwischenspeicher für Wetterabrufe (seit 1.75); Wetter-Seite und Hauptbild teilen sich ihn (siehe load_weather)
WETTER_CACHE = {"/weather": timedelta(minutes=15), "/current_weather": timedelta(minutes=15),
                "/alerts": timedelta(minutes=5)}
UV_CACHE = timedelta(minutes=15)
_UV_CACHE = {}   # {"at": datetime, "entries": [...]}


def clear_wetter_cache():
    """Leert den UV-Speicher (Tests schalten zwischen Szenarien um)."""
    _UV_CACHE.clear()
# Stufen nach WHO/Bundesamt für Strahlenschutz: (bis einschließlich, Bezeichnung, Farbe, Schrift)
UV_STUFEN = [
    (2, "niedrig", "#2E9E3F", "#FFFFFF"),
    (5, "mittel", "#FFC400", "#000000"),
    (7, "hoch", "#FF8C00", "#000000"),
    (10, "sehr hoch", "#E3001B", "#FFFFFF"),
    (99, "extrem", "#8B0A50", "#FFFFFF"),
]
MIN_WEAR_HOURS = 4


def hm(dt):
    return f"{dt.hour}:{dt.minute:02d}"


class Tagesdashboard(BasePlugin):


    def generate_settings_template(self):
        params = super().generate_settings_template()
        params["style_settings"] = True
        params["api_key"] = {
            "required": True,
            "service": "Nextcloud (App-Passwort)",
            "expected_key": "NEXTCLOUD_APP_PASSWORD",
        }
        # Signierte Updates (seit 1.45): nur anzeigen, was inkypi-update festgehalten hat
        try:
            params["updates"] = freigabe.status(self.config.get("version"))
        except Exception:  # pragma: no cover – die Einstellungsseite darf daran nie scheitern
            logger.exception("Updates: Status nicht lesbar")
            params["updates"] = None
        return params

    def current_time(self, tz):
        """Eigene Methode, damit Tests eine feste Uhrzeit einsetzen können."""
        return datetime.now(tz)

    # Standardwerte, die nur für Bonn stimmen: anderswo gilt „leer = Funktion aus“, nie stillschweigend Bonn
    BONN_ONLY = ("trainStation", "trainLine", "trainTarget", "trainLogFrom", "trainLogTo", "newsBonnUrl", "weiterStops", "liveUrl", "airStation",
                 "ninaArs", "pollenRegion", "newsBonnFilter")

    def _opt(self, settings, key):
        if key in self.BONN_ONLY and not settings.get(key) and not (key == "newsBonnFilter" and key in settings) \
                and not ort.is_bonn(*self.home_position(settings)):
            return ""
        if key in ("newsBonnFilter", "tripStart", "tripPlaces", "trainClosureKnown", "birthdays", "grussCards") and key in settings:  # leer ist erlaubt
            return settings[key]
        if "cfgVersion" in settings and DEFAULTS.get(key) in ("true", "false"):
            saved = int(settings["cfgVersion"]) if str(settings["cfgVersion"]).isdigit() else 1
            if saved < SINCE_VERSION.get(key, 1):
                return settings.get(key) or DEFAULTS[key]
            return settings.get(key, "false")
        return settings.get(key) or DEFAULTS[key]

    @staticmethod
    def _manual_refresh():
        """True, wenn InkyPi gerade „Jetzt aktualisieren“ ausführt (dann nie den Cache nutzen)."""
        frame = sys._getframe(1)
        for _ in range(25):
            if frame is None:
                return False
            obj = frame.f_locals.get("self")
            if obj is not None and type(obj).__name__ == "ManualRefresh":
                return True
            frame = frame.f_back
        return False

    # ==================================================================
    def generate_image(self, settings, device_config):
        jobs = parallel.Aufgaben() if IMPORT_ERROR is None else None  # Abrufe laufen gleichzeitig (seit 1.109)
        try:
            telemetrie.messung_einschalten()  # Antwortzeiten der Datenquellen (seit 1.121)
            tz = self.time_zone(device_config)
            telemetrie.vorher(self.current_time(tz), device_config)
            image = self._generate(settings, device_config, jobs)
            telemetrie.nachher(self.current_time(tz), image, device_config)
            return image
        finally:
            if jobs:
                jobs.ende()

    @staticmethod
    def time_zone(device_config):
        try:
            return ZoneInfo(device_config.get_config("timezone", default="Europe/Berlin") or "Europe/Berlin")
        except Exception:
            return ZoneInfo("Europe/Berlin")

    def _generate(self, settings, device_config, jobs):
        self._night_art_kw = None  # Zutaten der Nachtgrafik für die Lebende Stadt (seit 1.43)
        if freigabe.angefordert(settings):
            # Knopf „Jetzt prüfen und installieren“ (seit 1.45): kein Bild, nur die Meldung für die Weboberfläche
            ok, text = freigabe.starten()
            logger.info(f"Updates: von Hand angestoßen – {text}")
            raise RuntimeError(text)
        if IMPORT_ERROR is not None:
            raise RuntimeError(f"Plugin unvollständig – Ordner lib/ fehlt oder ist beschädigt ({IMPORT_ERROR}).")
        flag = lambda k: self._opt(settings, k) == "true"  # noqa: E731
        protokoll.set_on(flag("verboseLog"))  # ausführliches Protokoll (seit 1.105)

        tz = self.time_zone(device_config)
        now = self.current_time(tz)
        today = now.date()
        hilfsdaten.apt_anstossen(hilfsdaten.apt_pfad(device_config))  # Pi-Updates: dreimal am Tag, im Hintergrund (seit 1.55)

        dimensions = device_config.get_resolution()
        if device_config.get_config("orientation") == "vertical":
            dimensions = dimensions[::-1]

        # ---- Zug: nur im Zeitfenster; sonst Bild wiederverwenden ---------
        # Damit die Zugdaten aktuell sind, läuft das Dashboard im Zeitfenster z. B. alle 5 Minuten.
        # Außerhalb liefert es bis zu quietMinutes lang dasselbe Bild. InkyPi vergleicht die Bilder
        # und lässt das Display dann in Ruhe (kein Flackern, keine unnötigen Abrufe).
        opt = lambda k: self._opt(settings, k)  # noqa: E731
        is_bonn = ort.is_bonn(*self.home_position(settings))
        train_cfg = bahn.read_config(opt, flag, calendar_only=flag("reiseEnabled"))
        train_now = bool(train_cfg) and bahn.in_window(now, train_cfg)
        # Zugfahrten aus dem Kalender (seit 1.79, reise.py): erkannt beim letzten vollen Lauf, hier nur nachgesehen,
        # ob ein Fenster offen ist (der Kalender selbst wird erst nach der Cache-Entscheidung geladen)
        reise_cfg = reise.read_config(opt, flag)
        if reise_cfg is None:
            reise.forget()
        fahrt = reise.active(now) if reise_cfg else None
        train_now = train_now or bool(fahrt)
        protokoll.warum(logger, "Zug: Fenster %s (%s)", "aktiv" if train_now else "nicht aktiv",
                        "Kalenderfahrt" if fahrt else ("fester Zug" if train_cfg else "kein Zug eingerichtet"))
        if train_cfg and not train_now:
            # Stilles Mitschreiben außerhalb des Zugfensters (seit 1.120): eigener Thread, das Bild ändert sich nicht
            try:
                keys = {"client_id": device_config.load_env_key("DB_CLIENT_ID"),
                        "api_key": device_config.load_env_key("DB_API_KEY")}

                def _zug_laden(cfg=train_cfg, keys=keys, now=now):
                    status.sammeln()   # Meldungen dieses Threads gehören keiner Runde (Statusanzeige bleibt wie sie ist)
                    return bahn.load(cfg, now, tz, **keys)

                zugbilanz.starten(zugbilanz.path(device_config), train_cfg, bahn.planned_time(train_cfg, now, tz), now,
                                  _zug_laden)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.info("Zugbilanz: Hintergrundlauf nicht gestartet")
        # Strecke zum Mitschreiben: der feste Zug, sonst (seit 1.123) die Strecke aus den Einstellungen – auch
        # für alle, die nur Kalenderfahrten nutzen
        log_cfg = train_cfg if (train_cfg and train_cfg.get("station") and train_cfg.get("target")) else None
        if log_cfg is None and flag("trainLogEnabled"):
            log_from, log_to = (opt("trainLogFrom") or "").strip(), (opt("trainLogTo") or "").strip()
            if log_from and log_to:
                log_cfg = {"station": log_from, "target": log_to, "cat": "", "num": ""}
        if log_cfg:
            # Alle Züge Richtung Ausstieg den ganzen Tag mitschreiben, mit Ursachen (seit 1.120)
            try:
                keys2 = {"client_id": device_config.load_env_key("DB_CLIENT_ID"),
                         "api_key": device_config.load_env_key("DB_API_KEY")}

                def _tag_laden(cfg=log_cfg, keys=keys2, now=now):
                    status.sammeln()
                    return streckenlage.collect(requests.Session(), cfg, now + timedelta(minutes=45), now, tz, **keys)

                zugbilanz.tag_starten(zugbilanz.line_path(device_config), now, _tag_laden)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.info("Zugbilanz: Tageslauf nicht gestartet")
        news_cfg = nachrichten.read_config(opt, flag, bahn.parse_hhmm, state=self.home_state(settings), bonn=is_bonn)
        news_now = bool(news_cfg) and nachrichten.in_window(now, news_cfg)
        laundry_win = None
        if flag("laundryEnabled"):
            lf, lt = bahn.parse_hhmm(opt("laundryFrom")), bahn.parse_hhmm(opt("laundryTo"))
            laundry_win = (lf, lt) if lf and lt else None
        # ---- Ansicht: Nacht > Wochenvorschau > normal ---------------------
        def window(prefix):
            if not flag(f"{prefix}Enabled"):
                return None
            a, b = bahn.parse_hhmm(opt(f"{prefix}From")), bahn.parse_hhmm(opt(f"{prefix}To"))
            return (a, b) if a and b and a != b else None
        night_win, week_win, month_win = window("night"), window("week"), window("month")
        fest_cfg = festtage.read_config(opt, flag)
        fest_now = festtage.view(now, fest_cfg)
        mode = "normal"
        if fest_now:  # Festansicht geht Nachtbild und Wochenvorschau vor
            mode = "fest"
        elif night_win and ansichten.in_window(now, *night_win):
            mode = "night"
        elif month_win and now.day == 1 and ansichten.in_window(now, *month_win):
            mode = "monat"  # Monatsbild (seit 1.38): am Monatsersten, geht der Wochenvorschau vor
        elif week_win and ansichten.in_window(now, *week_win, weekday=WEEK_DAY):
            mode = "week"
        if mode != "normal":
            news_now = train_now = False  # Sonderansichten zeigen weder Nachrichten noch Live-Zug

        # ---- Tasten (seit 1.49): Hilfsbild (Taste D), Wetterseite (Taste B, seit 1.56), ruhiges Bild (Taste C, seit 1.57)
        # und „Jetzt neu zeichnen“ (Taste A) laut Zustandsdatei ----
        tasten_frisch = False
        try:
            seite, tasten_frisch = hilfsbild.pruefen(hilfsbild.state_path(device_config), now, mode == "night")
        except Exception:  # Zusatz: nie das ganze Bild verlieren
            seite = None
            logger.exception("Zustand der Tasten konnte nicht gelesen werden")
        if seite == "hilfe":
            return self.hilfe_image(settings, device_config, now, dimensions, night_win, flag)
        if seite == "protokoll":
            return self.protokoll_image(settings, device_config, now, dimensions, flag)
        if seite == "telemetrie":
            return self.telemetrie_image(settings, device_config, now, dimensions, flag)
        if seite == "wetter":
            try:
                image = self.wetter_image(settings, device_config, now, dimensions, tz, flag)
            except Exception:  # Zusatz: ohne Wetterseite lieber das normale Bild als gar keins
                image = None
                logger.exception("Wetterseite konnte nicht gezeichnet werden")
            if image is not None:
                return image
            tasten_frisch = True  # die Seite ist ausgefallen: das normale Bild frisch zeichnen, nicht aus dem Cache
        if seite == "weiter":
            try:
                image = self.weiter_image(settings, device_config, now, dimensions, tz, flag)
            except Exception:  # Zusatz: ohne Seite „Weiter“ lieber das normale Bild als gar keins
                image = None
                logger.exception("Seite „Weiter“ konnte nicht gezeichnet werden")
            if image is not None:
                return image
            tasten_frisch = True
        if seite == "ruhig":
            try:
                image = self.ruhig_image(settings, device_config, now, dimensions, tz, flag)
            except Exception:  # Zusatz: ohne ruhiges Bild lieber das normale Bild als gar keins
                image = None
                logger.exception("Ruhiges Bild konnte nicht gezeichnet werden")
            if image is not None:
                return image
            tasten_frisch = True
        if tasten_frisch:
            logger.info("Tasten: neu gezeichnet, Bild-Caches übersprungen")
        forced = tasten_frisch or self._manual_refresh()  # „Jetzt aktualisieren“ oder Taste A: nie den Cache nutzen
        if forced:
            _KALENDER_LISTE.clear()  # neue Kalender und Farben sofort zeigen

        # Bild-Cache außerhalb des Zugfensters – auch ohne Zug bzw. ohne gewählten Wochentag: Steht
        # die Playlist noch auf dem schnellen Zug-Takt (5 min), gilt sonst „Sonst alle … min“ nie
        # (Fehler bis 1.31). Verlängern kann der Cache einen langsameren Takt nicht (cache_fresh).
        use_cache = not train_now
        cache_key = json.dumps([settings, list(dimensions)], sort_keys=True, default=str)
        # Warnungen aus NINA (seit 1.38) schon vor den Bild-Caches: Eine neue Warnung soll beim nächsten
        # Takt erscheinen, auch mitten in der Nacht (Nachtbild sonst bis 6 Uhr eingefroren)
        warnings, warn_sig = [], ""
        nina_ars = (nina.read_ars(opt("ninaArs"), nina.DEFAULT_ARS if is_bonn else None)
                    if flag("ninaEnabled") else None)
        if nina_ars:
            try:
                warnings = nina.load(nina_ars, *self.home_position(settings))
                warn_sig = nina.signature(warnings)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Warnungen konnten nicht geladen werden")
        if mode == "night" and flag("nightFreeze") and not forced:
            hit = _NIGHT_CACHE.get(cache_key)
            if hit and hit.get("warn") != warn_sig:
                logger.info("Warnungen haben sich geändert – Nachtbild wird neu gezeichnet")
            elif hit and now < hit["until"]:
                logger.info("Nachtbild von %s wiederverwendet (bis %s)", hit["made"], hit["until"].strftime("%H:%M"))
                return hit["image"].copy()
            elif hit and hit.get("art_kw") and now < hit["end"]:
                # Lebende Stadt (seit 1.43): Daten bleiben die der Nacht, nur die Stadt geht mit der Uhr. Ergibt das
                # dasselbe Bild wie vorher, zeichnet InkyPi nicht neu (gleicher Bild-Hash).
                image = self.redraw_night(hit, now, dimensions, device_config, flag)
                if image is not None:
                    return image
        if use_cache and not forced:
            hit = _IMAGE_CACHE.get(cache_key)
            takt = cycle_seconds(device_config)
            if hit and hit.get("warn") != warn_sig:
                logger.info("Warnungen haben sich geändert – Bild wird neu gezeichnet")
            elif hit and cache_fresh(now, hit["quiet"], hit["edge"], takt):
                logger.info("Zugfenster nicht aktiv – Bild von %s wiederverwendet (Takt %s, neu um %s)",
                            hit["made"], f"{takt // 60} min" if takt else "unbekannt",
                            min(t for t in (hit["quiet"], hit["edge"]) if t).strftime("%H:%M"))
                return hit["image"].copy()

        status.begin()  # ab hier melden die Module, welche Quelle antwortet (Statusanzeige im Kopf)
        switch = self._opt(settings, "switchHour")
        focus = today + timedelta(days=1) if switch.isdigit() and now.hour >= int(switch) else today

        # ---- Abrufe, die von nichts abhängen, sofort gleichzeitig starten (seit 1.109, parallel.py). Ausgewertet
        # werden sie weiter unten an ihrer alten Stelle mit jobs.holen(…); fällt dort die Bedingung weg (etwa das
        # Wetter aus), bleibt das Ergebnis liegen ----
        t_start = time_mod.monotonic()
        days_needed = 8 if mode == "week" else 2
        home = self.home_position(settings)
        pollen_cfg = pollen.read_config(opt, flag, bonn=is_bonn)
        jobs.start("Wetter", self.load_weather, settings, tz, now, focus, flag, days=days_needed, fast=True)
        jobs.start("Kalender", self.load_calendar, settings, device_config, tz, today, flag,
                   min_days=8 if mode == "week" else monat.days_needed(today) if mode == "monat" else 0,
                   history=mode == "week" and flag("loadEnabled"))
        if mode == "normal":
            if news_now:
                jobs.start("Nachrichten", nachrichten.load_feeds, news_cfg)
            if flag("radarEnabled"):
                jobs.start("Radar", radar.fetch, *home, now)
            if pollen_cfg:
                jobs.start("Pollen", pollen.load, pollen_cfg, now)
        elif mode == "night" and flag("nightArt"):
            if flag("pegelEnabled") and is_bonn:
                jobs.start("Pegel", pegel.load, now)
            if flag("polarEnabled"):
                jobs.start("Polarlicht", polarlicht.load_values)

        # ---- Kalender (darf ausfallen, dann nur Wetter) -------------------
        events, calendars, cal_error = [], [], None
        try:
            events, calendars = jobs.holen("Kalender")
            status.ok("Kalender")  # ein einzelner unlesbarer Kalender hat schon fail gemeldet
            _LAST_GOOD["calendar"] = (now, events, calendars)
            _LAST_GOOD.pop("down_since", None)
        except RuntimeError as exc:
            cal_error = str(exc)
            logger.warning("Kalender nicht verfügbar: %s", exc)
            status.fail("Kalender", exc)

        # ---- Wetter (darf ausfallen, dann nur Kalender) ------------------
        weather, wx_error, stale_wx = None, None, None
        try:
            weather = jobs.holen("Wetter")
            status.ok("Wetter")
            _LAST_GOOD["weather"] = (now, weather, focus, days_needed)
            _LAST_GOOD.pop("down_since", None)
        except RuntimeError as exc:
            wx_error = str(exc)
            logger.warning("Wetter nicht verfügbar: %s", exc)
            status.fail("Wetter", exc)
            # Nur das Wetter fehlt (seit 1.91, z. B. Bright Sky gestört): mit den zuletzt guten Daten weiterzeichnen,
            # der Kopf nennt ihre Uhrzeit. Fehlt auch der Kalender, entscheidet der Totalausfall unten.
            old_w = _LAST_GOOD.get("weather")
            if not cal_error and usable_weather(old_w, focus, days_needed, now):
                weather, wx_error = old_w[1], None
                stale_wx = status.since_text(old_w[0], now)
                logger.warning("Wetter: Dienst nicht erreichbar – zeige die Daten von %s", stale_wx)

        offline = None
        if weather is None and cal_error:
            old_w, old_c = _LAST_GOOD.get("weather"), _LAST_GOOD.get("calendar")
            usable = lambda item: bool(item) and now - item[0] <= STALE_MAX  # noqa: E731
            old_w_ok = usable_weather(old_w, focus, days_needed, now)  # seit 1.91 auch Fokustag und Tageszahl
            if old_w_ok or usable(old_c):
                # Totalausfall: mit den zuletzt guten Daten weiterzeichnen (seit 1.83), der Kopf sagt es
                since = _LAST_GOOD.setdefault("down_since", now)
                if old_w_ok:
                    weather, wx_error = old_w[1], None
                if usable(old_c):
                    events, calendars, cal_error = old_c[1], old_c[2], None
                newest = max(item[0] for item, ok in ((old_w, old_w_ok), (old_c, usable(old_c))) if ok)
                offline = {"since": status.since_text(since, now), "data": status.since_text(newest, now)}
                logger.warning("Keine Verbindung seit %s – Daten von %s", offline["since"], offline["data"])
            else:
                status.commit(now)  # Ausfall trotzdem mitzählen, auch wenn es kein Bild gibt
                self.pi_record(now, device_config, flag("piEnabled"))
                raise RuntimeError(f"Weder Wetter noch Kalender verfügbar. Wetter: {wx_error} Kalender: {cal_error}")

        use_colors = flag("useColors")
        for ev in events:
            ev["color"] = ev["cal_color"] if use_colors else "#000000"
            ev["fg"] = nc.contrast_color(ev["color"])

        records = weather["records"] if weather else []

        # ---- Urlaubsbild: läuft ein mehrtägiger Urlaub, ersetzt die Abfahrtstafel das Dashboard ----
        vacation = None
        vacation_wait = []
        if flag("urlaubEnabled") and events and mode in ("normal", "night", "week"):
            vacation = urlaub.find(events, today, urlaub.keywords(settings.get("urlaubWords")),
                                   urlaub.read_min_days(settings.get("urlaubMinDays")))
            if vacation and reise_cfg:
                # Liegt am Urlaubstag noch eine Zugfahrt aus dem Kalender vor uns, bleibt das normale Bild (mit
                # der Zugkarte); das Urlaubsbild kommt erst nach der Abfahrt (seit 1.108)
                vacation_wait = reise.departures_after(events, today, now)
                if vacation_wait:
                    logger.info("Urlaub erkannt: %s – Urlaubsbild wartet auf die Abfahrt um %s",
                                vacation["dest"], reise.hm(vacation_wait[0]))
                    vacation = None
            if vacation:
                logger.info("Urlaub erkannt: %s bis %s", vacation["dest"], vacation["last"])
                mode = "urlaub"
                news_now = train_now = False

        # ---- Zugfahrten aus dem Kalender: erkennen, Fenster berechnen; bei offenem Fenster die Zugkarte zeigen ----
        if reise_cfg and not cal_error:  # ohne Kalender nichts überschreiben: die gemerkten Fahrten bleiben
            try:
                reise.update(events, now, tz, self.home_position(settings), reise_cfg)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Zugfahrten konnten nicht gelesen werden")
            fahrt = reise.active(now)
            if fahrt and mode == "normal":
                train_now = True

        # ---- Zweite Runde (seit 1.109): Abrufe, die Termine, Wetter oder die Kalenderfahrt brauchen. Erst nach
        # reise.update, weil beide die Ortssuche der Anfahrt nutzen ----
        trip_cfg = anfahrt.read_config(opt, flag, *home)
        air_cfg = luft.read_config(opt, flag, *home)
        db_keys = {"client_id": device_config.load_env_key("DB_CLIENT_ID"),
                   "api_key": device_config.load_env_key("DB_API_KEY")} if train_now else {}
        train_run = (reise.bahn_config(fahrt, reise_cfg) if fahrt else train_cfg) if train_now else None
        if trip_cfg and mode == "normal" and records and events:
            jobs.start("Anfahrt", anfahrt.plan, events, records, now, tz, trip_cfg)
        if air_cfg and mode == "normal":
            jobs.start("Luft", luft.load, air_cfg, now, records)
        if flag("trainClosure") and mode in ("normal", "night") and (train_cfg or reise_cfg):
            jobs.start("Sperrung", sperrung.find, now, tz, train_cfg,
                       (lambda day: reise.first_on(events, day)) if reise_cfg else None,
                       reise_cfg, known=opt("trainClosureKnown"))
        if train_now:
            jobs.start("Zug", bahn.load, train_run, now, tz, **db_keys)
            planned = bahn.planned_time(train_run, now, tz)
            if planb.read_config(flag) and train_run.get("station") and train_run.get("target") and now < planned:
                # Nach der planmäßigen Abfahrt ist der Zug meist weg; dann entscheidet erst sein Status, ob die Lage zählt
                jobs.start("Streckenlage", streckenlage.collect, requests.Session(), train_run, planned, now, tz, **db_keys)

        # ---- Anfahrt: Rad oder ÖPNV, wann los? (nur in der normalen Ansicht) ----
        trips = {"by_event": {}, "card": None, "edges": []}
        if jobs.gestartet("Anfahrt"):
            try:
                trips = jobs.holen("Anfahrt")
            except Exception:  # Anfahrt ist Zusatz: nie das ganze Bild verlieren
                logger.exception("Anfahrt konnte nicht berechnet werden")

        # ---- Regenradar: Regen in den nächsten zwei Stunden (nur normale Ansicht) ----
        nowcast, frames = None, None
        if flag("radarEnabled") and mode == "normal" and records:
            try:
                frames = jobs.holen("Radar")
                nowcast = radar.summary(frames, now, word=self.precip_word(records, now))
            except Exception as exc:  # Radar ist Zusatz: nie das ganze Bild verlieren
                logger.warning("Regenradar nicht verfügbar: %s", exc)

        # ---- Trocken ankommen: Radar + Anfahrt – früher losgehen, dann bleibt der Weg trocken (seit 1.113) ----
        if trips.get("card") and trips.get("first") and frames and flag("tripDry"):
            try:
                dry = trocken.hint(trips["first"], trips["first"]["mode"], trocken.wet_spans(frames, now), now)
                if dry:
                    trips["card"]["dry"] = dict(zip(("go", "how", "sub"), trocken.texts(dry)), was=trocken.hm(dry["was"]))
                    trips["by_event"][id(trips["first"]["ev"])] = f"Los {trocken.hm(dry['go'])} · {dry['how']}"  # gleiche Zeit am Termin
                    trips["edges"] = list(trips.get("edges") or []) + [dry["go"]]  # danach ist der Hinweis überholt
                    logger.info("Trocken ankommen: %d min früher (%s statt %s, %d min im Regen), %s", dry["shift"],
                                trocken.hm(dry["go"]), trocken.hm(dry["was"]), dry["wet"], dry["how"])
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Trocken ankommen nicht berechnet")

        # ---- Luftqualität: Karte nur, wenn die Luft mäßig oder schlechter ist (nur normale Ansicht) ----
        air = None
        if air_cfg and mode == "normal":
            try:
                air = jobs.holen("Luft")
            except Exception as exc:  # Luft ist Zusatz: nie das ganze Bild verlieren
                logger.warning("Luftqualität nicht verfügbar: %s", exc)

        # ---- Pollenflug: zusätzliche Wetter-Kachel, nur wenn eine ausgewählte Art die Schwelle erreicht ----
        if pollen_cfg and mode == "normal" and weather:
            try:
                pollen_data = jobs.holen("Pollen")
                if pollen_data:
                    weather["tiles"] = weather["tiles"] + [self.pollen_tile(pollen_data)]
            except Exception as exc:  # Pollen ist Zusatz: nie das ganze Bild verlieren
                logger.warning("Pollenflug nicht verfügbar: %s", exc)

        params = {
            "date_str": f"{WOCHENTAGE[today.weekday()]}, {today.day}. {MONATE[today.month - 1]}",
            "kw": today.isocalendar()[1],
            "updated": now.strftime("%H:%M"),
            "place": (settings.get("customTitle") or "").strip() or (weather or {}).get("place", ""),
            "weather": weather,
            "wx_error": wx_error,
            "cal_error": cal_error,
            "wear": None,
            "graph": None,
            "calendar": self.calendar_days(events, tz, now, today, settings, flag, records, trips["by_event"]),
            "trip": trips["card"],
            "nowcast": nowcast,
            "air": air,
            "greetings": [dict(g, icon=festtage.icon(g["kind"])) for g in festtage.greetings(today, fest_cfg)],
            "show_location": flag("showLocation"),
            "use_colors": use_colors,
            "plugin_settings": settings,
            "cat": None,
        }
        if weather:
            if flag("showGraph"):
                params["graph"] = self.day_graph(records, focus, now, tz, weather["sun_cache"])
                params["flake_svg"] = FLAKE_SVG
            if flag("showWear"):
                params["wear"] = self.wear(records, events, focus, now, tz, self._opt(settings, "sensitivity"),
                                           uv=weather.get("uv"))

        # ---- Wetter am Zielort (seit 1.30): Termine heute und morgen, die mindestens 30 km entfernt
        # liegen, bekommen eine Zeile mit dem Wetter dort (Variante A „am Termin“) ----
        if flag("zielEnabled") and mode == "normal" and records and params["calendar"]:
            try:
                away = zielort.find(params["calendar"], self.home_position(settings), tz, now,
                                    today + timedelta(days=1), weather["dwd_plugin"], dwd, icons, dwd.parse_ts,
                                    places=anfahrt.parse_places(opt("tripPlaces")))
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                away = []
                logger.exception("Zielort konnte nicht bestimmt werden")
            for it in away:
                zielort.annotate(it)
        # ---- Glätte-Hinweis und Lauf-Fenster (seit 1.37, nur normale Ansicht) ----
        if mode == "normal" and records and weather:
            ice = None
            if flag("iceEnabled"):
                try:
                    ice = glaette.check(records, now, focus, alert=weather.get("alert"))
                except Exception:  # Zusatz: nie das ganze Bild verlieren
                    logger.exception("Glätte konnte nicht geschätzt werden")
                if ice:
                    if focus != today:
                        ice["text"] = "Morgen g" + ice["text"][1:]
                    params["ice"] = ice
                    params["ice_icon"] = ICE_ICON.format(cls="lw-svg")
                    logger.info("Glätte: %s (%s)", ice["text"], ice["reason"])
            if flag("runEnabled"):
                mins = opt("runMinutes")
                try:
                    run = laufen.find(records, events, now, focus, weather["sun_cache"](focus),
                                      minutes=int(mins) if mins.isdigit() else laufen.DAUER,
                                      icy_until=ice["until"] if ice else None)
                except Exception:  # Zusatz: nie das ganze Bild verlieren
                    run = None
                    logger.exception("Lauf-Fenster konnte nicht bestimmt werden")
                if run:
                    if focus != today:
                        run["text"] = "Morgen l" + run["text"][1:]
                    params["run"] = run
                    params["run_icon"] = RUN_ICON.format(cls="lw-svg")
                    logger.info("Laufen: %s", run["full"])
            if flag("kurzEnabled"):  # Kurz raus (seit 1.95, Variante A): Lücke zwischen zwei Terminen, trocken und hell
                try:
                    pause = kurzraus.find(records, events, now, focus, weather["sun_cache"](focus),
                                          icy_until=ice["until"] if ice else None, run=params.get("run"))
                except Exception:  # Zusatz: nie das ganze Bild verlieren
                    pause = None
                    logger.exception("Kurz raus konnte nicht bestimmt werden")
                if pause:
                    if focus != today:
                        pause["text"] = "Morgen k" + pause["text"][1:]
                    params["pause"] = pause
                    params["pause_icon"] = KURZ_ICON.format(cls="lw-svg")
                    logger.info("Kurz raus: %s", pause["full"])
        # ---- Wetterumschwung (seit 1.100, Variante A): Karte nur ab etwa einer Stunde vorher und solange er läuft ----
        swing = None
        if mode == "normal" and records and weather and flag("umschwungEnabled"):
            try:
                swing = umschwung.find(records, now)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Umschwung konnte nicht bestimmt werden")
            if swing and swing["visible"]:
                params["swing"] = swing
                params["swing_icon"] = UMSCHWUNG_ICON.format(cls="lw-svg")
                logger.info("Umschwung: %s · %s", swing["text"], swing["sub"])
        # ---- Fotowetter (seit 1.78): eine Karte, wenn sich die Kamera lohnt (nur normale Ansicht) ----
        if mode == "normal" and records and weather and flag("fotoEnabled"):
            try:
                shot = foto.find(records, now, focus, weather["sun_cache"](focus),
                                 reif=lambda r: glaette.reason_at(records, r) == "Reif")
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                shot = None
                logger.exception("Fotowetter konnte nicht bestimmt werden")
            if shot:
                params["foto"] = shot
                params["foto_icon"] = FOTO_ICON.format(cls="lw-svg")
                logger.info("Foto: %s · %s", shot["top"], shot["sub"])
        # ---- Schnee-Radar (seit 1.42, Leons Wahl „A und D für den Alltag, C für die Wochenvorschau“). Ob und wann
        # es schneit, sagt Bright Sky; Menge, Schneefallgrenze und Schneehöhe kommen von Open-Meteo (DWD ICON).
        # Abgefragt wird nur, wenn es etwas zu sagen geben kann, und vor commit, damit ein Ausfall zählt ----
        snow_data = None
        if records and weather and (
                (mode == "normal" and flag("snowCard") and schnee.snow_soon(records, now, focus))
                or (mode == "night" and flag("nightArt") and flag("snowNight") and schnee.in_season(today)
                    and schnee.was_cold(records, now))
                or (mode == "week" and flag("snowWeek") and schnee.in_season(today))):
            try:
                snow_data = schnee.load(*self.home_position(settings), tz,
                                        home_name=self.home_label(weather),
                                        umland=ort.snow_places(*self.home_position(settings)),
                                        valley="ins Rheintal" if is_bonn else "")
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Schneedaten konnten nicht geladen werden")
        if mode == "normal" and records and flag("snowCard"):
            try:
                snow = schnee.card(records, snow_data, now)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                snow = None
                logger.exception("Schnee-Karte konnte nicht erzeugt werden")
            if snow:
                if nowcast or news_now:  # Radar zeigt die nächsten zwei Stunden genauer; morgens gehört der Platz den Schlagzeilen
                    snow["strip"] = None
                params["snow"], params["snow_icon"] = snow, SNOW_ICON.format(cls="lw-svg")
                logger.info("Schnee: %s · %s%s", snow["top"], snow["sub"], f" · {snow['badge']}" if snow["badge"] else "")
        # ---- Klimaeinordnung und Wetter-Meilensteine (seit 1.41, Leons Wahl „B + C“; Meilensteine als Zeile
        # unter der Temperatur und in der Himmelszeile des Nachtbilds). Vor commit, damit Ausfälle zählen ----
        clim = None
        if (records and weather and mode in ("normal", "night")
                and (flag("climCurve") or flag("climCard") or flag("mileEnabled"))):
            try:
                lat, lon = self.home_position(settings)
                clim = klima.ensure(lat, lon, now, klima.state_path(device_config), height=weather.get("height"))
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Klimadaten konnten nicht geladen werden")
        if clim and mode == "normal":
            try:
                self.climate_params(params, clim, records, focus, today, now, tz, weather, flag)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Klimaeinordnung konnte nicht bestimmt werden")
        if snow_data and (params.get("graph") or {}).get("snow_window"):  # nach der Klimakurve (die baut die Kurve neu): „Schnee 17–23 Uhr · 5–7 cm“ statt mm
            a, b = params["graph"]["snow_window"]
            rt = schnee.range_text(schnee.snowfall(schnee.home_hours(snow_data), a, b))
            if rt:
                params["graph"]["rain_summary"] = params["graph"]["rain_summary"].split(" · ")[0] + " · " + rt
        if laundry_win and records and waesche.in_window(now, *laundry_win):
            params["laundry"] = waesche.check(records, now, covered=flag("laundryCovered"))
        if news_now:
            news_cfg["local"] = self.home_label(weather)
            params["news"] = nachrichten.load(news_cfg, now, feeds=jobs.holen("Nachrichten"))
            params["news_sources"] = list(dict.fromkeys(it["source"] for g in params["news"] for it in g["items"]))
        # ---- Sperrung auf dem Weg des nächsten Zuges (seit 1.93, sperrung.py): ab 18 Uhr am Vorabend Plan B mit
        # Aufbruchzeit, im Nachtbild ein Hinweis; feste Pendelzüge und Kalenderzüge werden gleich behandelt ----
        closure_hit = None
        if jobs.gestartet("Sperrung"):
            closure_hit = jobs.holen("Sperrung")
        if train_now:
            params["train"] = jobs.holen("Zug")
            zugbilanz.record(zugbilanz.path(device_config), train_run, bahn.planned_time(train_run, now, tz), now,
                             params["train"], closure=bool(closure_hit))   # stilles Mitschreiben (seit 1.112)
            try:   # Erfahrungswert (seit 1.114): nur bei Auffälligkeit, sonst bleibt die Karte wie sie war
                params["train"]["bilanz"] = zugbilanz.note(zugbilanz.stats(
                    zugbilanz.path(device_config), train_run, bahn.planned_time(train_run, now, tz), now.date()))
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.info("Zugbilanz: Auswertung fehlgeschlagen")
            closure_card = (self.closure_plan(closure_hit, now, tz, params["train"], settings, flag, device_config)
                            if closure_hit and mode == "normal" else None)
            if closure_card:
                params["planb"] = closure_card
            elif planb.read_config(flag) and params["train"].get("state") not in ("unknown", "gone"):
                # Plan B (seit 1.83); die Streckenlage (seit 1.84) wertet OpenBoards/IRIS für alle Züge der Strecke aus
                plan_cfg = train_run
                lage = streckenlage.load(requests.Session(), plan_cfg, bahn.planned_time(plan_cfg, now, tz), now, tz,
                                         params["train"], **db_keys,
                                         collected=(lambda: jobs.holen("Streckenlage"))
                                         if jobs.gestartet("Streckenlage") else None,
                                         observe=lambda o: zugbilanz.record_line(zugbilanz.line_path(device_config),
                                                                                 o, now))
                streckenlage.log_record(streckenlage.log_path(device_config), plan_cfg,
                                        bahn.planned_time(plan_cfg, now, tz), now, tz, lage, params["train"])
                params["planb"] = planb.build(params["train"], plan_cfg, now, tz, self.home_position(settings),
                                              lage=lage, qr=planb.read_qr(flag), recover=planb.read_recover(opt),
                                              **db_keys,
                                              verlauf=planb.verlauf_path(device_config))
                if params["planb"] and params["planb"].get("note"):
                    # Stufe „Vorwarnung“ oder „Zug nehmen“ (seit 1.102): kleine Notiz neben der Zugkarte, keine Plan-B-Karte
                    params["planb_note"] = params["planb"]["note"]
                    params["planb"] = None
        elif closure_hit and mode == "normal":
            # Vorabend oder früher Morgen, noch kein Zugfenster: nur die Karte zur Sperrung
            params["planb"] = self.closure_plan(closure_hit, now, tz, None, settings, flag, device_config)
        # ---- Geschenkte Minuten (seit 1.115): sichere Verspätung schiebt auch die Zeit zum Losgehen nach hinten ----
        if train_now and mode == "normal" and flag("trainGift") and params.get("train") and not params.get("planb"):
            try:
                tr = params["train"]
                if tr.get("state") == "late" and int(tr.get("delay") or 0) >= geschenkt.MIN_DELAY:
                    planned_dep = bahn.planned_time(train_run, now, tz)
                    if fahrt:   # Kalenderfahrt: der Weg zum Abfahrtsbahnhof steht schon fürs Zugfenster fest
                        walk, buf, how = fahrt.get("walk"), reise_cfg["buffer"], ""
                    else:       # fester Pendelzug: im Regelfall mit dem Rad zum Bahnhof
                        got = geschenkt.to_station(train_run.get("station"), self.home_position(settings), planned_dep,
                                                   tz, now, records, anfahrt._int(opt("tripRainProb"), 30))
                        walk, buf, how = (got[0] if got else None), geschenkt.BUFFER_MIN, (got[1] if got else "Rad")
                    gift = geschenkt.hint(tr, planned_dep, walk, now, buf, how)
                    if gift:
                        tr["gift"] = geschenkt.text(gift)
                        logger.info("Geschenkte Minuten: %d min (Los %s statt %s, Verspätung +%d, %s)", gift["gift"],
                                    geschenkt.hm(gift["go"]), geschenkt.hm(gift["was"]), tr["delay"], how or "Kalenderfahrt")
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Geschenkte Minuten nicht berechnet")
        # ---- Sperrung vorbei (seit 1.100): gemerkte Sperrung, grüne Karte am ersten Pendeltag danach ----
        if flag("trainClosure") and mode == "normal":
            try:
                spath = sperrung.state_path(device_config)
                if closure_hit:
                    sperrung.remember(spath, closure_hit)
                done = sperrung.over(spath, now, train_cfg["days"] if train_cfg else None)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                done = None
                logger.exception("Sperrung vorbei konnte nicht bestimmt werden")
            if done:
                params["closure_over_res"] = done
                if done["visible"] and not params.get("planb"):
                    params["closure_over"] = done
                    params["closure_over_icon"] = OFFEN_ICON.format(cls="lw-svg")
                    logger.info("Sperrung vorbei: %s", done["title"])
        # ---- Rhein auf echtem Pegel (seit 1.28, nur Nachtbild mit Silhouette); vor commit, damit ein
        # Ausfall des Pegels gezählt wird. Ohne Daten bleibt der Rhein wie bisher ----
        river_info = None
        if mode == "night" and flag("nightArt") and flag("pegelEnabled") and is_bonn:
            try:
                river_info = jobs.holen("Pegel")
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Pegel konnte nicht geladen werden")
        # ---- Polarlicht (seit 1.37, nur Nachtbild mit Silhouette): Kp-Vorhersage der NOAA, vor commit ----
        polar_values = None
        if mode == "night" and flag("nightArt") and flag("polarEnabled"):
            try:
                polar_values = jobs.holen("Polarlicht")
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Polarlicht konnte nicht geladen werden")
        # ---- Warnungen aus NINA (seit 1.38, Leons Wahl „B Band“): Band unter dem Kopf in der normalen
        # Ansicht, im Nachtbild, in der Wochenvorschau und im Monatsbild; geladen schon vor den Bild-Caches ----
        warn = None
        if nina_ars:
            nina.report_status(nina_ars)
            if warnings and mode in ("normal", "night", "week", "monat"):
                w0 = warnings[0]
                warn = {"first": dict(w0, since_text=nina.since_text(w0, tz)), "more": len(warnings) - 1,
                        "icon": NINA_ICON.format(cls="lw-svg")}
                logger.info("Warnungen: %s%s (%s, %s)", w0["title"], f" und {len(warnings) - 1} weitere"
                            if len(warnings) > 1 else "", w0["provider"], w0["severity"])
        # ---- Sonntagscomic (seit 1.40, Leons Wahl „Variante C“): sonntags ohne weitere Termine steht der
        # neueste passende xkcd in der Terminspalte, links bleibt das Wetter. Nicht im Nachrichtenfenster
        # (dann gehört die Spalte den Schlagzeilen). Vor commit, damit ein Ausfall von xkcd gezählt wird ----
        if (mode == "normal" and flag("comicEnabled") and today.weekday() == xkcd.WEEKDAY and not news_now
                and not cal_error and xkcd.free_today((params.get("calendar") or [None])[0], now)):
            try:
                params["comics"] = xkcd.load(dimensions)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Sonntagscomic konnte nicht geladen werden")
            if params.get("comics"):
                params["comic_next"] = xkcd.next_event(params["calendar"])
        # ---- Statusanzeige: alle Abrufe dieser Runde sind gelaufen ----
        status.commit(now)
        self.pi_record(now, device_config, flag("piEnabled"))
        params["status"] = status.report(now, first="Wetter" if stale_wx else None) if mode == "normal" else []
        if offline:  # ein Hinweis statt „● Wetter ● Kalender“: die Ursache ist dieselbe
            params["status"] = [{"name": "Keine Verbindung", "since": offline["since"], "long": True,
                                 "what": f" · Daten von\u00a0{offline['data']}"}]
            params["offline_text"] = f"Keine Verbindung seit {offline['since']} · Daten von {offline['data']}"
        if stale_wx and not offline:  # nur das Wetter ist alt: „● Wetter seit 7:36 · Daten von 7:05“ (seit 1.91)
            params["stale_weather"] = stale_wx
            for entry in params["status"]:
                if entry["name"] == "Wetter":
                    entry.update(long=True, what=f" · Daten von\u00a0{stale_wx}")
        if params["status"]:
            logger.info("Status im Kopf: %s", ", ".join(
                f"{s['name']} seit {s['since']}" + (" (lang)" if s["long"] else "") for s in params["status"]))
        params["orientation"] = "portrait" if dimensions[1] > dimensions[0] else "landscape"
        params["warn"] = warn
        # ---- Adventskranz (seit 1.29): 1. Advent bis Heiligabend, Kopf der normalen Ansicht und der
        # Wochenvorschau; jede Adventswoche brennt eine Kerze mehr. Keine Einstellung ----
        candles = advent.candles(today) if mode in ("normal", "week") and flag("adventEnabled") else 0
        if candles:
            params["advent"] = advent.wreath(candles)
            logger.info("Advent: %d. Kerze", candles)
        # ---- Ostereier (seit 1.24): seltene Tage und seltenes Wetter, nur in der normalen Ansicht ----
        egg = ostereier.today(now, local=ort.has_eggs(*self.home_position(settings))) if mode == "normal" else None
        if egg:
            logger.info("Osterei: %s", egg["name"])
            if egg["greeting"]:  # wie die Festtage, aber ohne Symbol (die Katze ist das Symbol)
                params["greetings"].append({"kind": "osterei", "text": egg["greeting"], "icon": ""})
        if mode == "normal" and use_colors and ostereier.rainbow(records, now):
            params["rainbow"] = ostereier.RAINBOW_SVG
            logger.info("Osterei: Regenbogen")
        # ---- Livestream (seit 1.25): QR-Code zum Stream, solange eine Ratssitzung läuft ----
        live_words = opt("liveWords") or livestream.DEFAULT_WORDS
        today_events = next((d["events"] for d in params.get("calendar") or [] if d.get("is_today")), [])
        if mode == "normal" and flag("liveEnabled") and opt("liveUrl"):
            try:
                card = livestream.card(today_events, live_words, opt("liveUrl"), now)
            except Exception:  # Zusatz: nie das ganze Bild verlieren (z. B. Adresse zu lang für einen QR-Code)
                card = None
                logger.exception("Livestream-Karte konnte nicht erzeugt werden")
            if card:
                params["live"] = card
                logger.info("Livestream: %s %s → %s", card["title"], card["until"], card["href"])
        # ---- Feierabend-Schwelle (seit 1.47, Leons Wahl „B Zeile unter Heute“): ist der letzte Termin des Tages
        # vorbei, steht unter „Heute“ „✓ Feierabend seit 17:30 · 3 Termine“ – bis das Nachtbild übernimmt ----
        if mode == "normal" and flag("fbEnabled") and not cal_error:
            fb = feierabend.check(events, now, today)
            if fb:
                params["fb"] = fb
                params["fb_icon"] = feierabend.CHECK_ICON.format(cls="fb-ck")
                logger.info("Feierabend seit %s (%s)", fb["since_text"], fb["count_text"])
        # ---- Wahlkampf-Modus (seit 1.35 vor der Katzenwahl, Anlass „wahlkampf“): Karte an Tagen mit Wahlkampftermin (und am Wahltag selbst) ----
        wahl_cfg = wahlkampf.read_config(opt, flag, today) if mode == "normal" else None
        if wahl_cfg:
            card = self.wahl_card(params, wahl_cfg, today, weather, records)
            if card:
                params["wahl_card"], params["wahl_icon"] = card, WAHL_ICON.format(cls="lw-svg")
        # ---- Grußkarte (seit 1.70): persönliche Nachricht mit Katzenpose an einem gewählten Tag ----
        if mode == "normal":
            try:
                params["gruss"] = gruss.read_cards(opt, flag, today)
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Grußkarte konnte nicht erzeugt werden")
        if flag("catEnabled") and mode == "normal":
            try:
                occasions = [name for name, on in (
                    ("geburtstag", any(g["kind"] == "geburtstag" for g in params["greetings"])),
                    ("nachrichten", bool(params.get("news"))),
                    ("zug", bool(params.get("train"))),
                    ("waesche", bool(params.get("laundry"))),
                    ("rat", bool(params.get("live"))),  # seit 1.27: Rednerpult/Akten zur Ratssitzung
                    # seit 1.34: Lichterkette vom 1. Advent bis Heiligabend – unabhängig vom Schalter für den Kranz
                    ("advent", advent.candles(today) > 0),
                    # seit 1.35: Posen zu vorhandenen Karten, spätabends und am Wochenende
                    ("radar", bool(params.get("nowcast"))),
                    ("rad", (params.get("trip") or {}).get("icon") == "bike"),
                    ("oepnv", (params.get("trip") or {}).get("icon") == "bus"),
                    ("pollen", any(t.get("label") == "Pollen" for t in (weather or {}).get("tiles") or [])),
                    ("wahlkampf", bool(params.get("wahl_card"))),
                    ("zielort", any(ev.get("away_line") for d in params.get("calendar") or [] if d.get("is_today")
                                    for ev in d.get("events") or [])),
                    ("abend", now.hour >= katze.LATE_HOUR),
                    ("wochenende", today.weekday() >= 5),
                    # seit 1.43: Schnee-Karte oder Schnee am Ölberg, Glätte-, Lauf-, Klima-Karte, Sonntagscomic, Laterne
                    ("schneekarte", bool(params.get("snow")) or bool(snow_data) and schnee.peaks(snow_data, now, now)),
                    ("glaette", bool(params.get("ice"))),
                    ("laufen", bool(params.get("run"))),
                    ("klima", bool(params.get("clim_card"))),
                    ("comic", bool(params.get("comics"))),
                    ("laterne", any(katze.is_lantern(ev.get("title")) for ev in today_events)),
                    # seit 1.47: Sessel nach Feierabend (vor dem Wetter, im Wechsel mit den übrigen Anlässen)
                    ("feierabend", bool(params.get("fb")))) if on]
                logger.debug("Katze: Anlässe %s", ", ".join(occasions) or "keine")
                params["cat"] = katze.choose(now, records, nowcast, weather=flag("catWeather"),
                                             feels_like=dwd.feels_like, occasions=occasions,
                                             egg=egg["pose"] if egg else None)
                logger.info("Katze: %s%s", params["cat"]["main"]["name"],
                            f" ({params['cat']['reason']})" if params["cat"]["reason"] else "")
                protokoll.warum(logger, "Katze: Anlässe [%s], Egg %s, Wetter %s, gewählt %s%s", ", ".join(occasions) or "keine",
                                egg["pose"] if egg else "keins", "an" if flag("catWeather") else "aus",
                                params["cat"]["main"]["name"],
                                f" wegen {params['cat']['reason']}" if params["cat"]["reason"] else " (Alltag)")
            except Exception:  # Katze ist Zusatz: nie das ganze Bild verlieren
                logger.exception("Katze konnte nicht gewählt werden")
        if mode == "monat":  # Monatsbild (seit 1.38, Leons Wahl „C Raster + Liste“)
            year, month = today.year, today.month
            free_win = self.free_window(opt, flag)
            params["month"] = monat.grid(
                year, month, events, tz, birthdays=fest_cfg["birthdays"] if fest_cfg else (),
                free_evening=(lambda items, d: ansichten.free_evening(items, d, tz, free_win)) if free_win and not cal_error else None,
                today=today, state=self.home_state(settings))
            params["month"]["bday_icon"] = festtage.icon("geburtstag", "mo-ic")
            params["view_error"] = cal_error or params.get("wx_error") or params.get("offline_text")
        if mode == "urlaub":
            self.urlaub_view(params, vacation, today, weather, dimensions, tz, now)
        if mode == "fest":
            self.fest_view(params, fest_now, now, tz, events, weather, bonn=ort.is_bonn(*self.home_position(settings)))
        elif mode in ("night", "week"):
            self.special_view(params, mode, now, tz, events, weather, train_cfg, cal_error,
                              art=flag("nightArt") and ort.is_bonn(*self.home_position(settings)), night_end=ansichten.window_end(now, *night_win) if night_win else None,
                              moon_cat=flag("catEnabled") and flag("catNight"), meteors=flag("meteorEnabled"),
                              eclipses=flag("eclipseEnabled"), planets=flag("planetEnabled"),
                              iss_pos=self.home_position(settings) if flag("issEnabled") else None,
                              river=river_info, polar=polar_values, pi=flag("piEnabled"), free_win=self.free_window(opt, flag),
                              dims=dimensions, load=flag("loadEnabled"),
                              snow_caps=bool(snow_data) and mode == "night" and schnee.caps(
                                  snow_data, now, ansichten.window_end(now, *night_win) if night_win else now + timedelta(hours=7)),
                              snow_week=(snow_data,) if mode == "week" and flag("snowWeek") else None,
                              trip_on=(lambda day: reise.first_on(events, day)) if reise_cfg else None,
                              # seit 1.95: Sperrung auf dem Weg des Pendelzuges in der Wochenvorschau
                              closure_week=((lambda start: sperrung.week_line(
                                  now, tz, start, train_cfg, (lambda day: reise.first_on(events, day)) if reise_cfg else None,
                                  reise_cfg, known=opt("trainClosureKnown")))
                                            if flag("trainClosure") and (train_cfg or reise_cfg) and mode == "week" else None),
                              run_file=laufbilanz.clean_path(opt("runFile")) if flag("runLogEnabled") else None,
                              # seit 1.43: lebende Stadt; weiße Gipfel, wenn auf dem Ölberg Schnee liegt
                              live_city=flag("liveCity"),
                              kp_min=ort.kp_min(self.home_position(settings)[0]),
                              peaks=bool(snow_data) and mode == "night" and schnee.peaks(
                                  snow_data, now, ansichten.window_end(now, *night_win) if night_win else now + timedelta(hours=7)))

        if closure_hit and mode == "night" and params.get("night") is not None:
            params["night"]["closure"] = sperrung.night_text(closure_hit, now, tz)  # Hinweis im Nachtbild (seit 1.93)
        # Meilenstein der Nacht (Frost, Tropennacht) vorn in der Himmelszeile (seit 1.41)
        if clim and mode == "night" and flag("mileEnabled") and (params.get("night") or {}).get("art"):
            try:
                end = ansichten.window_end(now, *night_win) if night_win else now + timedelta(hours=7)
                day = now.date() if now.hour >= 12 else now.date() - timedelta(days=1)
                m = klima.milestone(clim, records, day, night=(now, end))
                if m:
                    params["night"]["art"]["sky"] = [m["text"]] + params["night"]["art"]["sky"]
                    logger.info("Meilenstein (Nacht): %s", m["text"])
            except Exception:  # Zusatz: nie das ganze Bild verlieren
                logger.exception("Meilenstein fürs Nachtbild konnte nicht bestimmt werden")
        self.log_overview(params, mode, flag)
        zeichensatz.utf8_templates(self)  # sonst rät Chromium den Zeichensatz (Akzente → „Ã©“)
        t_data = time_mod.monotonic()
        image, parts = self.render_gemessen(dimensions, "tagesdashboard.html", "tagesdashboard.css", params)
        if not image:
            raise RuntimeError("Bild konnte nicht erzeugt werden – siehe Logs.")
        t_image = time_mod.monotonic()
        if eink is not None:
            image = eink.prepare(image, device_config, enabled=flag("einkSnap"))
        # Zeiten im Journal (seit 1.109): Die Abrufe in Klammern liefen gleichzeitig, ihre Summe ist größer als „Daten“
        logger.info("Dashboard: Zeiten – Daten %.1f s (%s), Bild %.1f s%s, Farbwandlung %.1f s", t_data - t_start,
                    ", ".join(f"{name} {sec:.1f}" for name, sec in sorted(jobs.dauer.items(), key=lambda x: -x[1])),
                    t_image - t_data, self.bild_teile(parts), time_mod.monotonic() - t_image)
        telemetrie.zeichnung(now, t_data - t_start, t_image - t_data, time_mod.monotonic() - t_image)
        if mode == "night" and flag("nightFreeze") and not stale_wx:
            # Einmal pro Nacht zeichnen: bis zum Ende des Nachtfensters bleibt das Bild stehen
            _NIGHT_CACHE.clear()
            end = ansichten.window_end(now, *night_win)
            art_kw = self._night_art_kw if flag("liveCity") else None
            _NIGHT_CACHE[cache_key] = {"image": image.copy(), "made": now.strftime("%H:%M"),
                                       "until": min(end, nachtgrafik.next_change(now)) if art_kw else end,
                                       "end": end, "warn": warn_sig, "art_kw": art_kw,
                                       "params": params if art_kw else None}
        if offline or stale_wx:
            use_cache = False  # nie ein Bild mit alten Daten merken: kommt das Netz zurück, soll der nächste Lauf neu zeichnen
        if use_cache:
            # Bild höchstens quietMinutes lang wiederverwenden und nie über eine Fenstergrenze
            # hinweg (Zugfenster beginnt, Nachrichten erscheinen oder verschwinden).
            quiet = self._opt(settings, "quietMinutes")
            quiet_until = now + timedelta(minutes=int(quiet) if quiet.isdigit() else 15)
            edges = [bahn.next_window_start(now, train_cfg)] if train_cfg else []
            edges += vacation_wait[:1]  # Urlaubsbild erscheint nach der Abfahrt des Kalenderzuges (seit 1.108)
            edges += [reise.next_start(now)] if reise_cfg else []  # Fenster der nächsten Kalenderfahrt (seit 1.79)
            edges += [sperrung.next_notice(now)] if flag("trainClosure") else []  # ab 18 Uhr kann der Sperrungs-Hinweis erscheinen (seit 1.93)
            edges += nachrichten.boundaries(now, news_cfg) if news_cfg else []
            edges += waesche.boundaries(now, *laundry_win) if laundry_win else []
            edges += ansichten.boundaries(now, *night_win) if night_win else []
            edges += ansichten.boundaries(now, *week_win) if week_win else []
            edges += monat.boundaries(now, *month_win) if month_win else []  # Monatsbild am Ersten (seit 1.38)
            edges += trips["edges"]  # Aufbruch-Karte erscheint bzw. verschwindet
            # Glätte-Karte endet, Lauf-Fenster beginnt („jetzt bis …“) bzw. ist zu kurz geworden (seit 1.37)
            edges += [params["ice"]["until"]] if params.get("ice") else []
            edges += [params["run"]["start"] - laufen.STEP, params["run"]["last_start"]] if params.get("run") else []
            edges += kurzraus.boundaries(params.get("pause"))  # Lücke beginnt („jetzt bis …“) bzw. ist zu kurz geworden (seit 1.95)
            edges += umschwung.boundaries(swing) if flag("umschwungEnabled") and mode == "normal" else []  # seit 1.100
            edges += sperrung.over_boundaries(params.get("closure_over_res"))  # Sperrung vorbei erscheint/verschwindet (seit 1.100)
            edges += [params["foto"]["end"]] if params.get("foto") else []  # Foto-Fenster geht zu Ende (seit 1.78)
            edges += schnee.boundaries(params.get("snow"), now)  # Schnee beginnt („ab“ → „bis etwa“) bzw. endet (seit 1.42)
            edges += festtage.boundaries(now, fest_cfg)  # Gruß und Festbild (u. a. Mitternacht an Silvester)
            edges += status.boundaries(now)  # „● Kalender“ wird zu „● Kalender seit 9:10 nicht erreichbar“
            edges += ostereier.boundaries(now)  # Osterei des Tages (Mitternacht, 11.11. um 11:11)
            edges += advent.boundaries(now) if flag("adventEnabled") else []  # Kranz kommt, bekommt eine Kerze mehr, geht nach Heiligabend
            if flag("comicEnabled"):  # Sonntagscomic: erscheint, sobald der letzte Termin des Tages vorbei ist
                edges += xkcd.boundaries(now, today_events)
            if flag("fbEnabled") and mode == "normal" and not cal_error:  # Feierabend-Zeile pünktlich zum Ende des letzten Termins
                edges += feierabend.boundaries(events, now, today)
            if flag("liveEnabled"):  # Livestream-Karte kommt zu Beginn der Sitzung und geht an ihrem Ende
                edges += livestream.boundaries(today_events, live_words, now)
            edge = min((e for e in edges if e and e > now), default=None)
            _IMAGE_CACHE.clear()  # nur ein Bild merken (Speicher auf dem Pi Zero)
            _IMAGE_CACHE[cache_key] = {"image": image.copy(), "quiet": quiet_until, "edge": edge,
                                       "made": now.strftime("%H:%M"), "warn": warn_sig}
        self.note_draw(now, mode, use_cache, flag, cache_key, quiet_until if use_cache else None,
                       edge if use_cache else None, device_config)
        return image

    @staticmethod
    def note_draw(now, mode, use_cache, flag, cache_key, quiet_until, edge, device_config):
        """Merkt fürs Hilfsbild (seit 1.51), wann das Dashboard wirklich gezeichnet hat und wann es das nächste Mal
        neu zeichnet – nicht InkyPis Takt (der zählt jeden Aufruf, auch die aus dem Bild-Cache).
        Nachtbild: bis zum Ende der Nacht (bzw. zur nächsten Stunde der lebenden Stadt), kein fester Abstand.
        Mit Cache: das Ende von „Alle … min neu zeichnen“ oder die nächste Fenstergrenze, was früher kommt.
        Im Zugfenster (kein Cache) zeichnet jeder Aufruf neu, also im Takt von InkyPi."""
        try:
            next_at, every = None, None
            night = _NIGHT_CACHE.get(cache_key) if mode == "night" and flag("nightFreeze") else None
            if night:
                next_at = night["until"]
            elif use_cache:
                next_at = min((t for t in (quiet_until, edge) if t), default=None)
                every = round((quiet_until - now).total_seconds() / 60)
            else:
                takt = cycle_seconds(device_config)
                if takt:
                    next_at, every = now + timedelta(seconds=takt), round(takt / 60)
            hilfsbild.note_draw(now, next_at, every)
        except Exception:  # Zusatz fürs Hilfsbild – nie das Bild kosten
            logger.exception("Zeichenvorgang fürs Hilfsbild nicht gemerkt")

    def wetter_image(self, settings, device_config, now, dimensions, tz, flag):
        """Wetterseite „Wetter groß“ (seit 1.56, Taste B): aktuelles Wetter, fünf Tage als Karten mit Symbolen und ein
        3-Stunden-Streifen für heute und die Nacht. Wie das Hilfsbild: nie im Bild-Cache, nicht in der Statusanzeige.
        Gibt None zurück, wenn es keine Vorhersage gibt (dann zeichnet der Aufrufer das normale Bild)."""
        today = now.date()
        t0 = time_mod.monotonic()

        def lade_pollen():
            try:  # Pollen nur, wenn es welche gibt (Einstellungen wie die Wetter-Kachel)
                pc = pollen.read_config(lambda k: self._opt(settings, k), flag,
                                        bonn=ort.is_bonn(*self.home_position(settings)))
                return pollen.load(pc, now) if pc else None
            except Exception:  # Zusatz: die Seite braucht keine Pollen
                logger.exception("Pollen für die Wetterseite nicht gelesen")
                return None

        # Seit 1.72 laufen die Netzabrufe gleichzeitig: Bright Sky (3 Abrufe) + UV-Liste in load_weather,
        # Pollen hier daneben. Vorher kamen alle nacheinander – die Wartezeit war die Summe, jetzt der längste.
        with ThreadPoolExecutor(max_workers=1) as pollen_pool:
            pollen_future = pollen_pool.submit(lade_pollen)
            weather = self.load_weather(settings, tz, now, today, flag, days=6, fast=True)
            pd = pollen_future.result()
        t1 = time_mod.monotonic()
        w, recs, sun = weather["dwd_plugin"], weather["records"], weather["sun_cache"]
        if not recs:
            return None

        def ic(r):
            sd = sun(r["dt"].date())
            isd = sd[0] <= r["dt"] < sd[1] if sd[0] and sd[1] else 7 <= r["dt"].hour < 18
            return dwd.refine_icon(r.get("icon"), r.get("precipitation"), r.get("cloud_cover"), isd)

        # Streifen: die nächsten 24 Stunden, davon jede dritte volle Stunde (0, 3, 6 … 21 Uhr)
        nxt = [r for r in recs if r["dt"] >= now - timedelta(minutes=30) and r.get("temperature") is not None][:24]
        hours = []
        for r in nxt:
            if r["dt"].hour % 3:
                continue
            p = r.get("precipitation") or 0
            hours.append({"h": r["dt"].hour, "temp": dwd.de_num(r["temperature"]), "svg": icons.weather_icon(ic(r), "wg-hi"),
                          "p": p, "prob": r.get("precipitation_probability"),
                          "wind": dwd.de_num(r.get("wind_speed") or 0), "dir": icons.wind_arrow(r.get("wind_direction"), "wg-wa")})
        days = []
        for i in range(5):
            d = today + timedelta(days=i)
            dd = [r for r in recs if r["dt"].date() == d]
            sm = ansichten.day_summary(w, dwd, icons, recs, d, "wg-di")
            if not sm:
                continue
            mid = [r for r in dd if 9 <= r["dt"].hour <= 18 and r.get("wind_direction") is not None]
            gust = max([r.get("wind_gust_speed") or 0 for r in dd] or [0])
            sunh = sum((r.get("sunshine") or 0) for r in dd) / 60.0
            wavg = sum((r.get("wind_speed") or 0) for r in dd) / max(len(dd), 1)
            days.append(dict(sm, short="Heute" if i == 0 else ("Morgen" if i == 1 else WOCHENTAGE_KURZ[d.weekday()]),
                             date=f"{d.day}.{d.month}.", sun=dwd.de_num(sunh), wavg=dwd.de_num(wavg), gust=dwd.de_num(gust),
                             dir=icons.wind_arrow(mid[len(mid) // 2]["wind_direction"], "wg-wa") if mid else ""))
        if not days:
            return None
        sr, ss = sun(today)
        extra = {}
        if pd:
            extra["pollen"] = f"{pd['lead']} · {pd['word']}" + (f" +{pd['more']}" if pd["more"] else "")
        if sr and ss:
            extra["daylen"] = (lambda m: f"{m // 60}:{m % 60:02d} h")(int((ss - sr).total_seconds() // 60))
        alert = weather.get("alert")
        stand = weather.get("fetched") or now   # Zeitpunkt der Daten, nicht des Zeichnens (Zwischenspeicher)
        wetter = {
            "place": weather["place"], "stand": f"{stand.hour}:{stand.minute:02d}",
            "hours": hours, "days": days, "extra": extra, "uv": weather.get("uv"),
            "alert": (alert.get("event") if isinstance(alert, dict) else alert) or None,
            "sr": sr.strftime("%-H:%M") if sr else "", "ss": ss.strftime("%-H:%M") if ss else "",
            "mic": {k: icons.metric_icon(k, "wg-mi") for k in ("sunrise", "sunset", "sunshine", "precip", "gust", "pollen")},
        }
        params = {"wetter": wetter, "orientation": "portrait" if dimensions[1] > dimensions[0] else "landscape",
                  "plugin_settings": settings}
        t2 = time_mod.monotonic()
        zeichensatz.utf8_templates(self)
        image, bild = self.render_gemessen(dimensions, "tagesdashboard.html", "tagesdashboard.css", params)
        if not image:
            raise RuntimeError("Bild konnte nicht erzeugt werden – siehe Logs.")
        t3 = time_mod.monotonic()
        if eink is not None:
            image = eink.prepare(image, device_config, enabled=flag("einkSnap"))
        t4 = time_mod.monotonic()
        logger.info("Tasten: Wetterseite – Zeiten – Daten %.1f s, Aufbereitung %.1f s, Bild %.1f s%s, "
                    "Farbwandlung %.1f s, gesamt %.1f s", t1 - t0, t2 - t1, t3 - t2, self.bild_teile(bild), t4 - t3, t4 - t0)
        return image

    def weiter_image(self, settings, device_config, now, dimensions, tz, flag):
        """Seite „Weiter“ (seit 1.64, Taste C kurz): oben Verbindungen von zu Hause ZU den festen Haltestellen (die
        Haltestelle ist das Ziel), unten „Wann es weitergeht“ mit den Aufbruchzeiten der nächsten Termine.
        Wie die anderen Seiten: nie im Bild-Cache, nicht in der Statusanzeige. Netzfehler betreffen nur ihre Karte."""
        opt = lambda k: self._opt(settings, k)  # noqa: E731
        home = self.home_position(settings)
        home = home if None not in home else None
        t0 = time_mod.monotonic()
        trip_cfg = anfahrt.read_config(opt, flag, *self.home_position(settings))

        zeit = {}  # Dauer der Teilschritte (Sekunden) für das Log; jeder Thread schreibt nur seine eigenen Schlüssel

        def gemessen(name, fn, *args):
            t = time_mod.monotonic()
            try:
                return fn(*args)
            finally:
                zeit[name] = time_mod.monotonic() - t

        def termine():  # Teil 1 braucht die Anfahrt (Termine mit Ort) – ohne sie bleibt nur die Tafel
            try:
                with ThreadPoolExecutor(max_workers=2) as pool:  # Kalender und Wetter sind unabhängig: gleichzeitig holen
                    f_cal = pool.submit(gemessen, "Kalender", self.load_calendar_zwischen, settings, device_config, tz, now.date(), flag)
                    f_wet = pool.submit(gemessen, "Wetter", self.load_weather, settings, tz, now, now.date(), flag, 2)
                    events, _ = f_cal.result()
                    weather = f_wet.result()
                trips = gemessen("Anfahrt", anfahrt.plan, events, weather["records"], now, tz, trip_cfg)
                return weiter.steps(trips.get("legs"), now, tz, limit=3 if dimensions[1] > dimensions[0] else 2)  # quer ist nur für zwei Platz
            except Exception:  # Zusatz: die Tafel steht auch ohne Termine
                logger.exception("Weiter: Wege zu den Terminen nicht berechnet")
                return []

        # Seit 1.71: Haltestellen und Termine gleichzeitig (vorher nacheinander – die Wartezeiten addierten sich)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_steps = pool.submit(gemessen, "Termine", termine) if trip_cfg else None
            stops = gemessen("Haltestellen", weiter.stop_cards, weiter.parse_stops(opt("weiterStops")), home, now, tz)
            steps = f_steps.result() if f_steps else []
        t1 = time_mod.monotonic()
        if not stops and not steps:
            return None
        karte = None
        if home:  # Kartenausschnitt (seit 1.66); ohne Karte (kein Netz, keine Koordinaten) stehen die Karten allein da
            portrait = dimensions[1] > dimensions[0]
            size = (round(dimensions[0] * 0.93), round(dimensions[1] * 0.31)) if portrait else (round(dimensions[0] * 0.375), round(dimensions[1] * 0.5))
            cache = os.path.join(os.path.dirname(hilfsbild.state_path(device_config)), "kartenkacheln")
            m = kartenausschnitt.build(home, weiter.map_stops(stops), size, cache)
            karte = m
        t2 = time_mod.monotonic()
        ic = {k: kartenausschnitt.icon(k) for k in ("bus", "tram", "zug", "walk", "rad")}
        params = {"weiter": {"stand": f"{now.hour}:{now.minute:02d}", "steps": steps, "stops": stops, "karte": karte, "ic": ic,
                             "sample": weiter.SAMPLE},
                  "orientation": "portrait" if dimensions[1] > dimensions[0] else "landscape",
                  "plugin_settings": settings}
        logger.info("Tasten: Seite Weiter")
        zeichensatz.utf8_templates(self)
        image, bild = self.render_gemessen(dimensions, "tagesdashboard.html", "tagesdashboard.css", params)
        if not image:
            raise RuntimeError("Bild konnte nicht erzeugt werden – siehe Logs.")
        t3 = time_mod.monotonic()
        if eink is not None:
            image = eink.prepare(image, device_config, enabled=flag("einkSnap"))
        teile = ", ".join(f"{k} {zeit[k]:.1f}" for k in ("Haltestellen", "Termine", "Kalender", "Wetter", "Anfahrt") if k in zeit)
        logger.info("Weiter: Zeiten – Daten %.1f s (%s), Karte %.1f s, Bild %.1f s%s, Farbwandlung %.1f s, gesamt %.1f s",
                    t1 - t0, teile or "ohne Teilzeiten", t2 - t1, t3 - t2, self.bild_teile(bild), time_mod.monotonic() - t3, time_mod.monotonic() - t0)
        return image

    def ruhig_image(self, settings, device_config, now, dimensions, tz, flag):
        """Ruhiges Bild (seit 1.57, Taste C): Tageskunst (tageskunst.py, das Datum bestimmt Farben und Formen) mit einer
        Wetterkarte unten links – Datum, Symbol, Temperatur, Zustand, Höchst-/Tiefstwert und Regenwahrscheinlichkeit.
        Wie die Wetterseite: nie im Bild-Cache, nicht in der Statusanzeige. Fällt das Wetter aus, steht die Karte
        nur mit dem Datum da – das Bild selbst braucht keine Daten."""
        today = now.date()
        karte = {"date": f"{WOCHENTAGE[today.weekday()]}, {today.day}. {MONATE[today.month - 1]}"}
        try:
            weather = self.load_weather(settings, tz, now, today, flag, days=2)
            sm = ansichten.day_summary(weather["dwd_plugin"], dwd, icons, weather["records"], today)
            if weather.get("temp") is not None:
                karte.update(
                    icon=weather["icon"].replace('class="cur-icon"', 'class="ru-icon"'),
                    temp=weather["temp"], text=weather["text"],
                    sub=" · ".join(p for p in (
                        f"↑{sm['tmax']}° ↓{sm['tmin']}°" if sm else None,
                        f"Regen {sm['prob']} %" if sm and sm.get("prob") is not None else None) if p))
        except Exception:  # Zusatz: die Karte braucht kein Wetter
            logger.exception("Wetter für das ruhige Bild nicht gelesen")
        w, h = dimensions
        params = {"ruhig": {"art": tageskunst.svg(today, w, h), "karte": karte},
                  "orientation": "portrait" if h > w else "landscape", "plugin_settings": settings}
        logger.info("Tasten: ruhiges Bild (Tageskunst %s)", today.isoformat())
        zeichensatz.utf8_templates(self)
        image = self.render_image(dimensions, "tagesdashboard.html", "tagesdashboard.css", params)
        if not image:
            raise RuntimeError("Bild konnte nicht erzeugt werden – siehe Logs.")
        if eink is not None:
            image = eink.prepare(image, device_config, enabled=flag("einkSnap"))
        return image

    def hilfe_image(self, settings, device_config, now, dimensions, night_win, flag):
        """Startseite der Wartung (Taste D; seit 1.49 als Hilfsbild, seit 1.119 „Systemdiagnose“). Ohne Datenabrufe, geht
        deshalb schnell; weder im Bild-Cache noch in der Statusanzeige (die Ansicht ist keine Datenrunde)."""
        apt_datei = hilfsdaten.apt_pfad(device_config)
        hilfsdaten.apt_anstossen(apt_datei)  # nur falls noch nie abgefragt/überfällig; die Seite liest nur die Datei
        orientation = "portrait" if dimensions[1] > dimensions[0] else "landscape"
        hilfe = diagnose.build(
            self.config.get("version"), now, orientation, draw=hilfsbild.last_draw(), night_win=night_win,
            update_info=freigabe.status(self.config.get("version")), uebersicht=status.uebersicht(), apt_datei=apt_datei,
            protokoll_moeglich=hilfsbild.protokoll_moeglich(hilfsbild.state_path(device_config)),
            telemetrie_moeglich=hilfsbild.telemetrie_moeglich(hilfsbild.state_path(device_config)))
        logger.info("Tasten: Wartung")
        return self._diagnose_bild(device_config, dimensions, flag, {
            "hilfe": hilfe, "orientation": orientation, "plugin_settings": settings})

    def protokoll_image(self, settings, device_config, now, dimensions, flag):
        """Protokollseite der Wartung (seit 1.119): B auf der Startseite. Wie sie ohne Datenabrufe und nie im Cache."""
        wunsch = hilfsbild.protokoll_wunsch(hilfsbild.state_path(device_config))
        seite = logseite.build(now, wunsch, dimensions)
        logger.info("Tasten: Protokoll, Seite %d/%d (%s)", seite["seite"], seite["seiten"], wunsch["filter"])
        return self._diagnose_bild(device_config, dimensions, flag, {
            "protokoll": seite, "orientation": "portrait" if dimensions[1] > dimensions[0] else "landscape",
            "plugin_settings": settings})

    def telemetrie_image(self, settings, device_config, now, dimensions, flag):
        """Telemetrie-Seite der Wartung (seit 1.121): C auf der Startseite. Wie sie ohne Datenabrufe und nie im Cache."""
        orientation = "portrait" if dimensions[1] > dimensions[0] else "landscape"
        seite = telemetrie.build(now, orientation, self.config.get("version"), pizustand.read_system().get("uptime"))
        logger.info("Tasten: Telemetrie")
        return self._diagnose_bild(device_config, dimensions, flag, {
            "telemetrie": seite, "orientation": orientation, "plugin_settings": settings})

    def _diagnose_bild(self, device_config, dimensions, flag, params):
        params["mono_font"] = os.path.join(self.render_dir, "fonts", "DejaVuSansMono-Bold.ttf")
        zeichensatz.utf8_templates(self)
        image = self.render_image(dimensions, "tagesdashboard.html", "tagesdashboard.css", params)
        if not image:
            raise RuntimeError("Bild konnte nicht erzeugt werden – siehe Logs.")
        if eink is not None:
            image = eink.prepare(image, device_config, enabled=flag("einkSnap"))
        return image

    def redraw_night(self, hit, now, dimensions, device_config, flag):
        """Lebende Stadt (seit 1.43): Nachtbild mit den Daten der Nacht neu zeichnen, nur die Stadt (Fenster,
        Stadtbahn, Dämmerung) nach der jetzigen Stunde. Gibt das neue Bild zurück (oder None bei einem Fehler –
        dann zeichnet generate_image alles neu)."""
        try:
            kw = dict(hit["art_kw"], live=dict(hit["art_kw"]["live"], now=now))
            params = hit["params"]
            params["night"]["art"]["svg"] = nachtgrafik.svg(**kw)
            zeichensatz.utf8_templates(self)
            image = self.render_image(dimensions, "tagesdashboard.html", "tagesdashboard.css", params)
            if not image:
                return None
            if eink is not None:
                image = eink.prepare(image, device_config, enabled=flag("einkSnap"))
        except Exception:
            logger.exception("Lebende Stadt: Nachtbild konnte nicht aufgefrischt werden")
            return None
        hit.update(image=image.copy(), until=min(hit["end"], nachtgrafik.next_change(now)))
        hilfsbild.note_draw(now, hit["until"])  # echter Zeichenvorgang fürs Hilfsbild (seit 1.51)
        logger.info("Lebende Stadt: Nachtbild für %s Uhr (Daten von %s, bis %s)", now.strftime("%H"), hit["made"],
                    hit["until"].strftime("%H:%M"))
        return image

    # ==================================================================
    # Festansicht (Heiligabend, Silvester/Neujahr, später Geburtstag)
    # ==================================================================
    def fest_view(self, params, fest, now, tz, events, weather, bonn=True):
        helper = nc.NextcloudKalender({"id": "nextcloud_kalender"})
        records = weather["records"] if weather else []
        w = weather["dwd_plugin"] if weather else None
        d = now.date()
        portrait = params["orientation"] == "portrait"
        kind = fest["kind"]
        label = f"{festtage.VIEW_LABEL.get(kind, WOCHENTAGE[d.weekday()])} · {d.day}. {MONATE[d.month - 1]}"
        if kind == "neujahr":
            label += f" {d.year}"
        items = helper.events_on_day(events, d, tz, now, False) if events else []
        params["fest"] = {
            "kind": kind,
            "label": label,
            "svg": festtage.scene(kind, 480 if portrait else 800, festtage.ART_H[portrait], seed=d.toordinal(),
                                  year=fest.get("year"), names=fest.get("names", ()), age=fest.get("age"),
                                  bonn=bonn),
            "wx": ansichten.day_summary(w, dwd, icons, records, d, "fe-icon") if w and records else None,
            "events": items[:4 if portrait else 3],
            "more": max(0, len(items) - (4 if portrait else 3)),
        }

    # ==================================================================
    # Urlaubsbild und Wahlkampf-Karte
    # ==================================================================
    def home_state(self, settings):
        """Bundesland des Wetter-Orts (gespeichert aus der Ortssuche, sonst NW für Bonn, sonst None)."""
        lat, lon = self.home_position(settings)
        return ort.state_for(lat, lon, settings.get("homeState", ""))

    @staticmethod
    def home_label(weather):
        """Kurzname des Wetter-Orts für Texte („Zuhause in …“); leer, wenn unbekannt."""
        return ((weather or {}).get("place") or "").split(",")[0].strip()

    def urlaub_view(self, params, vacation, today, weather, dimensions, tz, now):
        records = weather["records"] if weather else []
        w = weather["dwd_plugin"] if weather else None
        wx_home = ansichten.day_summary(w, dwd, icons, records, today, "ur-ic") if w and records else None
        wx_dest = None
        pos = urlaub.geocode(vacation["dest"])
        if pos and w:
            dest_records = urlaub.fetch_records(pos, tz, now, dwd.parse_ts)
            wx_dest = ansichten.day_summary(w, dwd, icons, dest_records, today, "ur-ic") if dest_records else None
        W = 800 if dimensions[0] >= dimensions[1] else 480
        H = round(W * dimensions[1] / dimensions[0])
        params["urlaub"] = {"svg": urlaub.scene(W, H, vacation, today, wx_dest, wx_home,
                                                   self.home_label(weather))}

    @staticmethod
    def wahl_card(params, cfg, today, weather, records):
        """Karte oben in der Terminspalte: am Wahltag und am Tag davor immer, sonst nur, wenn heute ein
        Wahlkampftermin ansteht (dann mit Wetter, Dämmerung und gefühlter Temperatur)."""
        cd = wahlkampf.countdown(today, cfg["day"], cfg["label"])
        if not cd:
            return None
        if cd["n"] <= 1:
            return {"top": cd["text"], "sub": "Wahllokale 8–18 Uhr" if cd["n"] == 0 else "Wahllokale morgen 8–18 Uhr",
                    "sub2": "", "level": "ok", "badge_n": cd["badge"][0], "badge_t": cd["badge"][1]}
        today_events = next((d["events"] for d in params.get("calendar") or [] if d.get("is_today")), [])
        if not records:
            return None
        for it in today_events:
            if it["all_day"] or not wahlkampf.is_campaign(it["title"], cfg["words"]):
                continue
            sunset = weather["sun_cache"](it["source"]["start"].date())[1]
            wx_ = wahlkampf.weather_at(it["source"], records, sunset, dwd.feels_like)
            if not wx_:
                continue
            return {"top": it["title"], "sub": f"{wx_['time']} · {wx_['rain']}",
                    "sub2": " · ".join(x for x in (wx_["dark"], wx_["felt"]) if x),
                    "level": wx_["level"], "badge_n": cd["badge"][0], "badge_t": cd["badge"][1]}
        return None

    # ==================================================================
    # Nachtbild und Wochenvorschau
    # ==================================================================
    def pi_record(self, now, device_config, enabled):
        """Zustand des Pi für die Wochenvorschau mitschreiben (seit 1.28): Ausfälle aus der Statusanzeige,
        Temperatur, Neustarts, Unterspannung. Läuft in jeder Runde mit echten Abrufen, auch ohne Bild."""
        if not enabled:
            return
        try:
            self._pi_path = pizustand.state_path(device_config)
            pizustand.record(now, status.snapshot(), path=self._pi_path)
        except Exception:  # Zusatz: nie das ganze Bild verlieren
            logger.exception("Zustand des Pi konnte nicht gespeichert werden")

    @staticmethod
    def free_window(opt, flag):
        """Fenster für die freien Abende (seit 1.29) oder None, wenn der Schalter aus ist.

        Ungültige oder gleiche Zeiten → Standard 18–22 Uhr (lieber eine Aussage als stillschweigend keine).
        „bis“ vor „von“ (z. B. 19:00–0:30) heißt: über Mitternacht.
        """
        if not flag("freeEnabled"):
            return None
        a, b = bahn.parse_hhmm(opt("freeFrom")), bahn.parse_hhmm(opt("freeTo"))
        return (a, b) if a and b and a != b else ansichten.EVENING

    def closure_plan(self, hit, now, tz, live_train, settings, flag, device_config):
        """Plan-B-Karte zur Sperrung `hit` (sperrung.find) oder None; wirft nie einen Fehler (seit 1.93).

        Ist der Zug schon im Zugfenster (`live_train` von bahn.load, derselbe Zug), gilt dessen Live-Status und die
        echte Uhrzeit. Sonst – am Vorabend oder früh am Morgen – wird der Plan des Zuges für morgen geladen
        (Fahrplan reicht etwa einen Tag voraus) und die Verbindungen werden ab kurz vor der Abfahrt gesucht; kennt die
        Bahn den Zug noch nicht, bleibt eine Zug-Attrappe „planmäßig“."""
        try:
            cfg, dep = hit["cfg"], hit["dep"]
            search = max(now, dep - timedelta(minutes=sperrung.PREVIEW_MIN))
            client, key = device_config.load_env_key("DB_CLIENT_ID"), device_config.load_env_key("DB_API_KEY")
            train = live_train if (live_train and live_train.get("label") == cfg["label"]
                                   and live_train.get("planned") == bahn.hm(dep)) else None
            if train is None:
                train = bahn.load(cfg, search, tz, client_id=client, api_key=key)
                if train.get("state") in ("unknown", "gone"):
                    train = {"label": cfg["label"], "planned": bahn.hm(dep), "actual": bahn.hm(dep), "dest": "",
                             "platform": "", "platform_changed": False, "note": "", "delay": 0, "state": "ok",
                             "badge": "", "arrival": None, "alerts": []}
            info = sperrung.card_info(hit, now)
            info["now"] = now
            logger.info("Sperrung: Karte für %s %s (%s)", cfg["label"], bahn.hm(dep),
                        "Vorabend" if info["evening"] else "heute")
            return planb.build(train, cfg, search, tz, self.home_position(settings), qr=planb.read_qr(flag),
                               client_id=client, api_key=key, closure=info)
        except Exception:  # Zusatzfunktion: nie das ganze Bild gefährden
            logger.exception("Sperrung: Karte konnte nicht gebaut werden")
            return None

    def special_view(self, params, mode, now, tz, events, weather, train_cfg, cal_error, art=False, night_end=None,
                     moon_cat=False, meteors=False, eclipses=False, planets=False, iss_pos=None, river=None,
                     polar=None, pi=False, free_win=None, dims=(800, 480), load=False, run_file=None,
                     snow_caps=False, snow_week=None, live_city=False, peaks=False, kp_min=7, trip_on=None,
                     closure_week=None):
        helper = nc.NextcloudKalender({"id": "nextcloud_kalender"})
        records = weather["records"] if weather else []
        w = weather["dwd_plugin"] if weather else None

        def items_on(d):
            return helper.events_on_day(events, d, tz, now, False) if events else []

        if mode == "night":
            d = now.date() if now.hour < 12 else now.date() + timedelta(days=1)
            params["night"] = ansichten.night(now, records if w else [], items_on(d), w, dwd, icons, train_cfg,
                                              weather["sun_cache"] if weather else None, trip_on=trip_on,
                                              has_calendar=not cal_error)
            if art:
                wx = nachtgrafik.night_weather(records, now, night_end or now + timedelta(hours=7)) if records else None
                meteor_info = meteore.active(d) if meteors else None
                streaks = 4 if meteore.show_streaks(meteor_info, wx) else 0
                if meteor_info:
                    logger.info("Sternschnuppen: %s%s", meteor_info["text"],
                                " (SVG gezeichnet)" if streaks else "")
                eclipse_info = finsternisse.next_eclipse(d) if eclipses else None
                blood = finsternisse.show_blood_moon(eclipse_info)
                if eclipse_info:
                    logger.info("Finsternis: %s%s", eclipse_info["text"], " (Blutmond gezeichnet)" if blood else "")
                planet_info = planeten.active(d) if planets else None
                planet_dot = planet_info["kind"] if planeten.show_dot(planet_info, wx) else None
                if planet_info:
                    logger.info("Planeten: %s%s", planet_info["text"], " (Punkt gezeichnet)" if planet_dot else "")
                felis = ostereier.felis_night(d, wx)  # Osterei (seit 1.24): Sternbild Katze
                if felis:
                    logger.info("Osterei: Sternbild Katze")
                art_w = nachtgrafik.band_width(*dims)  # randlos bis an den Displayrand (seit 1.31)
                iss_line, iss_svg = "", None
                end = night_end or now + timedelta(hours=7)
                nxt = [p for p in iss.passes(now, *iss_pos) if iss.worth(p) and p["end"] > now] if iss_pos else []
                if nxt and nxt[0]["start"] < end:
                    p, txt = nxt[0], iss.describe(nxt[0])
                    same = p["start"].date() == now.date()
                    when = ("heute" if same else "morgen") + (" früh" if p["start"].hour < 12 else "")
                    iss_line = f"ISS {when} {txt['time']} ({txt['route_short']})"
                    logger.info("ISS: %s %s: %s · %s · %s · %s", when, txt["time"], txt["route"], txt["peak"],
                                txt["mins"], txt["bright"])
                    clear = (wx or {}).get("cloud", 100) < 60 and not (wx or {}).get("wet")
                    iss_svg = iss.night_arc(art_w) if clear else None
                aurora = polarlicht.night_info(polar, now, wx, end, kp_min=kp_min) if polar else None

                def first(text, prefix=""):
                    t = text.split(" · ")[0]
                    return t[len(prefix):] if prefix and t.startswith(prefix) else t
                # Himmelszeile (seit 1.37, Leons Wahl „A eine Zeile“): Kurzfassungen, wichtigste zuerst. Was nicht in
                # eine Zeile passt, lässt fitSky im Template von hinten weg. Ohne Ereignis: Nachtwetter und Mond.
                sky = []
                if aurora:
                    sky.append(f"Polarlicht möglich ab {aurora['when'].hour} Uhr" if aurora["draw"]
                               else "Polarlicht möglich, aber bewölkt")
                if eclipse_info:
                    sky.append(first(eclipse_info["text"]))      # „Mondfinsternis heute Nacht: total“
                if iss_line:                                    # „ISS heute 18:12 (W → O)“
                    sky.append(iss_line)
                if meteor_info:
                    sky.append(first(meteor_info["text"], "Sternschnuppen: "))
                if planet_info:
                    sky.append(first(planet_info["text"], "Planeten: "))
                daylight = nachtgrafik.daylight(weather["sun_cache"], d) if weather else ""
                # Lebende Stadt (seit 1.43): Fenster, Stadtbahn, Morgendämmerung (Sonnenaufgang am Morgen), Dachkatze
                live = None
                if live_city:
                    sunrise = None
                    try:
                        sunrise = weather["sun_cache"](d)[0] if weather else None
                    except Exception:  # ohne Sonnenaufgang eben ohne Dämmerung
                        logger.exception("Sonnenaufgang für die Morgendämmerung unbekannt")
                    live = {"now": now, "sunrise": sunrise}
                if peaks:
                    logger.info("Schnee: weiße Gipfel im Nachtbild (Ölberg)")
                art_kw = dict(now=now, wx=wx, width=art_w, cat=katze.on_moon if moon_cat else None, meteors=streaks,
                              blood_moon=blood, planet=planet_dot, extra=iss_svg,
                              felis=ostereier.felis_svg if felis else None, pegel=river,
                              aurora=aurora if aurora and aurora["draw"] else None, snowcaps=snow_caps,
                              live=live, peaks=peaks, roof_cat=katze.on_roof if moon_cat else None)
                self._night_art_kw = art_kw if live else None
                params["night"]["art"] = {
                    "svg": nachtgrafik.svg(**art_kw),
                    "weather": nachtgrafik.describe(wx),
                    # links unter „Sonnenaufgang“: „8 h 36 min Tageslicht (−3 min)“ (ohne Sonnenwende-Countdown)
                    "daylight": daylight.split(" · ")[0] if daylight else "",
                    "sky": sky,
                }
                if snow_caps:
                    logger.info("Schnee: Schneekappen im Nachtbild")
        else:
            portrait = params["orientation"] == "portrait"
            params["week"] = ansichten.week(now, records if w else [], items_on, w, dwd, icons, train_cfg,
                                            per_row=4 if portrait else 3, has_calendar=not cal_error,
                                            evening=free_win, snow_days=schnee.snow_days if snow_week else None,
                                            trip_on=trip_on)
            if closure_week:  # Sperrung auf dem Weg des Zuges (seit 1.95, Variante A: rote Zeile unter der Woche)
                params["week"]["closure"] = closure_week(params["week"]["start"])
                if params["week"]["closure"]:
                    logger.info("Sperrung (Woche): %s", params["week"]["closure"]["text"])
            if snow_week:  # Wo liegt Schnee? (seit 1.42, Variante C) und 15.–24.12. weiße Weihnachten
                try:
                    params["snow_line"] = schnee.umland(snow_week[0], now)
                    params["xmas_line"] = schnee.christmas(snow_week[0], now.date(), now)
                    for key in ("snow_line", "xmas_line"):
                        if params[key]:
                            logger.info("Schnee (Woche): %s", params[key]["text"] if key == "snow_line" else params[key])
                except Exception:  # Zusatz: nie das ganze Bild verlieren
                    logger.exception("Schnee für die Wochenvorschau konnte nicht bestimmt werden")
            if load and not cal_error:  # Wie voll ist die Woche? (seit 1.38, Fußzeile)
                try:
                    nxt = params["week"]["start"]
                    days = wochenlast.week_hours(events, nxt, tz)
                    avg = wochenlast.average(getattr(self, "_history", []), nxt, tz)
                    params["load"] = wochenlast.summary(days, avg)
                    logger.info("Wochenlast: %s, %s (%s)", params["load"]["total_text"],
                                params["load"]["word"] or "kein Vergleich", params["load"]["avg_text"] or "zu wenige Wochen")
                except Exception:  # Zusatz: nie das ganze Bild verlieren
                    logger.exception("Wochenlast konnte nicht berechnet werden")
            if run_file and getattr(self, "_nc_client", None) and not cal_error:  # Laufen der Woche (seit 1.38)
                try:
                    runs = laufbilanz.load(self._nc_client, self._nc_user, run_file)
                    params["runs"] = laufbilanz.summary(runs, now.date())
                    if params["runs"]:
                        logger.info("Laufbuch: %s in %s", params["runs"]["km_text"], params["runs"]["count_text"])
                except Exception:  # Zusatz: nie das ganze Bild verlieren
                    logger.exception("Laufbuch konnte nicht gelesen werden")
            if pi:  # Zustand des Pi in der Fußzeile (seit 1.28)
                try:
                    params["pi_parts"] = pizustand.parts(now, getattr(self, "_pi_path", None))
                    logger.info("Pi: %s", " · ".join(p["text"] for p in params["pi_parts"]))
                except Exception:  # Zusatz: nie das ganze Bild verlieren
                    logger.exception("Zustand des Pi konnte nicht ermittelt werden")
        params["view_error"] = cal_error or params.get("wx_error") or params.get("offline_text")

    # ==================================================================
    # Kalender
    # ==================================================================
    def load_calendar(self, settings, device_config, tz, today, flag, min_days=0, history=False):
        user = (settings.get("username") or "").strip()
        url = (settings.get("nextcloudUrl") or "").strip()
        telemetrie.name_url(url, "Kalender")
        if not user or not url:
            raise RuntimeError("Nextcloud-Adresse oder Benutzername fehlt.")
        client, confirm = nc.open_client(settings, device_config, user, flag("verifySSL"))

        days = int(self._opt(settings, "calendarDays")) if self._opt(settings, "calendarDays").isdigit() else 7
        start = datetime.combine(today, time.min, tz)
        end = start + timedelta(days=max(days, 2, min_days) + 1)

        helper = nc.NextcloudKalender({"id": "nextcloud_kalender"})
        wanted = settings.get("calendars", "")

        def abrufen(calendars, abbruch):
            """Termine je Kalender, gleichzeitig (seit 1.109). abbruch: nach dem ersten Fehler nichts mehr anfragen."""
            fehler = []

            def einer(cal):
                if abbruch and fehler:
                    raise fehler[0]
                try:
                    return client.events(cal["url"], start, end)
                except RuntimeError as exc:
                    fehler.append(exc)
                    raise
            return parallel.abbilden(einer, calendars, threads=3)

        # Kalenderliste bis zu einer Stunde merken (seit 1.111): spart drei Anfragen nacheinander. Klappt damit nicht
        # alles (Kalender gelöscht, Passwort geändert, Nextcloud weg), gilt sie nicht mehr und alles läuft wie ohne
        # Speicher; ein Ausfall wird also weiter gemeldet und sieht nie wie ein leerer Kalender aus.
        key = (client.root, user)
        merk, calendars, fetched = dict(_KALENDER_LISTE), None, None
        if merk.get("key") == key and time_mod.monotonic() - merk["t"] < KALENDER_LISTE_SEKUNDEN:
            try:
                calendars = helper.select_calendars(merk["found"], wanted)
                fetched = abrufen(calendars, True)
            except RuntimeError:  # eingetragener Kalender fehlt in der gemerkten Liste: vielleicht neu angelegt
                pass
            if fetched is None or any(error is not None for _, error in fetched):
                logger.info("Kalender: gemerkte Kalenderliste passt nicht mehr, frage neu")
                fetched = None
                _KALENDER_LISTE.clear()
            else:
                client.own_addresses = set(merk["own"])
                confirm()
        if fetched is None:
            found = client.calendars()  # wirft bei falscher Anmeldung – erst danach die Nextcloud merken
            confirm()
            calendars = helper.select_calendars(found, wanted)
            fetched = abrufen(calendars, False)
            if all(error is None for _, error in fetched):
                _KALENDER_LISTE.update(key=key, t=time_mod.monotonic(), found=found, own=set(client.own_addresses))
        events = []
        for cal, (data, error) in zip(calendars, fetched):  # ausgewertet wird in fester Reihenfolge
            try:
                if error is not None:
                    raise error
                for ics in data:
                    events.extend(helper.parse_events(ics, cal, tz, start, end, client.own_addresses))
            except RuntimeError as exc:
                logger.warning("Kalender %s nicht lesbar: %s", cal["name"], exc)
                status.fail("Kalender", f"{cal['name']}: {exc}")
        self._nc_client, self._nc_user = client, user
        self._history = []
        if history:  # Wochenlast (seit 1.38): acht vergangene Wochen, einmal am Tag abgefragt
            key = (url, user, settings.get("calendars", ""), today.isoformat())
            if _HISTORY.get("key") == key:
                self._history = _HISTORY["events"]
            else:
                monday = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
                h_start = datetime.combine(monday - timedelta(days=7 * wochenlast.HISTORY_WEEKS), time.min, tz)
                complete = True
                for cal in calendars:
                    try:
                        for ics in client.events(cal["url"], h_start, start):
                            self._history.extend(helper.parse_events(ics, cal, tz, h_start, start, client.own_addresses))
                    except RuntimeError as exc:
                        complete = False
                        logger.warning("Kalender %s (vergangene Wochen) nicht lesbar: %s", cal["name"], exc)
                if complete:  # unvollständig: nächste Runde noch einmal versuchen
                    _HISTORY.clear()
                    _HISTORY.update(key=key, events=self._history)
                logger.info("Wochenlast: %d Termine aus %d vergangenen Wochen geladen",
                            len(self._history), wochenlast.HISTORY_WEEKS)
        if getattr(helper, "declined_hidden", 0):
            logger.info("Kalender: %d abgelehnte Termine ausgeblendet", helper.declined_hidden)
        return events, calendars

    def load_calendar_zwischen(self, settings, device_config, tz, today, flag):
        """Kalender für die Seite „Abfahrt“ (seit 1.76): bis KALENDER_CACHE_SEKUNDEN (5 min) aus dem Speicher, sonst wie
        load_calendar. Der Abruf bei der Nextcloud war mit 3–5 s der längste Teil der Datenphase; ein neu angelegter
        Termin erscheint deshalb auf dieser Seite bis zu fünf Minuten später. Nur erfolgreiche Abrufe werden gemerkt;
        andere Einstellungen, ein neuer Tag oder eine andere Nextcloud-Adresse holen sofort neu."""
        key = json.dumps([settings.get("nextcloudUrl"), settings.get("username"), settings.get("calendars", ""),
                          settings.get("calendarDays"), today.isoformat()], default=str)
        alt = _WEITER_KALENDER.get("e")
        jetzt = time_mod.monotonic()
        if alt and alt["key"] == key and jetzt - alt["t"] < KALENDER_CACHE_SEKUNDEN:
            logger.info("Weiter: Kalender aus dem Zwischenspeicher (%d s alt)", jetzt - alt["t"])
            return list(alt["events"]), alt["calendars"]
        events, calendars = self.load_calendar(settings, device_config, tz, today, flag)
        _WEITER_KALENDER["e"] = {"key": key, "t": time_mod.monotonic(), "events": list(events), "calendars": calendars}
        return events, calendars

    def render_gemessen(self, dimensions, html_file, css_file, params):
        """Wie `render_image`, misst aber nebenbei, wie sich die Zeit verteilt (seit 1.77, für das Log der Tastenseiten):
        `bauen` = Jinja-Seite rendern und als Datei schreiben, `chromium` = InkyPis `take_screenshot` (Browser starten,
        Seite laden, Screenshot, PNG einlesen), `kb` = Größe der HTML-Seite. Liefert (Bild, Zeiten).
        InkyPi bleibt unverändert: `take_screenshot_html` ruft `take_screenshot` über das Modul auf; dieses eine Attribut
        wird kurz durch eine Stoppuhr ersetzt und danach wiederhergestellt (`finally`). Eine Sperre verhindert, dass zwei
        Messungen sich ineinander verschachteln; die Stoppuhr zählt nur Aufrufe des eigenen Threads, ein gleichzeitiger
        Lauf eines anderen Threads (z. B. das Hauptbild im Hintergrund) wird unverändert durchgereicht. Fehlt InkyPis
        Modul `utils.image_utils` (andere Version), bleibt die Zeiten-Liste leer – das Bild kommt trotzdem."""
        zeiten = {}
        try:
            from utils import image_utils
            orig = image_utils.take_screenshot
        except Exception:
            return self.render_image(dimensions, html_file, css_file, params), zeiten
        eigener = threading.get_ident()

        def stoppuhr(target, dims, *args, **kwargs):
            if threading.get_ident() != eigener:
                return orig(target, dims, *args, **kwargs)
            try:
                zeiten["kb"] = os.path.getsize(target) / 1024
            except (OSError, TypeError):
                pass
            t_chrom = time_mod.monotonic()
            try:
                return orig(target, dims, *args, **kwargs)
            finally:
                zeiten["chromium"] = time_mod.monotonic() - t_chrom

        with _RENDER_MESSEN:
            t = time_mod.monotonic()
            image_utils.take_screenshot = stoppuhr
            try:
                image = self.render_image(dimensions, html_file, css_file, params)
            finally:
                image_utils.take_screenshot = orig
            if "chromium" in zeiten:
                zeiten["bauen"] = max(0.0, time_mod.monotonic() - t - zeiten["chromium"])
        return image, zeiten

    @staticmethod
    def bild_teile(zeiten):
        """Teilzeiten von render_gemessen fürs Log: „bauen 0.4, Chromium 9.1, Seite 25 kB“ (leer ohne Messung)."""
        if "chromium" not in zeiten:
            return ""
        kb = f", Seite {zeiten['kb']:.0f} kB" if "kb" in zeiten else ""
        return f" (bauen {zeiten.get('bauen', 0):.1f}, Chromium {zeiten['chromium']:.1f}{kb})"

    # Karten der normalen Ansicht: Schlüssel in params, Name im Journal, Schalter in den Einstellungen (seit 1.105)
    CARDS = (("trip", "Aufbruch", "tripEnabled"), ("nowcast", "Regenradar", "radarEnabled"), ("air", "Luft", "airEnabled"),
             ("laundry", "Wäsche", "laundryEnabled"), ("train", "Zug", "trainEnabled"), ("planb", "Plan B", "trainPlanB"),
             ("planb_note", "Plan-B-Vorwarnung", "trainPlanB"), ("ice", "Glätte", "iceEnabled"), ("run", "Laufen", "runEnabled"),
             ("pause", "Kurz raus", "kurzEnabled"), ("swing", "Umschwung", "umschwungEnabled"), ("foto", "Foto", "fotoEnabled"),
             ("snow", "Schnee", "snowCard"), ("clim_card", "Klima", "climCard"), ("mile", "Meilenstein", "mileEnabled"),
             ("live", "Livestream", "liveEnabled"), ("wahl_card", "Wahlkampf", "wahlEnabled"), ("gruss", "Gruß", "grussEnabled"),
             ("fb", "Feierabend", "fbEnabled"), ("comics", "Comic", "comicEnabled"), ("closure_over", "Sperrung vorbei", "trainClosure"),
             ("warn", "Warnung", "ninaEnabled"))

    def log_overview(self, params, mode, flag):
        """Eine Zeile je gezeichnetem Bild: Ansicht, gezeigte Karten, Katze (immer). Mit ausführlichem Protokoll
        zusätzlich, warum die übrigen Karten fehlen (aus: Schalter, sonst Bedingung nicht erfüllt)."""
        try:
            shown = [name for key, name, _ in self.CARDS if params.get(key)]
            cat = (params.get("cat") or {}).get("main", {}).get("name")
            logger.info("Bild: Ansicht %s · Karten: %s · Katze: %s", mode, ", ".join(shown) or "keine", cat or "keine")
            if not protokoll.on():
                return
            if mode != "normal":
                protokoll.warum(logger, "keine Karten: Die Ansicht %s zeigt nur ihr eigenes Bild.", mode)
                return
            off = [name for key, name, switch in self.CARDS if not params.get(key) and not flag(switch)]
            idle = [name for key, name, switch in self.CARDS if not params.get(key) and flag(switch)]
            protokoll.warum(logger, "fehlende Karten: aus in den Einstellungen: %s · keine Bedingung erfüllt: %s",
                            ", ".join(off) or "–", ", ".join(idle) or "–")
        except Exception:  # Protokoll ist Zusatz: nie das Bild verlieren
            logger.exception("Übersichtszeile konnte nicht erstellt werden")

    def calendar_days(self, events, tz, now, today, settings, flag, records, trips=None):
        helper = nc.NextcloudKalender({"id": "nextcloud_kalender"}) if nc else None
        if helper is None:
            return []
        n = int(self._opt(settings, "calendarDays")) if self._opt(settings, "calendarDays").isdigit() else 7
        out = []
        for i in range(n):
            d = today + timedelta(days=i)
            items = helper.events_on_day(events, d, tz, now, flag("showPast"))
            if flag("rainOnEvents"):
                for it in items:
                    it["rain"] = self.rain_during(records, it["source"]) if not it["all_day"] else None
            for it in items:
                # Anfahrt ersetzt den Regenhinweis: ob es während des Termins regnet, ist dann egal
                it["trip"] = (trips or {}).get(id(it["source"]))
                if it["trip"]:
                    it["rain"] = None
            if items or i == 0:
                label = "Heute" if i == 0 else ("Morgen" if i == 1 else WOCHENTAGE_KURZ[d.weekday()])
                out.append({
                    "label": label,
                    "date": "" if i == 0 else f"{d.day}. {MONATE[d.month - 1]}" if i == 1 else f"{d.day}.{d.month}.",
                    "is_today": i == 0,
                    "events": items,
                })
        return out

    @staticmethod
    def rain_during(records, ev):
        """Höchste Regenwahrscheinlichkeit während eines Termins (nur wenn ≥ 50 %)."""
        s, e = ev["start"], max(ev["end"], ev["start"] + timedelta(hours=1))
        probs = [r.get("precipitation_probability") for r in records
                 if s - timedelta(minutes=59) <= r["dt"] <= e and r.get("precipitation_probability") is not None]
        if probs and max(probs) >= 50:
            return f"{round(max(probs))} % Regen"
        return None

    # ==================================================================
    # Wetter
    # ==================================================================
    @staticmethod
    def home_position(settings):
        """Wetterstandort als (lat, lon) – Startpunkt der Anfahrt, wenn kein eigener gesetzt ist."""
        try:
            return (float(str(settings.get("latitude", "")).strip().replace(",", ".")),
                    float(str(settings.get("longitude", "")).strip().replace(",", ".")))
        except ValueError:
            return None, None

    def load_weather(self, settings, tz, now, focus, flag, days=2, fast=False):
        raw_lat = str(settings.get("latitude", "")).strip().replace(",", ".")
        raw_lon = str(settings.get("longitude", "")).strip().replace(",", ".")
        try:
            lat, lon = float(raw_lat), float(raw_lon)
        except ValueError:
            raise RuntimeError("Bitte einen Ort für das Wetter wählen.")

        w = dwd.DwdWetter({"id": "dwd_wetter"})
        opts = {
            "show_alerts": flag("showAlerts"), "show_graph": False, "night_shading": True,
            "graph_icons": True, "hours": 24, "days": days,
            # Platz 5 wird durch den UV-Index ersetzt; Bewölkung ist der Ersatz ohne UV-Daten
            "tiles": ["wind", "gust", "precip", "humidity", "cloudcover", "sun"],
            # ab gestern 0 Uhr, für „4° kälter als gestern“ (kleidung.vergleich, seit 1.22)
            "history_hours": 24,
            # fast (Wetterseite, seit 1.72): Bright-Sky-Abrufe und UV-Liste gleichzeitig statt nacheinander
            "parallel": fast,
            # Zwischenspeicher (seit 1.75), gemeinsam für alle Ansichten: Vorhersage und Messwerte 15 min,
            # Warnungen nur 5 min (eine neue Unwetterwarnung soll schnell erscheinen). Die Vorhersage wird immer
            # für 8 Tage geholt, damit Haupt-, Wochen- und Wetterseite denselben Eintrag nutzen.
            "cache_ttl": WETTER_CACHE, "fetch_days": max(days, 8),
        }
        uv_job = parallel.Aufgaben(threads=1) if fast else None  # fällt das Wetter aus, zählt der UV-Index nicht
        if uv_job:
            uv_job.start("UV", self.fetch_uv_entries, now)
        try:
            data = w.fetch_data(lat, lon, tz, now, opts)
        except Exception:
            if uv_job:
                uv_job.ende()
            raise
        base = w.build_template_params(data, lat, lon, tz, now, opts, settings)

        cache = {}

        def sun_cache(d):
            if d not in cache:
                cache[d] = w.sun_times(lat, lon, d, tz)
            return cache[d]

        records = []
        for rec in (data["hourly"] or {}).get("weather", []):
            try:
                rec = dict(rec)
                rec["dt"] = dwd.parse_ts(rec["timestamp"], tz)
                records.append(rec)
            except (KeyError, ValueError):
                continue
        records.sort(key=lambda r: r["dt"])

        offset = (focus - now.date()).days  # 0 = heute, 1 = morgen
        if uv_job:
            names = [n.strip() for n in (settings.get("uvCity", ""), base["title"]) if n and n.strip()]
            entries = uv_job.holen("UV")
            uv = self.pick_uv(entries, names) if names else None
            uv_job.ende()
        else:
            uv = self.load_uv(settings.get("uvCity", ""), base["title"], now)
        uv_value = None
        if uv:
            uv_value = uv.get(["today", "tomorrow", "dayafter_to"][min(offset, 2)])

        # Höhe der nächsten Messstation (für die Wahl der Klimastation, seit 1.41)
        srcs = (data.get("current") or {}).get("sources") or (data["hourly"] or {}).get("sources") or []
        height = next((s["height"] for s in sorted(srcs, key=lambda s: s.get("distance") or 1e9)
                       if isinstance(s.get("height"), (int, float))), None)
        result = {
            "height": height,
            "uv": uv_value,
            "place": base["title"],
            "station": base["station"],
            "alert": base["alerts"][0] if base["alerts"] else None,
            "alerts_more": base["alerts_more"],
            "records": records,
            "sun_cache": sun_cache,
            "dwd_plugin": w,
            "fetched": data.get("fetched") or now,
        }
        if focus == now.date():
            cur = base["current"]
            result.update({
                "is_today": True,
                "label": None,
                "icon": cur["icon"],
                "temp": cur["temp"],
                "text": cur["text"],
                "sub": f"↑{cur['tmax']}° ↓{cur['tmin']}°" + (f" · gefühlt {cur['feels']}°" if cur["show_feels"] else ""),
                "tiles": self.today_tiles(base["tiles"], records, now.date()),
            })
        else:
            result.update(self.focus_day(w, records, focus, tz, sun_cache))
        if uv_value is not None:
            result["tiles"] = [self.uv_tile(uv_value, offset) if t.get("key") == "cloudcover" else t
                               for t in result["tiles"]]
        result["tiles"] = self.slim_tiles(result["tiles"])
        return result

    # ------------------------------------------------------------------
    def climate_params(self, params, clim, records, focus, today, now, tz, weather, flag):
        """Kurve mit üblicher Temperatur, Karte bei Ausreißern, Meilenstein-Zeile (seit 1.41)."""
        graph = params.get("graph")
        if flag("climCurve") and graph:
            c = klima.curve(clim, records, focus, graph["rain_summary"])
            if c:
                new = self.day_graph(records, focus, now, tz, weather["sun_cache"], normal=(c["tn"], c["tx"]))
                if new:
                    if c["head"]:
                        new["rain_summary"] = c["head"]
                    params["graph"] = new
                    logger.info("Klima: üblich %.1f°/%.1f°, %s", c["tn"], c["tx"],
                                c["head"] or f"Unterschied {c['diff']:+d}° (Kopf zeigt Regen)")
        if flag("climCard"):
            card = klima.card(clim, records, focus, today)
            if card:
                params["clim_card"] = dict(card, svg=klima.thermo_svg(card["dir"]))
                logger.info("Klima-Karte: %s (%s)", card["top"], card["log"])
        if flag("mileEnabled"):
            m = klima.milestone(clim, records, focus)
            if m:
                params["mile"] = dict(m, svg=klima.flag_svg(m["color"]))
                logger.info("Meilenstein: %s", m["text"])

    # ------------------------------------------------------------------
    def load_uv(self, wanted, place, now=None):
        """UV-Index vom DWD; der Ort wird über den Namen zugeordnet (z. B. „Bonn“)."""
        names = [n.strip() for n in (wanted, place) if n and n.strip()]
        if not names:
            return None
        return self.pick_uv(self.fetch_uv_entries(now), names)

    @staticmethod
    def fetch_uv_entries(now=None):
        """Lädt die UV-Liste des DWD (alle Städte). None bei Fehler. Unabhängig vom Ort, daher
        parallel zu den Wetterabrufen möglich (seit 1.72); mit `now` höchstens alle UV_CACHE neu (seit 1.75)."""
        hit = _UV_CACHE.get("hit")
        if now is not None and hit and timedelta(0) <= now - hit[0] < UV_CACHE:
            return hit[1]
        try:
            session = requests.Session()
            session.headers.update({"User-Agent": dwd.USER_AGENT})
            resp = session.get(UVI_URL, timeout=15)
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}")
            entries = resp.json().get("content") or []
        except Exception as exc:
            logger.warning("UV-Index nicht verfügbar: %s", exc)
            status.fail("UV-Index", exc)
            return None
        status.ok("UV-Index")
        if now is not None:
            _UV_CACHE["hit"] = (now, entries)
        return entries

    @staticmethod
    def pick_uv(entries, names):
        if entries is None:
            return None
        by_city = {(e.get("city") or "").casefold(): e.get("forecast") or {} for e in entries}
        for name in names:
            key = name.casefold()
            if key in by_city:
                return by_city[key]
            # z. B. "Frankfurt" passt auf "Frankfurt/Main"
            for city, fc in by_city.items():
                if city.startswith(key) or key.startswith(city):
                    return fc
        logger.info("Kein UV-Index für %s. Verfügbare Orte: %s", names,
                    ", ".join(sorted(e.get("city", "") for e in entries)))
        return None

    @staticmethod
    def uv_stufe(value):
        for limit, name, bg, fg in UV_STUFEN:
            if value <= limit:
                return name, bg, fg
        return UV_STUFEN[-1][1:]

    def uv_tile(self, value, offset):
        name, bg, fg = self.uv_stufe(value)
        badge = (f'<svg class="mx-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                 f'<rect x="2" y="5" width="28" height="22" rx="5" fill="{bg}" stroke="currentColor" stroke-width="2.4"/>'
                 f'<text x="16" y="21" text-anchor="middle" font-family="Jost, sans-serif" font-weight="700" '
                 f'font-size="13" fill="{fg}">UV</text></svg>')
        return {"icon": badge, "label": "UV " + ("heute" if offset == 0 else "morgen"),
                "value": str(int(round(value))), "unit": name, "key": "uv"}

    @staticmethod
    def slim_tiles(tiles):
        """Kacheln entschlacken (seit 1.36): Wind und Böen in einer Kachel, UV erst ab Stufe 3.

        „UV 1 niedrig“ sagt den größten Teil des Jahres nichts; ohne UV-Daten fällt auch die
        Ersatzkachel Bewölkung weg (die Bewölkung steckt schon im Wettersymbol). So bleiben
        meist vier Kacheln im Raster 2 × 2, und die Tageskurve bekommt den Platz."""
        gust = next((t for t in tiles if t["label"].startswith("Böen")), None)
        out = []
        for t in tiles:
            key = t.get("key")
            if t is gust or key == "cloudcover":
                continue
            if key == "uv" and UV_MIN_SHOWN and int(t["value"]) < UV_MIN_SHOWN:
                continue
            if t["label"].startswith("Wind") and gust is not None:
                t = dict(t, label="Wind · Böen", raw=True,
                         value=f'{t["value"]}<span class="sep">/</span>{gust["value"]}')
            out.append(t)
        # UV ans Ende: die vier gewohnten Plätze bleiben gleich, UV steht in einer dritten Zeile
        return [t for t in out if t.get("key") != "uv"] + [t for t in out if t.get("key") == "uv"]

    @staticmethod
    def pollen_tile(data):
        """Siebte, breite Kachel aus den Rohdaten von pollen.load(): Art + Stufe, Gelb/Rot ab mittel."""
        extra_class = "tile-wide"
        if data["word"] != "gering":
            extra_class += f" lvl-{data['word']}"
        return {"icon": icons.metric_icon("pollen"), "label": "Pollen", "value": data["lead"],
                "unit": data["word"], "extra": f"+{data['more']} weitere" if data["more"] else "",
                "extra_class": extra_class}

    @staticmethod
    def today_tiles(tiles, records, d):
        """Kacheln aus dem DWD-Plugin, mit kürzeren Beschriftungen fürs Dashboard."""
        snowy = any(r.get("icon") in ("snow", "sleet") for r in records if r["dt"].date() == d)
        out = []
        for t in tiles:
            if t["label"] == "Bewölkung":
                t = dict(t, key="cloudcover")
            if t["label"] == "Regen heute" and snowy:
                t = dict(t, label="Schnee heute")
            out.append(t)
        return out

    def focus_day(self, w, records, d, tz, sun_cache):
        """Kopfbereich und Kacheln für den nächsten Tag (abends)."""
        day = [r for r in records if r["dt"].date() == d]
        if not day:
            raise RuntimeError("Keine Vorhersage für morgen verfügbar.")
        daytime = [r for r in day if 7 <= r["dt"].hour <= 20] or day
        val = lambda key, recs=day: [r[key] for r in recs if r.get(key) is not None]  # noqa: E731
        temps = val("temperature")
        icon = w.day_icon(day)
        precip = sum(r.get("precipitation") or 0 for r in day)
        probs = val("precipitation_probability")
        winds = val("wind_speed", daytime)
        dirs = val("wind_direction", daytime)
        gusts = val("wind_gust_speed")
        hums = val("relative_humidity", daytime)
        clouds = val("cloud_cover", daytime)
        sr, ss = sun_cache(d)
        mi = icons.metric_icon
        wind = sum(winds) / len(winds) if winds else None
        wdir = dirs[len(dirs) // 2] if dirs else None
        wind_extra = ""
        if wdir is not None and (wind or 0) >= 1:
            wind_extra = icons.wind_arrow(wdir, "tile-arrow") + f"<span>{dwd.compass(wdir)}</span>"
        tiles = [
            {"icon": mi("wind"), "label": "Wind tagsüber", "value": dwd.de_num(wind), "unit": "km/h", "extra": wind_extra},
            {"icon": mi("gust"), "label": "Böen bis", "value": dwd.de_num(max(gusts) if gusts else None), "unit": "km/h"},
            {"icon": mi("precip"), "label": "Regen morgen", "value": dwd.de_num(precip, 1), "unit": "mm",
             "extra": f"<span>{dwd.de_num(max(probs))} %</span>" if probs else ""},
            {"icon": mi("humidity"), "label": "Luftfeuchte", "value": dwd.de_num(sum(hums) / len(hums) if hums else None), "unit": "%"},
            {"icon": mi("cloudcover"), "label": "Bewölkung", "key": "cloudcover",
             "value": dwd.de_num(sum(clouds) / len(clouds) if clouds else None), "unit": "%"},
        ]
        if sr and ss:
            tiles.append({"icon": mi("sun_times"), "label": "Sonne",
                          "value": f'{hm(sr)}<span class="sep">–</span>{hm(ss)}', "unit": "", "raw": True})
        mean_cloud = sum(clouds) / len(clouds) if clouds else None
        return {
            "is_today": False,
            "label": f"Morgen · {WOCHENTAGE[d.weekday()]}",
            "icon": icons.weather_icon(icon, "cur-icon"),
            "temp": dwd.de_num(max(temps)) if temps else "–",
            "text": dwd.condition_text(icon, precip / max(len(day), 1), mean_cloud, True),
            "sub": f"Höchstwert · tiefst {dwd.de_num(min(temps))}°" if temps else "",
            "tiles": tiles,
        }

    # ------------------------------------------------------------------
    def day_graph(self, records, d, now, tz, sun_cache, normal=None):
        start = datetime.combine(d, time(GRAPH_START), tz)
        end = datetime.combine(d, time.min, tz) + timedelta(hours=GRAPH_END)
        pts = [r for r in records if start <= r["dt"] <= end and r.get("temperature") is not None]
        if len(pts) < 4:
            return None
        n = len(pts)
        W, H = 1000.0, 300.0
        slot = W / n
        temps = [r["temperature"] for r in pts]
        tmax, tmin = max(temps), min(temps)
        # Übliche Temperatur (seit 1.41): Tagesgang aus dem üblichen Tiefst- und Höchstwert, Minimum zum
        # Sonnenaufgang, Maximum um 14 Uhr Normalzeit (Sommerzeit 15 Uhr); die Skala umfasst beide Kurven
        norm = self.normal_course(pts, normal, sun_cache) if normal else None
        both = temps + (norm or [])
        span = max(max(both) - min(both), 4.0)
        mid = (max(both) + min(both)) / 2
        lo, hi = mid - span / 2, mid + span / 2
        top, bottom = 0.30, 0.72
        x = lambda i: (i + 0.5) * slot  # noqa: E731
        y = lambda t: H * (top + (hi - t) / (hi - lo) * (bottom - top))  # noqa: E731
        left = lambda i: f"{(i + 0.5) / n * 100:.2f}"  # noqa: E731

        P = [(x(i), y(t)) for i, t in enumerate(temps)]
        line = f"M{P[0][0]:.1f},{P[0][1]:.1f}"
        for i in range(len(P) - 1):
            p0 = P[i - 1] if i > 0 else P[i]
            p1, p2 = P[i], P[i + 1]
            p3 = P[i + 2] if i + 2 < len(P) else p2
            c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
            c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
            line += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"

        # Regen bekommt eine eigene Zeile unter der Kurve: Höhe = Menge, Füllung = Stärke.
        # Schnee (seit 1.42) statt Balken als Flocken über der Grundlinie: eine Flocke, ab 1 mm/Std. zwei.
        # Die Zeile ist ein gestrecktes SVG (preserveAspectRatio="none"), Flocken stehen deshalb als HTML darüber.
        rain, flakes = [], []
        for i, r in enumerate(pts):
            amount = r.get("precipitation") or 0
            if amount >= 0.05 and schnee.is_snow(r, 0.05):
                flakes.append({"left": left(i), "n": 2 if amount >= 1.0 else 1})
                continue
            if amount >= 0.05:
                level = next(name for limit, name in RAIN_LEVELS if amount < limit)
                h = 100 * max(min(amount / RAIN_SCALE, 1.0), 0.28)  # auch Niesel bleibt sichtbar
                rain.append({"x": f"{i * slot + slot * 0.08:.1f}", "w": f"{slot * 0.84:.1f}",
                             "y": f"{100 - h:.1f}", "h": f"{h:.1f}", "cls": level})
        used_levels = {c["cls"] for c in rain}

        icon_hours = {9, 12, 15, 18, 21}
        gicons, xlabels = [], []
        for i, r in enumerate(pts):
            h = r["dt"].hour
            if h in icon_hours:
                day = sun_cache(r["dt"].date())
                is_day = day[0] <= r["dt"] < day[1] if day[0] and day[1] else 7 <= h < 18
                ic = dwd.refine_icon(r.get("icon"), r.get("precipitation"), r.get("cloud_cover"), is_day)
                gicons.append({"left": left(i), "svg": icons.weather_icon(ic, "g-icon")})
                xlabels.append({"left": left(i), "text": str(h)})

        imax, imin = temps.index(tmax), temps.index(tmin)
        tlabels = [{"left": left(imax), "top": f"{y(tmax) / H * 100:.2f}", "text": f"{dwd.de_num(tmax)}°", "cls": "t-max"}]
        if imin != imax:
            tlabels.append({"left": left(imin), "top": f"{y(tmin) / H * 100:.2f}", "text": f"{dwd.de_num(tmin)}°", "cls": "t-min"})
        for t in tlabels:
            v = float(t["left"])
            t["edge"] = " edge-l" if v < 6 else (" edge-r" if v > 94 else "")

        norm_line = None
        if norm:
            norm_line = "M" + " L".join(f"{x(i):.1f},{y(t):.1f}" for i, t in enumerate(norm))
        now_left = None
        if start <= now <= end:
            now_left = f"{((now - start).total_seconds() / 3600 + 0.5) / n * 100:.2f}"
        return {"line": line, "norm_line": norm_line, "icons": gicons, "xlabels": xlabels,
                "tlabels": tlabels, "now_left": now_left, "rain": rain,
                "rain_levels": [lv for _, lv in RAIN_LEVELS if lv in used_levels],
                "rain_summary": self.rain_summary(pts, now, d), "flakes": flakes,
                "snow_window": self.snow_window(pts, now, d)}

    @staticmethod
    def precip_word(records, now):
        """Regen, Schnee oder Niederschlag in den nächsten zwei Stunden – das Radar kennt die Art nicht."""
        near = [r for r in records if now - timedelta(hours=1) <= r["dt"] <= now + timedelta(hours=3)]
        snowy = sum(1 for r in near if r.get("icon") in ("snow", "sleet") or r.get("condition") in ("snow", "sleet"))
        wet = sum(1 for r in near if (r.get("precipitation") or 0) >= 0.1 or r.get("icon") in ("rain", "snow", "sleet"))
        if not snowy:
            return "Regen"
        return "Schnee" if snowy >= max(wet, 1) * 0.6 else "Niederschlag"

    @staticmethod
    def normal_course(pts, normal, sun_cache):
        """Üblicher Tagesgang für die Stunden der Kurve: Kosinus vom Tiefstwert (Sonnenaufgang) zum
        Höchstwert (14 Uhr Normalzeit) und über Nacht zurück (seit 1.41)."""
        tn, tx = normal
        out = []
        for r in pts:
            dt = r["dt"]
            rise = (sun_cache(dt.date()) or (None, None))[0]
            h_min = rise.hour + rise.minute / 60 if rise else 7.0
            h_max = 14.0 + (1 if dt.dst() else 0)
            h = dt.hour + dt.minute / 60
            if h_min <= h <= h_max:
                f = (1 - math.cos(math.pi * (h - h_min) / (h_max - h_min))) / 2
            else:
                f = (1 + math.cos(math.pi * ((h - h_max) % 24) / (24 - h_max + h_min))) / 2
            out.append(tn + (tx - tn) * f)
        return out

    @staticmethod
    def snow_window(pts, now, d):
        """Zeitraum (a, b] des Schnees in der Kopfzeile der Tageskurve, wenn sie „Schnee …“ sagt (seit 1.42),
        sonst None – dieselbe Auswahl wie rain_summary, damit Zentimeter und Uhrzeiten zusammenpassen."""
        relevant = [r for r in pts if d != now.date() or r["dt"] >= now - timedelta(minutes=59)]
        wet = [r for r in relevant if (r.get("precipitation") or 0) >= 0.1
               or (r.get("precipitation_probability") or 0) >= 50]
        snowy = sum(1 for r in wet if r.get("icon") in ("snow", "sleet") or r.get("condition") in ("snow", "sleet"))
        if not wet or snowy <= len(wet) / 2:
            return None
        return wet[0]["dt"] - timedelta(hours=1), wet[-1]["dt"]

    @staticmethod
    def rain_summary(pts, now, d):
        """Kopfzeile der Tageskurve, z. B. „Regen 17–23 Uhr · 6,8 mm · bis 85 %“."""
        relevant = [r for r in pts if d != now.date() or r["dt"] >= now - timedelta(minutes=59)]
        if not relevant:
            return "Kein Regen mehr erwartet"
        wet = [r for r in relevant if (r.get("precipitation") or 0) >= 0.1
               or (r.get("precipitation_probability") or 0) >= 50]
        probs = [r["precipitation_probability"] for r in relevant if r.get("precipitation_probability") is not None]
        if not wet:
            if probs and max(probs) >= 30:
                return f"Kaum Regen · Risiko bis {round(max(probs))} %"
            return "Kein Regen erwartet" if d != now.date() else "Kein Regen mehr erwartet"
        total = sum(r.get("precipitation") or 0 for r in relevant)
        first, last = wet[0]["dt"], wet[-1]["dt"]
        snowy = sum(1 for r in wet if r.get("icon") in ("snow", "sleet") or r.get("condition") in ("snow", "sleet"))
        word = "Schnee" if snowy > len(wet) / 2 else ("Niederschlag" if snowy else "Regen")
        if d == now.date() and first <= now:
            when = f"{word} bis {last.hour} Uhr"
        elif first == last:
            when = f"{word} um {first.hour} Uhr"
        else:
            when = f"{word} {first.hour}–{last.hour if last.hour else 24} Uhr"
        return f"{when} · {dwd.de_num(total, 1)} mm"

    # ------------------------------------------------------------------
    def wear(self, records, events, d, now, tz, sensitivity, uv=None):
        """Kleidungsempfehlung für die Zeit, in der man voraussichtlich unterwegs ist."""
        day_start = datetime.combine(d, time.min, tz)
        day_end = day_start + timedelta(days=1)
        timed = [e for e in events if not e["all_day"] and e["start"] < day_end and e["end"] > day_start]
        reason = None
        if d == now.date():
            start = now.replace(minute=0, second=0, microsecond=0)
            end = start + timedelta(hours=MIN_WEAR_HOURS)
            later = [e for e in timed if e["end"] > now]
            if later:
                last = max(later, key=lambda e: e["end"])
                if last["end"] > end:
                    end, reason = last["end"], last["title"]
        else:
            start = datetime.combine(d, time(7), tz)
            end = datetime.combine(d, time(19), tz)
            if timed:
                start = min(start, min(e["start"] for e in timed))
                last = max(timed, key=lambda e: e["end"])
                if last["end"] > end:
                    end, reason = last["end"], last["title"]
        end = min(end, day_end)

        def felt(r):
            return dwd.feels_like(r["temperature"], r.get("wind_speed"), r.get("relative_humidity"))

        # Vortag zur selben Uhrzeit (nach Uhrzeit, nicht „minus 24 h“ – sonst verrutscht es bei der
        # Zeitumstellung um eine Stunde; die fehlende bzw. doppelte Stunde fängt die Abdeckung ab)
        by_hour = {(r["dt"].date(), r["dt"].hour): r for r in records if r.get("temperature") is not None}
        hours, pairs = [], []
        for r in records:
            if not (start <= r["dt"] <= end + timedelta(minutes=59)) or r.get("temperature") is None:
                continue
            gef = felt(r)
            prev = by_hour.get((r["dt"].date() - timedelta(days=1), r["dt"].hour))
            pairs.append((gef, felt(prev) if prev else None))
            hours.append(kleidung.Stunde(
                gefuehlt=gef, temp=r["temperature"],
                regen_prob=r.get("precipitation_probability") or (100 if (r.get("precipitation") or 0) >= 0.3 else 0),
                regen_mm=r.get("precipitation") or 0,
                boeen=r.get("wind_gust_speed") or 0,
                sonne_min=r.get("sunshine") or 0,
                schnee=(r.get("icon") in ("snow", "sleet")) or (r.get("condition") in ("snow", "sleet")),
            ))
        rec = kleidung.empfehlen(hours, sensitivity, monat=d.month, uv=uv)
        if rec is None:
            return None
        grund = rec.grund  # wann es regnet, steht in der Kopfzeile der Tageskurve
        until = f"Bis {hm(end)}" if end < day_end else "Bis Mitternacht"
        if d != now.date():
            until = f"Morgen {hm(start)}–{hm(end)}"
        # "Warm und regenfest anziehen" -> "Anziehen: warm und regenfest"
        title = rec.titel
        if title.endswith(" anziehen"):
            title = title[: -len(" anziehen")]
            title = title[:1].lower() + title[1:]
        # „4° kälter als gestern“ (seit 1.22): direkt hinter „gefühlt bis …“, darauf bezieht es sich.
        # Abends (Fokus morgen) ist der Vortag heute.
        diff = kleidung.vergleich(pairs)
        compare = None
        if diff is not None:
            compare = kleidung.vergleich_text(diff, "gestern" if d == now.date() else "heute")
            logger.info("Kleidung: %s (Fenster %s–%s)", compare, hm(start), hm(end))
        return {
            "title": title,
            "pieces": [{"svg": kleidung.ICONS.get(icon, ""), "text": text} for icon, text in rec.teile],
            "why": f"{until}: {grund}",
            # mit Vergleich in Teilen, damit fitWhy() hintere Gründe weglassen kann
            "why_head": f"{until}: {rec.gruende[0]}",
            "why_rest": rec.gruende[1:],
            "compare": compare,
            "reason_event": reason,
            "sensitivity": SENSITIVITY_LABEL.get(sensitivity, ""),
        }
