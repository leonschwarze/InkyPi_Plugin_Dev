# Tasten für InkyPi (Inky Impression 7,3″) – Version 1.7

Der Inky Impression hat vier Tasten (A bis D) an der linken Seite. InkyPi selbst kennt sie nicht. Dieser kleine Dienst läuft **neben** InkyPi, liest die Tasten und spricht InkyPi über dessen Weboberfläche an – genauso wie der Knopf „Display“ dort. Das Display gehört weiter InkyPi.

| Taste | kurz drücken (unter 1 s) | 5 Sekunden halten |
|---|---|---|
| **A** | **Jetzt neu zeichnen** – das Dashboard zeichnet mit frischen Daten, ohne seinen Bild-Cache (dauert etwa eine Minute) | **Update jetzt** – startet das signierte Update (`inkypi-update`), dasselbe wie der Knopf in den Einstellungen |
| **B** | **Wetterseite „Wetter groß“** – aktuelles Wetter, fünf Tage mit Regen, Sonne und Wind, dazu die Stunden bis morgen; noch einmal B schließt sie, sonst nach 3 Minuten | nicht belegt |
| **C** | **Abfahrt** – Verbindungen von zu Hause zu deinen Haltestellen und wann du zu den nächsten Terminen los musst (Tagesdashboard ab 1.64); noch einmal C schließt sie, sonst nach 3 Minuten | **Ruhiges Bild** – Tageskunst mit Wetterkarte, bleibt bis zum nächsten langen Druck auf C oder bis zur Nacht |
| **D** | **Wartung „Systemdiagnose“** – Hardware, Selbsttest, Updates, Adresse der Weboberfläche; noch einmal D schließt sie, sonst nach 3 Minuten | **Ausschalten** – fährt den Pi herunter (`systemctl poweroff`), das Ausschaltbild erscheint; die LED bleibt an |

**In der Wartung, im Protokoll** (seit 1.6, Tagesdashboard ab 1.119) **und in der Telemetrie** (seit 1.7, Tagesdashboard ab 1.121) haben B, C und D beim kurzen Druck eine andere Aufgabe; unten im Bild steht immer, welche:

| Taste | in der Wartung | im Protokoll | in der Telemetrie |
|---|---|---|---|
| **A** | neu zeichnen | neu zeichnen, schließt das Protokoll | neu zeichnen, schließt die Telemetrie |
| **B** | **Protokoll öffnen** (die Zeilen von InkyPi und dem Tasten-Dienst der letzten 24 Stunden) | Filter: alles oder nur Warnungen und Fehler | Protokoll öffnen |
| **C** | **Telemetrie öffnen** (Zeiten, 24-Stunden-Kurven, Prozessor, Zählwerk) | eine Seite älter, nach der ältesten wieder von vorn | zurück zur Wartung |
| **D** | schließen | zurück zur Wartung | schließen |

Jeder Druck im Protokoll gibt wieder 3 Minuten. Die langen Drücke bleiben überall gleich.

- **Langer Druck:** Wer eine Taste länger als 1 Sekunde hält, sieht die **LED blinken** – das heißt „langer Druck läuft“. **Loslassen vor 5 Sekunden bricht ab**, es passiert nichts. Nach 5 Sekunden löst die Aktion aus, noch bevor man loslässt. Bei **A lang** blinkt die LED danach dreimal kurz (Update gestartet) oder zweimal lang (nicht gestartet: nicht eingerichtet oder läuft schon).
- **Nachts** (im Nachtbild des Dashboards) tun die Tasten nichts – auch nicht lang, damit nachts nichts versehentlich ausgelöst wird.
- Die **LED** des Boards leuchtet, solange das Display arbeitet. Tasten, die in dieser Zeit gedrückt werden, zählen nicht.
- Die Seiten zeichnet das **Tagesdashboard**: Telemetrie ab Version **1.121**, Protokoll und Systemdiagnose ab Version **1.119** (die ältere Wartungsseite ab 1.49), Abfahrt (C) ab **1.64**, ruhiges Bild (C lang) ab **1.57**, Wetterseite (B) ab **1.56**. Reihenfolge beim Aktualisieren: erst das Dashboard, dann die Tasten. Ohne diese Versionen zeichnet A zwar das Display neu, aber aus dem Bild-Cache (also dasselbe Bild); B und C zeigen dann nur das normale Bild.
- **Seit 1.1 löst eine Taste beim Loslassen aus**, nicht mehr beim Drücken (sonst ließe sich „kurz“ nicht von „lang“ unterscheiden). Bei einem kurzen Tippen merkst du das nicht.

