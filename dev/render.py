"""Rendert ein Plugin mit Testdaten zu PNG-Dateien – ohne Display, Internet oder Nextcloud.

Beispiele:
  python dev/render.py tagesdashboard
  python dev/render.py dwd_wetter --scenario winter --sizes 800x480,480x800v
  python dev/render.py tagesdashboard --time "2026-11-10 21:12" --set sensitivity=sehr
  python dev/render.py tagesdashboard --fail kalender
  python dev/render.py tagesdashboard --time "2026-11-10 07:42" --train spaet   # Zug im Zeitfenster
  python dev/render.py tagesdashboard --time "2026-11-10 07:12" --train ok --strecke stoerung   # Streckenmeldung (VRR)
  python dev/render.py tagesdashboard --time "2026-11-11 07:20" --news ohnega   # Nachrichten, GA-Feed fehlt
  python dev/render.py tagesdashboard --air schlecht --scenario trocken          # Luftqualität (Bürgersensoren)
  python dev/render.py tagesdashboard --stoerung 502   # Bright Sky gestört: letztes gutes Wetter + Kopfhinweis
  python dev/render.py tagesdashboard --fail kalender --radar down --seit 9:10   # Statusanzeige: Ausfall seit 9:10
  python dev/render.py tagesdashboard --gestern -4                              # „4° kälter als gestern“

Ablauf:
  * verlinkt die Plugin-Ordner dieses Repos nach <InkyPi>/src/plugins/ (falls noch nicht vorhanden)
  * ersetzt die Bright-Sky-API durch simulierte Daten (dev/mock_brightsky.py)
  * startet einen CalDAV-Testserver mit Testterminen (dev/caldav_server.py)
  * friert die Uhrzeit ein (Methode current_time() der Plugins)
  * rendert über InkyPis eigene Pipeline (Jinja + Chromium-Screenshot)

Größen: "800x480" = Querformat, "480x800v" = Display hochkant gedreht (orientation vertical).

Display-Nachbildung (Standard: wie ein Inky Impression mit Schrift ohne Kantenglättung):
  --display inky|mock   inky = Plugins rasten die Farben ein (wie auf dem Pi), mock = unverändert
  --font eink|mono|aa   eink = Autohinter, Kanten von eink.py eingerastet (dev/fonts-eink.conf, wie auf dem Pi empfohlen)
                        mono = ganz ohne Kantenglättung (dev/fonts-mono.conf, nur zum Vergleich), aa = Systemstandard
  --simulate            zusätzlich *_display.png: so sieht es nach dem Pimoroni-Treiber aus
InkyPi-Pfad: --inkypi oder Umgebungsvariable INKYPI_DIR, sonst ../InkyPi neben diesem Repo.
"""
import argparse
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parent.parent
DEV = REPO / "dev"
PLUGINS = {
    "dwd_wetter": "DwdWetter",
    "nextcloud_kalender": "NextcloudKalender",
    "tagesdashboard": "Tagesdashboard",
}
TZ = ZoneInfo("Europe/Berlin")

# Wetter-Orte zum Ausprobieren (--ort): Breite, Länge, Kurzname, Bundesland (Kürzel und Name)
ORTE = {
    "bonn": (50.7374, 7.0982, "Bonn", "NW", "Nordrhein-Westfalen"),
    "koeln": (50.9375, 6.9603, "Köln", "NW", "Nordrhein-Westfalen"),
    "hamburg": (53.5511, 9.9937, "Hamburg", "HH", "Hamburg"),
    "muenchen": (48.1374, 11.5755, "München", "BY", "Bayern"),
    "dresden": (51.0504, 13.7373, "Dresden", "SN", "Sachsen"),
}

BASE_SETTINGS = {
    "latitude": "50.7374", "longitude": "7.0982",
    "textColor": "#000000", "backgroundOption": "color", "backgroundColor": "#ffffff",
}


