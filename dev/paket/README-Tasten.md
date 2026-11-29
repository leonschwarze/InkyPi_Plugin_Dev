# Tasten für InkyPi (Inky Impression 7,3″) – Version 1.2

Der Inky Impression hat vier Tasten (A bis D) an der linken Seite. InkyPi selbst kennt sie nicht. Dieser kleine Dienst läuft **neben** InkyPi, liest die Tasten und spricht InkyPi über dessen Weboberfläche an – genauso wie der Knopf „Display“ dort. Das Display gehört weiter InkyPi.

| Taste | kurz drücken (unter 1 s) | 5 Sekunden halten |
|---|---|---|
| **A** | **Jetzt neu zeichnen** – das Dashboard zeichnet mit frischen Daten, ohne seinen Bild-Cache (dauert etwa eine Minute) | **Update jetzt** – startet das signierte Update (`inkypi-update`), dasselbe wie der Knopf in den Einstellungen |
| **B** | **Wetterseite „Wetter groß“** – aktuelles Wetter, fünf Tage mit Regen, Sonne und Wind, dazu die Stunden bis morgen; noch einmal B schließt sie, sonst nach 3 Minuten | nicht belegt |
| **C** | **Ruhiges Bild** – Tageskunst (jeden Tag ein anderes Muster) mit Wetterkarte unten links; noch einmal C schließt es; es bleibt sonst stehen, bis das Nachtbild beginnt (Dienst 1.4) | nicht belegt |
| **D** | **Hilfsbild** – Belegung der Tasten, Version, Zustand des Pi; noch einmal D schließt es, sonst nach 3 Minuten | **Ausschalten** – fährt den Pi herunter (`systemctl poweroff`), das Ausschaltbild erscheint; die LED bleibt an |

- **Langer Druck:** Wer eine Taste länger als 1 Sekunde hält, sieht die **LED blinken** – das heißt „langer Druck läuft“. **Loslassen vor 5 Sekunden bricht ab**, es passiert nichts. Nach 5 Sekunden löst die Aktion aus, noch bevor man loslässt. Bei **A lang** blinkt die LED danach dreimal kurz (Update gestartet) oder zweimal lang (nicht gestartet: nicht eingerichtet oder läuft schon).
- **Nachts** (im Nachtbild des Dashboards) tun die Tasten nichts – auch nicht lang, damit nachts nichts versehentlich ausgelöst wird.
- Die **LED** des Boards leuchtet, solange das Display arbeitet. Tasten, die in dieser Zeit gedrückt werden, zählen nicht.
- Hilfsbild (D) gehört zum **Tagesdashboard ab Version 1.49** (die Adresse mit QR-Code und die Zusatzzeilen ab 1.50), die Wetterseite (B) ab **1.56**, das ruhige Bild (C) ab **1.57**. Ohne diese Versionen zeichnet A zwar das Display neu, aber aus dem Bild-Cache (also dasselbe Bild); B und C zeigen dann nur das normale Bild.
- **Seit 1.1 löst eine Taste beim Loslassen aus**, nicht mehr beim Drücken (sonst ließe sich „kurz“ nicht von „lang“ unterscheiden). Bei einem kurzen Tippen merkst du das nicht.

## Voraussetzungen

- Raspberry Pi mit Inky Impression 7,3″ und laufendem InkyPi (Weboberfläche auf Port 80), Tagesdashboard 1.57 (ruhiges Bild; Wetterseite ab 1.56, Hilfsbild ab 1.49).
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

Der Dienst darf dabei laufen. Die Ausgabe nennt, was passiert ist (`neu`, `hilfe-auf`, `hilfe-zu`, `wetter-auf`, `wetter-zu`, `update`, `nacht`, `frei`, …). **Vorsicht:** `--druck D --lang` fährt den Pi wirklich herunter.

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

Der Dienst schreibt eine kleine Datei `tasten_zustand.json` neben InkyPis `device.json` (Zähler „neu“ und Ende des Hilfsbilds) und stößt InkyPi an. Das Dashboard liest die Datei beim Zeichnen: Ein neuer Zähler überspringt den Bild-Cache, ein laufendes Hilfsbild wird statt des Dashboards gezeichnet.