## Voraussetzungen

- Raspberry Pi mit Inky Impression 7,3″ und laufendem InkyPi (Weboberfläche auf Port 80), Tagesdashboard möglichst ab 1.119 (ältere Versionen: siehe oben).
- `gpiod` 2.x in InkyPis Python-Umgebung (`/usr/local/inkypi/venv_inkypi`): derselbe Weg wie beim Tastentest; fehlt es, meldet es die Prüfung bei der Installation.
- Der Tastentest (Leitungen 5, 6, 16, 24 und LED 13) war bei dir erfolgreich – das ist die Grundlage.

## Installieren

```bash
cd tasten
sudo bash install.sh
journalctl -u inkypi-tasten -f        # live mitlesen; Strg+C beendet nur das Mitlesen
```

`install.sh` kopiert alles nach `/usr/local/inkypi-tasten/`, prüft mit `--probe` (Einstellungen, Dashboard in der aktiven Playlist, GPIO-Chip) und startet den Dienst.

## Ohne Taste ausprobieren

```bash
sudo /usr/local/inkypi/venv_inkypi/bin/python /usr/local/inkypi-tasten/tasten.py --druck A    # wie Taste A
sudo /usr/local/inkypi/venv_inkypi/bin/python /usr/local/inkypi-tasten/tasten.py --druck D    # wie Taste D
sudo /usr/local/inkypi/venv_inkypi/bin/python /usr/local/inkypi-tasten/tasten.py --druck B    # wie Taste B (Wetterseite)
sudo /usr/local/inkypi/venv_inkypi/bin/python /usr/local/inkypi-tasten/tasten.py --druck A --lang   # wie A, 5 s gehalten (Update)
sudo /usr/local/inkypi/venv_inkypi/bin/python /usr/local/inkypi-tasten/tasten.py --probe      # Installationsprüfung
```

Der Dienst darf dabei laufen. Die Ausgabe nennt, was passiert ist (`neu`, `hilfe-auf`, `hilfe-zu`, `wetter-auf`, `wetter-zu`, `protokoll-auf`, `protokoll-filter`, `protokoll-aelter`, `update`, `nacht`, `frei`, …). **Vorsicht:** `--druck D --lang` fährt den Pi wirklich herunter.

## Wenn etwas nicht geht

- **Taste tut nichts:** `journalctl -u inkypi-tasten -n 50`. Steht dort „Nachtbild – nichts getan“, ist gerade Nacht (Standard 23:00–6:00 Uhr, einstellbar im Dashboard).
- **A lang tut nichts / LED zweimal lang:** `inkypi-update` ist nicht eingerichtet (siehe README des Updaters) oder es läuft schon ein Update. Das Journal sagt, welches von beiden.
- **A zeichnet dasselbe Bild:** Das Dashboard ist älter als 1.49 (Bild-Cache).
- **„Tasten-Leitungen konnten nicht angefordert werden“:** Läuft noch ein Tastentest oder ein zweiter Dienst? Beenden und neu starten.
- **„InkyPi nicht erreichbar“:** `systemctl status inkypi.service`.

## Updates

Mit dem signierten Updater des Dashboards (`inkypi-update`, siehe dessen README) kommt eine neue Version nur auf den Pi, wenn du sie freigegeben hast: In `VERSION` in `tasten.py` die Nummer erhöhen, pushen und im Klon `bash ~/InkyPi_Dashboard/aktualisierung/freigeben.sh .` ausführen (setzt das signierte Tag `v<Version>`). Der Pi holt es nachts oder mit `sudo inkypi-update --nur tasten`. Voraussetzung: Die Tasten sind schon installiert (siehe oben) und der Updater eingerichtet. Bis dahin geht weiter `git pull && sudo bash install.sh`.

## Entfernen

```bash
sudo bash uninstall.sh
```

## Wie es funktioniert

Der Dienst schreibt eine kleine Datei `tasten_zustand.json` neben InkyPis `device.json` (Zähler „neu“, Ende der offenen Seite, Filter und Seite des Protokolls, eigene Version) und stößt InkyPi an. Das Dashboard liest die Datei beim Zeichnen: Ein neuer Zähler überspringt den Bild-Cache, eine offene Seite wird statt des Dashboards gezeichnet. An der Version erkennt das Dashboard, ob es „B Protokoll“ und „C Telemetrie“ anbieten darf.