class DevConfig:
    """Minimaler Ersatz für InkyPis Config-Objekt."""

    def __init__(self, resolution, orientation, env, display_type="inky", saturation=0.5):
        self.resolution, self.orientation, self.env = resolution, orientation, env
        self.values = {"timezone": "Europe/Berlin", "orientation": orientation, "time_format": "24h",
                       "display_type": display_type, "image_settings": {"inky_saturation": saturation}}

    def get_config(self, key, default=None):
        return self.values.get(key, default)

    def get_resolution(self):
        return self.resolution

    def load_env_key(self, key):
        return self.env.get(key)


def parse_sizes(text):
    out = []
    for part in text.split(","):
        part = part.strip()
        vertical = part.endswith("v")
        w, h = (int(x) for x in part.rstrip("v").split("x"))
        # InkyPi kennt die physische Auflösung (quer) und dreht per orientation
        res = (h, w) if vertical else (w, h)
        out.append((part, res, "vertical" if vertical else "horizontal"))
    return out


def link_plugins(inkypi_src):
    target = inkypi_src / "plugins"
    for name in PLUGINS:
        dst = target / name
        if dst.is_symlink() or dst.exists():
            if dst.resolve() != (REPO / name).resolve():
                print(f"Hinweis: {dst} zeigt nicht auf dieses Repo – es wird die dortige Version verwendet.")
            continue
        dst.symlink_to(REPO / name, target_is_directory=True)
        print(f"verlinkt: {dst} -> {REPO / name}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plugin", choices=PLUGINS)
    ap.add_argument("--inkypi", default=os.environ.get("INKYPI_DIR", str(REPO.parent / "InkyPi")))
    ap.add_argument("--time", default="2026-11-10 15:07", help='feste Uhrzeit, z. B. "2026-11-10 21:12"')
    ap.add_argument("--scenario", default="herbst", choices=["herbst", "winter", "sommer", "ruhig", "klar", "trocken", "nebel", "bedeckt", "regenbogen", "gewitter", "nebeltag", "reif", "regennacht", "gold", "abendrot", "neuschnee", "fotonebel", "umschwung"])
    ap.add_argument("--sizes", default="800x480,480x800v,1600x1200")
    ap.add_argument("--ort", default="bonn", choices=sorted(ORTE),
                    help="Tagesdashboard: anderer Wetter-Ort (Koordinaten, Bundesland, Name in den Wetterdaten); "
                         "Standard Bonn. Außerhalb von Bonn entfallen Bonn-Paket und Bonn-Standardquellen.")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="Plugin-Einstellung setzen")
    ap.add_argument("--fail", choices=["wetter", "kalender", "uv"], help="Ausfall einer Datenquelle simulieren")
    ap.add_argument("--stoerung", type=int, metavar="CODE",
                    help="Tagesdashboard: Bright Sky antwortet ab jetzt mit diesem HTTP-Code (z. B. 502); vorher läuft 35 Minuten "
                         "früher ein guter Lauf, dessen Wetter als Rückfall dient (seit 1.91: „Wetter seit … · Daten von …“)")
    ap.add_argument("--seit", metavar="HH:MM", help="Statusanzeige: simulierte Ausfälle laufen schon seit dieser "
                    "Uhrzeit (am Tag von --time, oder \"gestern 22:40\"). Ohne: Ausfall beginnt jetzt")
    ap.add_argument("--train", choices=["ok", "leicht", "spaet", "ausfall", "gleis", "kurz", "stoerung", "sev", "ohnelive", "down", "stark", "vorgaenger", "strecke", "einzel", "mittel"],
                    help="Tagesdashboard: Zuganzeige einschalten und Bahn-Daten simulieren (Zeit im Zugfenster wählen)")
    ap.add_argument("--trip", choices=["ok", "trocken"], help="Tagesdashboard: Anfahrt einschalten, Verbindungen simulieren "
                    "(ok = eine Verbindung, trocken = mit früheren Verbindungen für „Trocken ankommen“, seit 1.113)")
    ap.add_argument("--alt-lage", choices=["ruhig", "strecke"], default="ruhig",
                    help="Tagesdashboard mit --planb: Lage ab Siegburg/Bonn für den Risikozuschlag der Alternativen (seit 1.88; "
                         "ruhig = dort läuft alles, strecke = wie in Bonn Hbf)")
    ap.add_argument("--planb", choices=["beide", "ice", "nichts", "down", "sperrung", "ungeprueft", "vollsperr"],
                    help="Tagesdashboard mit --train: simulierte Verbindungen für Plan B (dev/mock_transitous.py, seit 1.83); "
                         "Zeit z. B. 07:42, dazu --train stark")
    ap.add_argument("--reise", choices=["ok", "leicht", "spaet", "ausfall", "gleis", "down"],
                    help="Tagesdashboard: Zugfahrt aus dem Kalender (Navigator-Export ICE 316 ab Köln Hbf 9:43, seit 1.79); "
                         "Zeit z. B. 08:40 wählen; DEV_REISE_WEG=aus lässt die ÖPNV-Auskunft ausfallen")
    ap.add_argument("--reise-zug", choices=["ice", "rb48"], default="ice", dest="reise_zug",
                    help="mit --reise: ice = Navigator-Export ICE 316 ab Köln Hbf (Standard); rb48 = Regionalzug RB 48 ab "
                         "Bonn Hbf 8:54 im Format Zug:/Abfahrt:/Ankunft: (seit 1.85, Zeit z. B. 08:35; mit --planb Plan B nach Köln)")
    ap.add_argument("--strecke", default="ruhig", choices=["ruhig", "stoerung", "gesperrt", "baustelle", "behoben",
                                                          "beides", "sperrung", "down"],
                    help="Tagesdashboard mit --train: simulierte Streckenmeldungen der VRR-Auskunft (dev/mock_vrr.py)")
    ap.add_argument("--news", choices=["normal", "ohnega", "keine"], default="normal",
                    help="Tagesdashboard: simulierte Nachrichten-Feeds (sichtbar werktags 6–9:30, Sa/So 8–10:30)")
    ap.add_argument("--radar", choices=["schauer", "kurz", "jetzt", "dauer", "trocken", "down"], default="trocken",
                    help="Tagesdashboard: simuliertes Regenradar (nächste zwei Stunden)")
    ap.add_argument("--air", default="gut", choices=["gut", "maessig", "schlecht", "sehrschlecht", "nebel", "ozon",
                                                     "ohnestation", "ausfall", "wenige"],
                    help="Luftqualität simulieren (dev/mock_luft.py); die Feuchte kommt aus --scenario (herbst 82 %%, trocken 62 %%)")
    ap.add_argument("--pollen", default="gut", choices=["gut", "gering", "mittel", "hoch", "uebergang", "ausfall"],
                    help="Tagesdashboard: Pollenflug simulieren (dev/mock_pollen.py)")
    ap.add_argument("--gestern", type=float, metavar="GRAD",
                    help="Tagesdashboard: Vergleich mit dem Vortag simulieren, z. B. -4 = Luft heute 4° kälter als gestern "
                         "(abends ab switchHour: morgen gegenüber heute). Angezeigt wird der Unterschied der gefühlten "
                         "Temperatur – mit Windchill unter 10 °C oft größer")
    ap.add_argument("--iss", choices=["abend", "morgen", "keine", "echt"],
                    help="Tagesdashboard: ISS-Überflug festlegen (abend/morgen/keine) oder mit erfundener Bahn "
                         "wirklich rechnen (echt, dev/mock_ziel.py)")
    ap.add_argument("--polar", default="keine", choices=["keine", "ruhig", "kp6", "kp7", "kp8", "alt", "down"],
                    help="Tagesdashboard: Kp-Vorhersage der NOAA fürs Polarlicht simulieren (dev/mock_polar.py); keine = wie bisher")
    ap.add_argument("--pegel", default="keine", choices=["keine", "niedrig", "faellt", "normal", "hoch", "sehrhoch", "alt", "down"],
                    help="Tagesdashboard: Pegel Bonn im Nachtbild simulieren (dev/mock_pegel.py); keine = Rhein wie bisher")
    ap.add_argument("--nina", default="keine", choices=["keine", "bombe", "fern", "trinkwasser", "zwei", "dwd", "entwarnung", "down"],
                    help="Tagesdashboard: Warnungen aus NINA simulieren (dev/mock_nina.py); keine = wie bisher")
    ap.add_argument("--lauf", default="keine", choices=["keine", "normal", "viel", "leer", "fehlt", "down"],
                    help="Tagesdashboard: Laufbuch in der Nextcloud simulieren (dev/caldav_server.py); keine = Datei fehlt")
    ap.add_argument("--xkcd", default="normal", choices=["normal", "breit", "hoch", "farbig", "lang", "keiner", "nur1x", "down"],
                    help="Tagesdashboard: Sonntagscomic simulieren (dev/mock_xkcd.py; erscheint nur sonntags ohne "
                         "weitere Termine, z. B. DEV_PROTO=frei --time \"2026-11-15 14:20\")")
    ap.add_argument("--klima", default="normal", choices=["normal", "frost", "sonne", "regen", "trocken", "schnee", "mild",
                                                          "beispiel", "fern", "keine", "down"],
                    help="Tagesdashboard: DWD-Tageswerte für Klimaeinordnung und Meilensteine simulieren (dev/mock_klima.py)")
    ap.add_argument("--schnee", default="normal", choices=["normal", "umland", "liegt", "schneeregen", "taut",
                                                           "weihnachten", "berg", "down"],
                    help="Schnee-Radar (Open-Meteo, seit 1.42): Schnee in Bonn wie im Wetter-Szenario, Umland, liegt …; "
                         "berg (seit 1.43): Schnee nur oben, auch auf dem Ölberg → weiße Gipfel im Nachtbild")
    ap.add_argument("--pi", default="ok", choices=["ok", "ausfall", "warn", "viele", "leer"],
                    help="Tagesdashboard: Zustand des Pi in der Wochenvorschau simulieren (dev/mock_pi.py)")
    ap.add_argument("--apt", default="keine", choices=["keine", "aktuell", "updates", "sicher", "alt", "pruefen", "klemmt", "fehler"],
                    help="Tagesdashboard: apt-Updates des Pi im Hilfsbild simulieren (dev/mock_apt.py, seit 1.53)")
    ap.add_argument("--hilfe", action="store_true",
                    help="Tagesdashboard: Hilfsbild der Tasten (Taste D, seit 1.49) statt des Dashboards; ohne --hilfe "
                         "liegt eine leere Zustandsdatei bereit, damit nie eine fremde aus /tmp mitspielt")
    ap.add_argument("--protokoll", default=None, choices=["alle", "warn"],
                    help="Tagesdashboard: Protokollseite der Wartung (B auf der Startseite, seit 1.119) mit diesem Filter")
    ap.add_argument("--protokoll-seite", type=int, default=1, help="Protokoll: Seite (1 = neueste)")
    ap.add_argument("--telemetrie", action="store_true",
                    help="Tagesdashboard: Telemetrie-Seite der Wartung (C auf der Startseite, seit 1.121); mit --diagnose")
    ap.add_argument("--diagnose", default="problem", choices=["problem", "gut", "krank"],
                    help="Wartung: simulierter Zustand von Diensten, Netz und Journal (dev/mock_diagnose.py, seit 1.119)")
    ap.add_argument("--wetter-seite", action="store_true",
                    help="Tagesdashboard: Wetterseite (Taste B, seit 1.56) statt des Dashboards")
    ap.add_argument("--weiter", action="store_true",
                    help="Seite „Weiter“ (Taste C kurz, seit 1.64) mit simuliertem Transitous zeichnen")
    ap.add_argument("--kunst", action="store_true",
                    help="Tagesdashboard: ruhiges Bild mit Tageskunst und Wetterkarte (Taste C, seit 1.57) statt des Dashboards")
    ap.add_argument("--display", default="inky", choices=["inky", "mock"])
    ap.add_argument("--font", default="eink", choices=["eink", "mono", "aa"])
    ap.add_argument("--inky-saturation", type=float, default=0.5)
    ap.add_argument("--simulate", action="store_true", help="Ergebnis des Inky-Treibers zusätzlich speichern")
    ap.add_argument("--out", default=str(DEV / "out"))
    ap.add_argument("--html", action="store_true",
                    help="gerenderte Seite zusätzlich als <name>.html speichern (z. B. für dev/test_pifuss.py)")
    args = ap.parse_args()

    inkypi_src = Path(args.inkypi).resolve() / "src"
    if not (inkypi_src / "plugins" / "base_plugin").exists():
        sys.exit(f"InkyPi nicht gefunden unter {inkypi_src} – mit --inkypi angeben.")
    link_plugins(inkypi_src)

    sys.path.insert(0, str(DEV))
    sys.path.insert(0, str(inkypi_src))
    os.chdir(inkypi_src)  # InkyPi löst Pfade relativ zu src/ auf
    if args.font in ("eink", "mono"):  # Chromium übernimmt das für alle Schriften, auch Webfonts
        os.environ["FONTCONFIG_FILE"] = str(DEV / f"fonts-{args.font}.conf")

    now = datetime.strptime(args.time, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)

    import mock_brightsky
    shift = None
    if args.gestern:
        # Tagsüber wird der Vortag verschoben (heute bleibt wie immer), abends der morgige Tag
        switch = next((kv.split("=", 1)[1] for kv in args.set if kv.startswith("switchHour=")), "20")
        evening = switch.isdigit() and now.hour >= int(switch)
        shift = {1: args.gestern} if evening else {-1: -args.gestern}
    mock_brightsky.install(now, args.scenario, fail=args.fail == "wetter", fail_uv=args.fail == "uv", shift=shift)
    if args.reise:
        os.environ["DEV_PROTO"] = (os.environ.get("DEV_PROTO", "") + ",reise" + (",reise-rb48" if args.reise_zug == "rb48" else "")).strip(",")
    if args.train or args.reise:
        import mock_bahn
        mock_bahn.install(now, args.train or args.reise)
        import mock_vrr  # Streckenmeldungen immer simulieren (Standard: nur unpassende, Bild bleibt wie bisher)
        mock_vrr.install(now, args.strecke)
    import mock_news  # Feeds immer simulieren: Renders sollen nicht vom echten Nachrichtenstand abhängen
    mock_news.install(now, args.news)
    import mock_radar  # Radar immer simulieren (Standard: trocken, dann bleibt das Bild wie bisher)
    mock_radar.install(now, args.radar)
    import mock_luft  # Luft immer simulieren (Standard: gut, dann bleibt das Bild wie bisher)
    mock_luft.install(now, args.air)
    import mock_pollen  # Pollen immer simulieren (Standard: gut, dann bleibt das Bild wie bisher)
    mock_pollen.install(now, args.pollen)
    import mock_pegel  # Pegel immer simulieren (Standard: keine Daten, dann bleibt der Rhein wie bisher)
    mock_pegel.install(now, args.pegel)
    import mock_polar  # Polarlicht immer simulieren (Standard: keine Daten, dann bleibt das Nachtbild wie bisher)
    mock_polar.install(now, args.polar)
    import mock_nina  # Warnungen immer simulieren (Standard: keine, dann bleibt das Bild wie bisher)
    mock_nina.install(now, args.nina)
    import mock_xkcd  # Comics immer simulieren (erscheinen nur sonntags ohne Termine; sonst bleibt alles wie bisher)
    mock_xkcd.install(now, args.xkcd)
    import mock_schnee  # Schneedaten immer simulieren (Standard: aus dem Wetter-Szenario, im Herbst kein Schnee)
    mock_schnee.install(now, args.schnee, args.scenario)
    if args.plugin == "tagesdashboard":
        import mock_klima  # Klimadaten immer simulieren (eigene Datei je Lauf, nie echtes Netz)
        mock_klima.install(now, args.klima, __import__("plugins.tagesdashboard.klima", fromlist=["x"]))
    os.environ["DEV_LAUF"] = args.lauf  # Laufbuch im CalDAV-Testserver (WebDAV-Datei)

    settings = dict(BASE_SETTINGS)
    lat, lon, short, code, state_name = ORTE[args.ort]
    settings.update({"latitude": str(lat), "longitude": str(lon), "homeState": code if args.ort != "bonn" else ""})
    mock_brightsky.PLACE.update({"short": short, "name": f"Stadt {short}", "state": state_name, "state_short": code,
                                 "station": short.upper()})
    env = {}
    if args.plugin in ("nextcloud_kalender", "tagesdashboard"):
        import caldav_server
        url, user, password = caldav_server.start(now.date())
        settings.update({"nextcloudUrl": url, "username": user})
        env["NEXTCLOUD_APP_PASSWORD"] = "falsch" if args.fail == "kalender" else password
    if args.train:
        settings.update({"trainEnabled": "true", "trainDi": "true"})
        settings.update({f"train{d}": "true" for d in ("Mo", "Mi", "Do", "Fr", "Sa", "So")})  # jeder Testtag
    for item in args.set:
        key, _, value = item.partition("=")
        settings[key] = value

    module = __import__(f"plugins.{args.plugin}.{args.plugin}", fromlist=["x"])
    if args.plugin == "tagesdashboard":  # erfundene Comics nicht Randall Munroe zuschreiben (Screenshots in docs/)
        __import__("plugins.tagesdashboard.xkcd", fromlist=["x"]).CREDIT = "Beispiel"
    if args.reise and args.plugin == "tagesdashboard":
        import mock_transitous  # Weg zum Bahnhof immer erfunden (Köln Hbf: 45 min)
        mock_transitous.install(now, __import__("plugins.tagesdashboard.anfahrt", fromlist=["x"]),
                                fail=bool(os.environ.get("DEV_REISE_WEG")))
    if args.trip and args.plugin == "tagesdashboard":
        import mock_transitous  # Anfahrt: Verbindungen immer erfunden, nie echtes Netz
        if args.trip == "trocken":
            os.environ["DEV_TROCKEN"] = "1"
        settings.setdefault("tripEnabled", "true")
        mock_transitous.install(now, __import__("plugins.tagesdashboard.anfahrt", fromlist=["x"]))
    if args.planb and args.plugin == "tagesdashboard":
        import mock_transitous  # Verbindungen von zu Hause nach Düsseldorf (Plan B), nie echtes Netz
        os.environ["DEV_PLANB"] = args.planb
        os.environ["DEV_ALT"] = args.alt_lage
        mock_transitous.install(now, __import__("plugins.tagesdashboard.anfahrt", fromlist=["x"]), fail=args.planb == "down")
    if args.plugin == "tagesdashboard":
        import mock_ziel  # Reiseziel-Wetter und Celestrak immer simulieren (nie echtes Netz)
        mock_ziel.install(now)
    if args.plugin == "tagesdashboard":
        import mock_pi  # Zustand des Pi immer simulieren (sonst stünde der Entwicklungsrechner im Bild)
        mock_pi.install(now, args.pi, __import__("plugins.tagesdashboard.pizustand", fromlist=["x"]))
        import mock_apt  # apt-Lage des Pi immer simulieren (sonst stünden Kernel und Paketlisten des Entwicklungsrechners im Bild)
        mock_apt.install(args.apt, __import__("plugins.tagesdashboard.hilfsdaten", fromlist=["x"]), now)
    if args.iss and args.iss != "echt" and args.plugin == "tagesdashboard":
        import mock_iss
        mock_iss.install(now, args.iss)
    if args.plugin == "tagesdashboard":
        # Tasten (seit 1.49): Zustandsdatei immer in einem frischen Temp-Ordner, nie eine fremde aus /tmp
        import json
        import tempfile
        hb = __import__("plugins.tagesdashboard.hilfsbild", fromlist=["x"])
        hb.reset()
        state_file = os.path.join(tempfile.mkdtemp(prefix="inkypi-tasten-"), hb.STATE_FILE)
        if args.hilfe or args.protokoll or args.telemetrie:
            import mock_diagnose  # Dienste, Last, Kernel, Journal: nie die des Entwicklungsrechners
            mock_diagnose.install(now, args.diagnose, lambda n: __import__(f"plugins.tagesdashboard.{n}", fromlist=["x"]))
            with open(state_file, "w", encoding="utf-8") as f:
                json.dump({"v": 1, "neu": 1, "dienst": "1.7", **({
                    "protokoll_bis": now.timestamp() + hb.PROTOKOLL_SEKUNDEN, "protokoll_filter": args.protokoll,
                    "protokoll_seite": args.protokoll_seite, "protokoll_ab": now.timestamp()} if args.protokoll else {
                    "telemetrie_bis": now.timestamp() + hb.TELEMETRIE_SEKUNDEN} if args.telemetrie else {
                    "hilfe_bis": now.timestamp() + hb.HILFE_SEKUNDEN})}, f)
            hb.note_draw(now - timedelta(minutes=12), now + timedelta(minutes=18), 30)  # „Zuletzt gezeichnet“ (seit 1.52)
        if args.weiter:
            import mock_transitous  # Verbindungen immer erfunden; die Fußzeile sagt es
            wr = __import__("plugins.tagesdashboard.weiter", fromlist=["x"])
            mock_transitous.install(now, __import__("plugins.tagesdashboard.anfahrt", fromlist=["x"]))
            wr.SAMPLE = "" if os.environ.get("DEV_OHNE_FUSS") else "Beispieldaten: Verbindungen, Termine und Karte erfunden"  # DEV_OHNE_FUSS=1: wie im Betrieb ohne gelbe Zeile
            wr.steps = lambda legs, now, tz, limit=3: [  # Termine mit Ort gibt der Test-Kalender nicht her
                {"go": "19:02", "title": "Projektsitzung", "when": "19:30", "place": "Stadthaus", "how": "Bus 610", "kind": "bus", "veh": "bus", "word": "Los"},
                {"go": "ca. 8:05", "title": "Planungsrunde", "when": "morgen 9:00", "place": "Rathaus", "how": "Rad", "kind": "rad", "veh": "rad", "word": "Los"}]
            import mock_osm  # Kacheln immer selbstgemalt (kein Netz)
            mock_osm.install(__import__("plugins.tagesdashboard.kartenausschnitt", fromlist=["x"]), ausfall=bool(os.environ.get("DEV_OHNE_KARTE")))  # DEV_OHNE_KARTE=1: Kacheln nicht abrufbar
        if args.wetter_seite or args.kunst or args.weiter:
            with open(state_file, "w", encoding="utf-8") as f:
                json.dump({"v": 1, "neu": 1, **({"wetter_bis": now.timestamp() + 180} if args.wetter_seite else {}),
                           **({"weiter_bis": now.timestamp() + hb.WEITER_SEKUNDEN} if args.weiter else {}),
                           **({"ruhig_bis": now.timestamp() + hb.RUHIG_SEKUNDEN} if args.kunst else {})}, f)
        hb.state_path = lambda device_config: state_file
    cls = getattr(module, PLUGINS[args.plugin])
    cls.current_time = lambda self, tz: now.astimezone(tz)
    info = REPO / args.plugin / "plugin-info.json"  # InkyPi gibt dem Plugin diese Datei als Konfiguration mit
    plugin = cls({"id": args.plugin, "version": __import__("json").loads(info.read_text("utf-8")).get("version")}
                 if info.exists() else {"id": args.plugin})
    if args.seit and args.plugin == "tagesdashboard":
        # Statusanzeige: Ausfälle, die in dieser Runde beginnen, auf die gewünschte Uhrzeit zurückdatieren
        status = __import__("plugins.tagesdashboard.status", fromlist=["x"])
        yesterday = args.seit.startswith("gestern")
        hh, mm = args.seit.replace("gestern", "").strip().split(":")
        since = now.replace(hour=int(hh), minute=int(mm)) - timedelta(days=1 if yesterday else 0)
        real_commit = status.commit

        def commit(when):
            real_commit(when)
            for st in status._state.values():
                if st["since"] == when:
                    st["since"] = since
        status.commit = commit

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    tag = f"{args.plugin}_{args.scenario}_{now:%H%M}" + (f"_ohne-{args.fail}" if args.fail else "")
    if args.train:
        tag += f"_zug-{args.train}" + (f"_strecke-{args.strecke}" if args.strecke != "ruhig" else "")
    if args.planb:
        tag += f"_planb-{args.planb}" + (f"_alt-{args.alt_lage}" if args.alt_lage != "ruhig" else "")
    if args.reise:
        tag += f"_reise-{args.reise}" + ("-rb48" if args.reise_zug == "rb48" else "")
    if args.news != "normal":
        tag += f"_news-{args.news}"
    if args.radar != "trocken":
        tag += f"_radar-{args.radar}"
    if args.air != "gut":
        tag += f"_luft-{args.air}"
    if args.pollen != "gut":
        tag += f"_pollen-{args.pollen}"
    if args.iss:
        tag += f"_iss-{args.iss}"
    if args.pegel != "keine":
        tag += f"_pegel-{args.pegel}"
    if args.polar != "keine":
        tag += f"_polar-{args.polar}"
    if args.pi != "ok":
        tag += f"_pi-{args.pi}"
    if args.apt != "keine":
        tag += f"_apt-{args.apt}"
    if args.nina != "keine":
        tag += f"_nina-{args.nina}"
    if args.lauf != "keine":
        tag += f"_lauf-{args.lauf}"
    if args.xkcd != "normal":
        tag += f"_xkcd-{args.xkcd}"
    if args.hilfe:
        tag += "_hilfe"
    if args.telemetrie:
        tag += "_telemetrie"
    if args.protokoll:
        tag += f"_protokoll-{args.protokoll}{args.protokoll_seite}"
    if (args.hilfe or args.protokoll or args.telemetrie) and args.diagnose != "problem":
        tag += f"_{args.diagnose}"
    if args.wetter_seite:
        tag += "_wetterseite"
    if args.kunst:
        tag += "_kunst"
    if args.weiter:
        tag += "_weiter"
    if args.stoerung:
        tag += f"_stoerung-{args.stoerung}"
    if args.seit:
        tag += f"_seit-{args.seit.replace(':', '').replace('gestern ', 'g')}"
    if args.display == "mock" or args.font != "eink":
        tag += f"_{args.display}-{args.font}"
    pages = []
    if args.html:  # InkyPis base_plugin hat take_screenshot_html importiert – dort mitschreiben
        import plugins.base_plugin.base_plugin as base
        shoot = base.take_screenshot_html
        base.take_screenshot_html = lambda html, dims, *a, **k: (pages.append(html), shoot(html, dims, *a, **k))[1]
    for label, res, orientation in parse_sizes(args.sizes):
        cfg = DevConfig(res, orientation, env, args.display, args.inky_saturation)
        pages.clear()
        if args.stoerung:  # guter Lauf vorab (füllt den Rückfall), dann die Störung zur eigentlichen Zeit
            mock_brightsky.install(now - timedelta(minutes=35), args.scenario)
            cls.current_time = lambda self, tz: (now - timedelta(minutes=35)).astimezone(tz)
            plugin.generate_image(dict(settings), cfg)
            mock_brightsky.install(now, args.scenario, status=args.stoerung)
            cls.current_time = lambda self, tz: now.astimezone(tz)
            pages.clear()
        image = plugin.generate_image(dict(settings), cfg)
        path = out / f"{tag}_{label}.png"
        if pages:
            (out / f"{tag}_{label}.html").write_text(pages[-1], encoding="utf-8")
        image.save(path)
        print(f"gespeichert: {path} {image.size}")
        if args.simulate:
            import inky_sim
            # wie InkyPi: erst für das hochkant montierte Display drehen, dann an den Treiber
            panel = image.rotate(90, expand=1) if orientation == "vertical" else image
            idx = inky_sim.emulate_driver(panel, args.inky_saturation)
            shown = inky_sim.show(idx)
            shown = shown.rotate(-90, expand=1) if orientation == "vertical" else shown
            sim_path = out / f"{tag}_{label}_display.png"
            shown.save(sim_path)
            print(f"  Displaysimulation: {sim_path} · vom Treiber verändert: "
                  f"{inky_sim.changed_by_driver(panel, args.inky_saturation)} Pixel")


if __name__ == "__main__":
    main()
