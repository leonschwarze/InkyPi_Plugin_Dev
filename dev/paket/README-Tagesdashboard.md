# Tagesdashboard für InkyPi

**Der Blick im Vorbeigehen:** Wetter, Termine, Zug und Tagesinfos auf einem E-Ink-Display, das ohne Strom für die Anzeige auskommt und im Flur hängt. Ein Plugin für [InkyPi](https://github.com/fatihak/InkyPi) und das **Inky Impression 7,3″** (Spectra 6, 800×480; hochkant und 1600×1200 werden ebenfalls unterstützt).

![Tagesdashboard](docs/entschlackt_800x480.png)

- **Eine Quelle für alles Wichtige:** DWD-Wetter, Nextcloud-Kalender, Pendelzug, Anfahrt und Nachrichten in einem Bild.
- **Zeigt nur, was gerade zählt:** Regen, Schnee, Glätte, Zugstörungen oder Warnungen erscheinen als Karte, sobald sie relevant sind, sonst bleibt das Bild ruhig.
- **Gebaut für E-Ink:** eigene Symbole, satte Displayfarben, scharfe Schrift (kein Grau, keine Pünktchen).
- **Sicher aktualisiert:** Updates kommen nur als signierte Version auf den Pi.
- **Alles abschaltbar**, alle Texte deutsch, alle Datenquellen kostenlos.

Aktuelle Version: siehe `tagesdashboard/plugin-info.json`. Alle Änderungen stehen im [CHANGELOG](CHANGELOG.md).

## Inhalt

1. [Funktionen im Überblick](#funktionen-im-überblick)
2. [Voraussetzungen](#voraussetzungen)
3. [Installation](#installation)
4. [Einrichtung](#einrichtung)
5. [Bedienung](#bedienung)
6. [Signierte Updates](#signierte-updates)
7. [Datenquellen und Lizenzen](#datenquellen-und-lizenzen)
8. [Fehlersuche](#fehlersuche)
9. [Screenshots](#screenshots)

## Funktionen im Überblick

### Die Highlights

<table>
<tr>
<td width="50%"><img src="docs/dashboard_zug.png" alt="Zugkarte mit Störungsmonitor"><br><b>Pendelzug live</b><br>Verspätung, Gleis, Folgezüge und Störungsmeldungen zur Strecke.</td>
<td width="50%"><img src="docs/planb_vorwarnung_800x480.png" alt="Vorwarnung Plan B"><br><b>Plan B in zwei Stufen</b><br>Erst eine Vorwarnung, kurz vor der Abfahrt die Entscheidung.</td>
</tr>
<tr>
<td><img src="docs/planb_800x480.png" alt="Plan B mit QR-Code"><br><b>Ausweichverbindung</b><br>„Was jetzt gilt“, drei Verbindungen, spätester Aufbruch, QR-Code zur Bahn-Suche.</td>
<td><img src="docs/anfahrt-bus_800x480.png" alt="Anfahrt zu Terminen"><br><b>Anfahrt</b><br>Wann man losmuss, Rad bei trockenem Wetter, sonst Bus und Bahn.</td>
</tr>
<tr>
<td><img src="docs/radar_800x480.png" alt="Regenradar"><br><b>Wetterkarten nach Bedarf</b><br>Regenradar, Schnee, Luft, Pollen, Glätte, Lauf-Fenster.</td>
<td><img src="docs/katze_anlass_800x480.png" alt="Katze beim Zeitunglesen"><br><b>Die Katze</b><br>Sitzt jedes Mal woanders und passt sich Wetter und Anlass an.</td>
</tr>
<tr>
<td><img src="docs/abende_800x480.png" alt="Wochenvorschau"><br><b>Wochenvorschau</b><br>Sonntagabend: die Woche mit Wetter, freien Abenden und Auslastung.</td>
<td><img src="docs/stadt_800x480.png" alt="Nachtbild"><br><b>Nachtbild</b><br>Silhouette mit lebender Stadt, Mond, Sternschnuppen und mehr.</td>
</tr>
</table>

Hochkant geht auch:

<img src="docs/entschlackt_480x800.png" alt="Hochkant" width="240"> <img src="docs/wetter-gross_480x800.png" alt="Wetterseite hochkant" width="240"> <img src="docs/radar_480x800.png" alt="Regenradar hochkant" width="240">

Fast alles lässt sich in den Plugin-Einstellungen einzeln ein- und ausschalten. „Standard“ nennt den Zustand nach der Installation.

### Tagesansicht

| Funktion | Was sie zeigt | Standard |
|---|---|---|
| Wetter | DWD-Vorhersage, Tageskurve, Kacheln (Wind, Regen, Luftfeuchte, Tageslicht, UV ab Stufe 3) | an |
| Kleidungsempfehlung | Was heute anzuziehen ist, mit Vergleich zu gestern | an |
| Termine | Nextcloud-Kalender, abgesagte Einladungen ausgeblendet, „Feierabend“-Zeile | an |
| Wetter am Zielort | Wetter bei Terminen ab 30 km Entfernung | an |
| Anfahrt | Wann man losmuss, Rad oder ÖPNV (Rad nur bei trockenem Wetter und bis zu einer einstellbaren Höchstdauer, Standard 30 Minuten je Weg); mit Regenradar: „Trocken ankommen“ nennt eine frühere Aufbruchzeit, wenn der Weg sonst im Regen läge | aus |
| Zug | Verbindung mit Störungsmonitor und Streckenmeldungen; unter der Ankunft stehen die nächsten zwei Züge der Linie („danach 8:34 · 9:04“, rot bei Verspätung, durchgestrichen bei Ausfall); bei sicherer Verspätung nennt die Karte eine spätere Zeit zum Losgehen („Los erst 7:58 statt 7:54“, Weg zum Bahnhof mit dem Rad, bei Regen zu Fuß) | aus |
| Zugfahrten aus dem Kalender | Zugkarte für Fahrten, die der DB Navigator als Kalendertermin exportiert hat; erscheint je nach Weg zum Bahnhof früher oder später; die Fahrten des nächsten Tages stehen auch im Nachtbild und in der Wochenvorschau | an |
| Plan B beim Zug | Warnkarte mit Überschrift nach Anlass („Streckenstörung“, „Zugausfall“, „Verspätung“), Block „Was jetzt gilt“ (Mobilitätsgarantie im Regionalverkehr, aufgehobene Zugbindung im Fernverkehr), bis zu drei Ausweichverbindungen von zu Hause (ICE hervorgehoben) und spätester Aufbruchzeit; die Terminliste weicht, solange die Karte steht, auch für Fahrten aus dem Kalender, wenn der Zug ausfällt, spät ist oder die Strecke gestört ist; zuerst nur als Vorwarnung, erst kurz vor der Abfahrt entscheidet die erwartete Verspätung (ab 20 Minuten Plan B, sonst „Zug nehmen“); ein Modell wertet die Züge rund um deinen aus und unterscheidet „ein Zug hängt“ von „Strecke gestört“; mit QR-Code zur Verbindungssuche der Bahn (Navigator); Alternativen mit Risikozuschlag, wenn die Strecke ab ihrem Einstieg gestört ist (die Zugkarte entfällt währenddessen) | an |
| Sperrungen im Voraus | Findet Sperrungen eines Bahnhofs auf dem Weg deines Zuges schon Tage vorher (Feed der Verbundauskunft, auch Vorankündigungen und Meldungen der Bahn; streng gefiltert, nur Bahnhöfe der Strecke, nur echte Sperrungen). Ab 18 Uhr am Vorabend steht die Plan-B-Karte mit dem spätesten Aufbruch am Morgen da, im Nachtbild ein Hinweis; gilt für den festen Pendelzug und für Zugfahrten aus dem Kalender. Verbindungen über den gesperrten Bahnhof werden aussortiert; ist keine sicher, verweist die Karte auf die Suche der Bahn. Bei geplanten Baumaßnahmen gilt die Mobilitätsgarantie nicht, die Karte nennt sie deshalb nie. Eine bekannte Sperrung lässt sich zusätzlich von Hand eintragen | an Die Wochenvorschau nennt die Sperrung samt den betroffenen Fahrten; nach dem Ende der Sperrung steht ab dem Vorabend des ersten Pendeltags eine grüne Karte „… wieder offen“. |
| Nachrichten am Morgen | Schlagzeilen im Zeitfenster am Morgen, optional eine Schlagzeile aus Frankreich | an |
| Wäsche-Karte | Hinweis, ob Wäsche draußen trocknet | an |
| Statusanzeige | Roter Punkt im Kopf, wenn eine Datenquelle ausfällt; fällt nur das Wetter aus, bleibt das zuletzt gute Wetter stehen („Wetter seit … · Daten von …“); fällt alles aus, zeichnet das Dashboard mit den zuletzt guten Daten weiter („Keine Verbindung seit …“) | an |

### Wetterkarten (erscheinen nur bei Bedarf)

Regenradar, Schnee-Karte, Luftqualität, Pollenflug, Lauf-Fenster, „Kurz raus“ (Lücke zwischen zwei Terminen bei trockenem, hellem Wetter), Wetterumschwung (Karte etwa eine Stunde vorher, wenn die Temperatur binnen drei Stunden um mindestens 6 Grad springt oder die Böen deutlich anziehen), Glätte-Hinweis fürs Rad, Fotowetter (Neuschnee, Nebel, Raureif, Abendrot), ungewöhnliche Wärme oder Kälte, Wetter-Meilensteine (erster Frost, erster Sommertag …) und Warnungen des Bevölkerungsschutzes (NINA) als rotes Band.

### Besondere Bilder

| Bild | Wann |
|---|---|
| Nachtbild (Bonner Silhouette, Rhein auf Pegel Bonn, lebende Stadt; nur bei Wetter-Orten um Bonn, sonst als Text) | 23–6 Uhr |
| Wochenvorschau (freie Abende, Auslastung, Laufen, Sperrung auf dem Weg des Zuges, Zustand des Pi) | Sonntagabend |
| Monatsbild | am Monatsersten, 6–10 Uhr |
| Festbilder (Weihnachten, Silvester, Neujahr, Geburtstag) | an den Festtagen |
| Urlaubsbild (Abfahrtstafel mit Zielwetter) | bei mehrtägigem Urlaubstermin |
| Grußkarte (persönliche Nachricht mit Katze, einmalig oder jedes Jahr) | am gewählten Tag, oben in der Terminliste |
| Sonntagscomic | sonntags ohne Termine |

Das Nachtbild zeigt je nach Himmelslage Sternschnuppen, Mondfinsternisse, helle Planeten, ISS-Überflüge und Polarlicht.

### Zugaben

Eine kleine **Katze** wählt bei jeder Aktualisierung einen anderen Platz und passt sich Wetter, Tageszeit und Anlass an. Dazu ein paar Überraschungen.

### Mit dem Zusatzdienst „Tasten“

Wartung „Systemdiagnose“ mit Protokoll (D, dann B) und Telemetrie (D, dann C), Neuzeichnen (A), Wetterseite (B), Abfahrtsseite (C kurz) und ruhiges Bild „Tageskunst“ (C lang). Lange Drücke starten Update (A) und Herunterfahren (D). Siehe die README des Tasten-Pakets.

## Voraussetzungen

- Raspberry Pi mit Inky Impression 7,3″ und installiertem InkyPi
- Nextcloud-Konto mit App-Passwort für den Kalender (nur für die Termine)
- Internetzugang des Pi; alle Datenquellen sind kostenlos und brauchen keinen Schlüssel (außer dem Nextcloud-Passwort und optional einem API-Schlüssel für den Zug)

## Installation

### Variante A: mit signierten Updates (empfohlen)

Das Repo ist öffentlich, und InkyPi läuft als root. Deshalb kommt auf den Pi nur ein Stand, den du **mit deinem eigenen SSH-Schlüssel signiert** hast (Git-Tag `v<Version>`). Der Pi kennt nur den öffentlichen Teil des Schlüssels und prüft vor jeder Installation die Unterschrift. Das gilt für Dashboard, Ausschaltbild und Tasten-Dienst, von Hand wie nachts.

**1. Einmalig auf deinem Rechner**

```bash
ssh-keygen -t ed25519 -C "InkyPi-Freigabe" -f ~/.ssh/inkypi_freigabe     # mit Passphrase
git clone https://github.com/<github-konto>/InkyPi_Dashboard ~/InkyPi_Dashboard
git clone https://github.com/<github-konto>/InkyPi_Ausschaltbild ~/InkyPi_Ausschaltbild   # optional
git clone https://github.com/<github-konto>/inkypi_tasten ~/inkypi_tasten                 # optional
cat ~/.ssh/inkypi_freigabe.pub        # diese Zeile brauchst du gleich auf dem Pi
```

Der Freigabe-Schlüssel ist ein eigener Schlüssel, nicht dein Login-Schlüssel. Der private Teil bleibt auf deinem Rechner; mach eine Sicherungskopie.

**2. Eine Version freigeben** (nach jeder Änderung)

```bash
cd ~/InkyPi_Dashboard && git pull --ff-only && bash aktualisierung/freigeben.sh
cd ~/InkyPi_Ausschaltbild && git pull --ff-only && bash ~/InkyPi_Dashboard/aktualisierung/freigeben.sh .
cd ~/inkypi_tasten && git pull --ff-only && bash ~/InkyPi_Dashboard/aktualisierung/freigeben.sh .
```

Das Skript zeigt Version, Commit und Änderungen seit der letzten Freigabe, fragt nach, signiert das Tag, prüft die Unterschrift und schiebt es zu GitHub. Die Version kommt aus dem Code; jede Nummer lässt sich nur einmal freigeben.

**3. Einmalig auf dem Pi**

```bash
git -c advice.detachedHead=false clone --branch v<Version> https://github.com/<github-konto>/InkyPi_Dashboard ~/inkypi-dashboard
cd ~/inkypi-dashboard
echo '<name> namespaces="git" ssh-ed25519 AAAA… InkyPi-Freigabe' > /tmp/freigabe     # deine .pub-Zeile
git -c gpg.ssh.allowedSignersFile=/tmp/freigabe verify-tag v<Version>               # muss „Good "git" signature“ melden
sudo bash aktualisierung/install.sh --schluessel "ssh-ed25519 AAAA… InkyPi-Freigabe"
sudo inkypi-update
```

Erst selbst prüfen, dann installieren: `install.sh` kommt aus demselben Klon wie der Code, die Prüfung mit `verify-tag` ist deshalb die eigentliche Sicherung. Der Klon wird danach nicht mehr gebraucht.

### Variante B: von Hand

Ordner `tagesdashboard/` nach `InkyPi/src/plugins/tagesdashboard/` kopieren (vorhandenen ersetzen) und `sudo systemctl restart inkypi.service`.

Nicht über den Plugin Manager aktualisieren: Er lädt `main` ohne Prüfung. Das Dashboard wird dort deshalb nicht angeboten.

## Einrichtung

1. In InkyPi das Plugin **Tagesdashboard** öffnen. Die Einstellungen sind in Gruppen gegliedert (Einrichtung, Wetter, Termine und Wege, Morgens und abends, Übersichten und Nacht, Anlässe und Katze, System). Jeder Abschnitt ist eine zugeklappte Zeile mit Kurzstatus; ein Tipp öffnet ihn. Kurze Erklärungen stehen hinter einem kleinen „i“.
2. **Wetter-Ort:** Ort oder Koordinaten eintragen. Die Ortssuche trägt auch das **Bundesland** ein (Feiertage im Monatsbild, Schwelle für Polarlicht, Schnee-Orte im Umland). Einige Standardwerte gibt es nur für Bonn (Zug, Ziele der Seite „Abfahrt“, lokale Nachrichten, Luft-Messstation, Pollen-Teilregion, Warnregion, Livestream); anderswo bleiben diese Felder leer, und die Funktion ist aus, bis du etwas einträgst.
3. **Nextcloud:** Adresse (`https://…`), Benutzername und App-Passwort. Das Passwort wird als Schlüssel in InkyPi gespeichert, dessen Name mit `NEXTCLOUD_` oder `NC_` beginnen muss. `http://` und abgeschaltete Zertifikatsprüfung gehen nur im Heimnetz.
4. **Einstellungen speichern.** Nach einem Update musst du nichts neu speichern, außer der Changelog nennt es ausdrücklich.
5. Optional: Anfahrt (Startort, „Eigene Orte“ wie `Rathaus = Beispielstraße 1, 12345 Musterstadt`), Zug (Strecke, Ausstieg, Wochentage) oder Zugfahrten aus dem Kalender (Vorlauf, Puffer), Geburtstage, Grußkarten (Anlass, Datum, Nachricht bis 160 Zeichen), Warnungen (Regionalschlüssel deines Kreises), Laufbuch.

**Laufbuch (optional):** Eine Textdatei in der Nextcloud (Standard `InkyPi/laufen.txt`), eine Zeile je Lauf `Datum;Kilometer;Minuten`, z. B. `2026-11-22;5,2;31`. Ein iPhone-Kurzbefehl kann die Zeile anhängen (Datum und Eingaben abfragen, Text zusammensetzen, „An Textdatei anhängen“). Zeilen mit `#` sind Kommentare.

**Schärfe:** Für ein schärferes Bild Bildeinstellungen in InkyPi auf 1,0, `inky_saturation` höchstens 0,5 und in `/etc/fonts/local.conf` den Autohinter aktivieren; „Schärfer auf Inky-Displays“ steht im Abschnitt Nextcloud unter „Erweitert“.

## Bedienung

Mit dem Zusatzdienst **Tasten** (eigenes Paket):

| Taste | Kurz | Lang (5 s) |
|---|---|---|
| A | Sofort neu zeichnen, ohne Cache | Update jetzt |
| B | Wetterseite „Wetter groß“ | – |
| C | Seite „Abfahrt“ | Ruhiges Bild „Tageskunst“ |
| D | Wartung „Systemdiagnose“: Hardware, Selbsttest, Updates, letzter Fehler, Adresse der Weboberfläche | Pi herunterfahren |

In der Wartung öffnet **B** das **Protokoll** (Tasten-Dienst ab 1.6): die Zeilen von InkyPi und dem Tasten-Dienst der letzten 24 Stunden. Dort wechselt B zwischen „Alles“ und „Warnungen/Fehler“, C blättert zu älteren Zeilen, D führt zurück. **C** öffnet die **Telemetrie** (Tasten-Dienst ab 1.7), einen Schaltplan vom Abruf bis zum fertigen Bild: Antwortzeiten der Datenquellen, Takt und Drosselung des Prozessors, die auf die SD-Karte geschriebene Menge, Dauer des letzten Bilds nach Arbeitsschritten und die Zahl der Bildwechsel. Darunter stehen Kurven von Temperatur, Last und Arbeitsspeicher über 24 Stunden mit Skala. Dort führt C zurück zur Wartung, B ins Protokoll, D schließt. Unten im Bild steht immer, was die Tasten gerade tun. Das Protokoll blendet nichts aus, auch keine Orte und Adressen. Wer das Display an einem öffentlichen Platz aufhängt, sollte das wissen.

Eine Seite endet mit erneutem Druck derselben Taste (oder A/B/C/D), Wartung, Protokoll und Telemetrie nach 3 Minuten. Nachts tun die Tasten nichts. Ohne den Zusatzdienst zeichnet das Dashboard wie gewohnt.

## Signierte Updates

- **Nachts** (3:30–3:50 Uhr) prüft der Pi, ob es eine neuere Freigabe gibt. War er aus, wird nicht nachgeholt.
- **Weboberfläche:** Einstellungen → Abschnitt **Updates** zeigt installierte Version, bereitliegende Freigabe und letzten Lauf; **Jetzt prüfen und installieren** startet denselben Lauf wie `sudo inkypi-update`.
- **Von Hand:**

  | Befehl | Wirkung |
  |---|---|
  | `sudo inkypi-update` | sofort aktualisieren |
  | `sudo inkypi-update --pruefen` | nur nachsehen |
  | `sudo inkypi-update --verlauf` | letzte Einträge |
  | `sudo inkypi-update --nur tagesdashboard --version v<Version>` | bewusst eine ältere Freigabe |

- **Geprüft wird:** gültige Unterschrift deines Schlüssels, Name im Tag passt zum Repo, Version im Code passt zum Tag, neuer als installiert. Ein Tag, das das nicht erfüllt, wird übersprungen und im Verlauf gemeldet.
- **Installation:** Der freigegebene Commit wird entpackt, vorab geladen, gegen den alten Ordner getauscht, InkyPi neu gestartet und einmal gezeichnet. Klappt das nicht, kommt der alte Stand zurück. Nachts gibt es höchstens drei Versuche je Version.
- **Nachts aus:** `sudo systemctl disable --now inkypi-update.timer` (wieder an: `enable --now`).
- **Schlüssel ersetzen:** neuen Schlüssel anlegen, dann auf dem Pi `sudo bash aktualisierung/install.sh --schluessel "…" --schluessel-ersetzen` aus einem Klon, der mit dem neuen Schlüssel freigegeben ist.
- **Entfernen:** `sudo bash /pfad/zum/klon/aktualisierung/uninstall.sh` (Dashboard, Ausschaltbild und Tasten bleiben installiert).

## Datenquellen und Lizenzen

**Lizenz dieses Projekts:** [MIT](LICENSE). Die Datenquellen unten haben jeweils eigene Bedingungen.

| Zweck | Quelle | Schlüssel nötig |
|---|---|---|
| Wetter, Radar, Stundenwerte | DWD über [Bright Sky](https://brightsky.dev) | nein |
| Schnee (Menge, Grenze, Höhe) | ICON-Modell des DWD über [Open-Meteo](https://open-meteo.com) | nein |
| Klimavergleich | DWD Climate Data Center | nein |
| Pollenflug | DWD Pollenflug-Gefahrenindex | nein |
| Warnungen | NINA (Bundesamt für Bevölkerungsschutz) | nein |
| Luftqualität | [sensor.community](https://sensor.community) (ODbL), Umweltbundesamt | nein |
| Termine | Nextcloud (CalDAV) | App-Passwort |
| Zug, Streckenmeldungen | VRR Open Service über [opendata-oepnv.de](https://www.opendata-oepnv.de/ht/de/api) | optional |
| Zugfahrten aus dem Kalender | Kalendertermin aus dem DB Navigator (Nextcloud), Live-Daten wie beim Zug, Weg zum Bahnhof über [Transitous](https://transitous.org) | nein |
| Anfahrt, Abfahrtsseite | [Transitous](https://transitous.org) (DELFI-Fahrplan) | nein |
| Kartenausschnitt der Abfahrtsseite | Kacheln von [OpenStreetMap](https://www.openstreetmap.org/copyright) (© OpenStreetMap-Mitwirkende, ODbL) | nein |
| Rheinpegel | PEGELONLINE (Wasserstraßen- und Schifffahrtsverwaltung) | nein |
| ISS-Bahndaten | Celestrak | nein |
| Polarlicht | NOAA Space Weather Prediction Center | nein |
| Sonntagscomic | [xkcd](https://xkcd.com) (CC BY-NC 2.5, Randall Munroe) | nein |
| Sternschnuppen | International Meteor Organization (feste Tabelle) | nein |

Wartung, Protokoll und Telemetrie nutzen die mitgelieferte Schrift DejaVu Sans Mono (freie Lizenz, siehe `tagesdashboard/render/fonts/DejaVu-LICENSE.txt`).

Mondfinsternisse und helle Planeten stammen aus von Hand recherchierten Tabellen und müssen nach ihrem Ende aufgefrischt werden. Luftqualität: „Umweltbundesamt mit Daten der Messnetze der Länder und des Bundes“.

## Fehlersuche

| Beobachtung | Hinweis |
|---|---|
| Roter Punkt im Kopf | Datenquelle nicht erreichbar; Name steht daneben, nach etwa 2 Stunden mit Uhrzeit |
| Bild ändert sich nicht | Das Dashboard zeichnet nur im eingestellten Abstand neu (Abschnitt „Aktualisierung“); die Wartung (D) zeigt letzte und nächste Zeichnung |
| Neue Nextcloud-Adresse wird nicht angenommen | Erst speichern, dann aktualisieren; nach einem Umzug `sudo rm /usr/local/inkypi/src/config/nextcloud_pin.json` und neu speichern |
| Seite „Abfahrt“ ohne Kartenausschnitt | Kacheln nicht ladbar: `journalctl -u inkypi.service | grep Kachel`; der Pi braucht Zugriff auf `tile.openstreetmap.org`; geladene Kacheln liegen 30 Tage in `kartenkacheln/` |
| Hauptbild erscheint langsam | Zeiten im Log: `journalctl -u inkypi.service \| grep "Dashboard: Zeiten"` (Daten = Netz, Bild, Farbwandlung) |
| Seite „Abfahrt“ erscheint langsam | Zeiten im Log: `journalctl -u inkypi.service \| grep "Weiter: Zeiten"` (Daten = Netz, Karte, Bild, Farbwandlung) |
| Zugkarte einer Kalenderfahrt erscheint nicht | Termin muss in der Beschreibung entweder eine Zeile mit Zugnummer (`ICE 316`) und darunter `Ab 9:43 <Bahnhof>` haben (Export aus dem DB Navigator) oder die Zeilen `Zug: RB48` und `Abfahrt: <Bahnhof> um 11.12.2026, 08:54`; `journalctl -u inkypi.service \| grep Reise` zeigt erkannte Fahrten mit dem Beginn der Karte |
| Welche Funktionen laufen wirklich? | Auf dem Pi `bash pi_pruefliste.sh 7` (Ordner `aktualisierung/`): je Funktion „läuft“, „FEHLER“, „unklar“ oder „keine Spur“ aus dem Journal der letzten 7 Tage |
| Update wird nicht installiert | `sudo inkypi-update --verlauf` und `journalctl -u inkypi-update.service` |
| Akzente falsch („Ã©“) | Das Dashboard setzt UTF-8 selbst; Plugin auf aktuellen Stand bringen |

**Logs:** `journalctl -u inkypi.service | grep <Stichwort>` mit einem der Stichwörter `Status`, `Plan B`, `Sperrung`, `Kurz raus`, `Zielort`, `Reise`, `Schnee`, `Klima`, `Warnungen`, `Laufbuch`, `Pegel`, `Feierabend`, `xkcd`, `Pi-Updates`.

**Zustandsdateien** (neben InkyPis `device.json`): `tasten_zustand.json`, `tagesdashboard_klima.json`, `tagesdashboard_pi.json`, `tagesdashboard_apt.json`, `nextcloud_pin.json`; Ordner `kartenkacheln/` (Kartenkacheln der Abfahrtsseite, darf gelöscht werden).

### Hilfe, Fehler melden und Mitmachen

- **Fehler oder Frage:** Eröffne ein [Issue](../../issues). Hilfreich sind die Version (`tagesdashboard/plugin-info.json`), ein Screenshot und die passenden Zeilen aus `journalctl -u inkypi.service` (ohne Passwörter und Termintitel).
- **Verbesserungen:** Vorschläge und Pull Requests sind willkommen. Bitte vorher kurz ein Issue anlegen. Texte auf dem Display und in den Einstellungen bleiben deutsch, das Bild muss auf dem 7,3″-Display (Spectra 6) lesbar bleiben: Schrift Jost in 600, kein grauer Text, nur Displayfarben.
- **Sicherheitslücken:** Bitte nicht öffentlich melden, sondern über „Report a vulnerability“ im Reiter „Security“ des Repos (falls dort noch nicht aktiviert: Issue ohne Details anlegen und um einen privaten Weg bitten). Besonders sensibel sind das Nextcloud-Passwort und der Update-Weg.
- **Dank:** an [InkyPi](https://github.com/fatihak/InkyPi), an Pimoroni für das Inky Impression und an alle Anbieter offener Daten in der Tabelle oben.

## Screenshots

Alle Bilder in `docs/` entstehen mit simulierten Daten (Beispieltermine, Beispielverbindungen).

| Bild | Zeigt |
|---|---|
| `entschlackt_*` | Normale Ansicht, quer und hochkant |
| `planb_*` | Plan B beim Zug: Vorwarnung und Ausweichverbindung |
| `rand_*` | Schmaler Rand, Kleidungsempfehlung |
| `feierabend_*` | Feierabend-Zeile |
| `radar_*`, `schnee_*`, `luft_*`, `strecke_*` | Regenradar, Schnee, Luftqualität, Streckenmeldungen |
| `klima_*`, `gestern_*` | Klimaeinordnung, Vergleich zu gestern |
| `unterwegs_*` | Lauf-Fenster und Glätte-Karte |
| `warnung_*` | NINA-Warnband |
| `anfahrt-*` | Anfahrt mit Bus, Rad, Verspätung |
| `zielort_*` | Wetter am Zielort |
| `urlaub_*`, `wahlkampf_*` | Urlaubsbild, Wahlkampf-Karte |
| `gruss_*` | Grußkarte mit Katze |
| `livestream_*` | QR-Code zum Livestream einer Sitzung |
| `woche_*`, `abende_*`, `pi_*`, `monat_*` | Wochenvorschau, freie Abende, Zustand des Pi, Monatsbild |
| `advent_*`, `fest-*` | Adventskranz, Festbilder |
| `comic_*` | Sonntagscomic |
| `stadt_*`, `gipfel_*`, `schnee_nacht_*`, `pegel_*`, `iss_*`, `polarlicht_*` | Nachtbild-Varianten |
| `katze_*`, `gaeste_*` | Katze: Posen, Anlässe, Gäste |
| `status_*` | Statusanzeige |
| `wartung_*`, `protokoll_*`, `telemetrie_*` | Wartung „Systemdiagnose“, Protokoll und Telemetrie |
| `nachrichten-frankreich_*` | Morgen-Schlagzeilen |

Ältere Bilder zeigen noch frühere Stände (z. B. breiteren Rand vor 1.48).
