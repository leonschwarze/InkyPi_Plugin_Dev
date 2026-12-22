# Changelog – Tagesdashboard

Alle Änderungen am Tagesdashboard, neueste Version oben. Jede Version nennt ihre Änderungen in festen Kategorien; leere Kategorien entfallen.

## Konventionen

**Kategorien** (immer in dieser Reihenfolge):

| Kategorie | Bedeutung |
|---|---|
| `FEATURE` | Neue Funktion oder neue sichtbare Darstellung |
| `BUGFIX` | Fehler behoben |
| `ÄNDERUNG` | Verhalten oder Aussehen einer bestehenden Funktion geändert |
| `SECURITY` | Sicherheit; nur neutral beschrieben |
| `DOKU` | Nur Dokumentation oder Hilfetexte |

**Aufbau je Version:**

```
## [Version] – Kurztitel
### FEATURE
- Eine Zeile je Änderung, im Präsens, mit Einstellungsort in Klammern.
### UPGRADE
- Einstellungsversion (cfgVersion), ob neu speichern nötig ist, was zu ersetzen ist.
```

`UPGRADE` ist keine Änderungskategorie, sondern der feste Schlussblock. Ohne Angabe gilt: Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`; gespeicherte Einstellungen bleiben erhalten.

---

## [1.122] – Telemetrie als Schaltplan
### ÄNDERUNG
- Die Telemetrie zeigt den Weg eines Bilds als Schaltplan in einem festen Raster: Datenquellen, Raspberry Pi, die Schritte Daten, Browser und Farben, dann das Display. Ausgefallene Quellen hängen an einer roten gestrichelten Leitung.
- Die Kurven für Temperatur, Last und Arbeitsspeicher haben links eine Skala und unten Uhrzeiten; die Warngrenzen (70 °C, 92 %) sind rot gestrichelt.
- Fehlt die Zeit des Displays noch, steht dort „–“. Der farbige Balken der Bild-Pipeline und die Balken der Antwortzeiten entfallen, die Zeiten stehen als Zahlen da.
### UPGRADE
- cfgVersion bleibt 41, kein neues Speichern nötig. Der Tasten-Dienst bleibt bei 1.7; der gesammelte Verlauf bleibt erhalten.

## [1.121] – Telemetrie in der Wartung
### FEATURE
- Neue Seite „Telemetrie“: In der Wartung (Taste D) öffnet C sie (Tasten-Dienst ab 1.7). Alle Werte sind gemessen; was der Pi nicht verrät, fehlt.
- Bild-Pipeline: Dauer des letzten Dashboard-Bilds als Balken, geteilt in Daten, Browser, Farben und Display, dazu das Mittel der letzten zehn Bilder.
- Verlauf 24 h: Kurven für CPU-Temperatur, Last und Arbeitsspeicher, Höchstwert je halbe Stunde.
- Antwortzeiten: wie lange die Datenquellen zuletzt brauchten, Fehler und langsamste zuerst.
- Prozessor: Takt, Kernspannung, Drosselung mit Grund (Hitze oder Strom), Regler.
- Zählwerk: Bildwechsel heute und seit dem Start, geschriebene Datenmenge auf der SD-Karte seit dem Start und pro Tag.
### UPGRADE
- cfgVersion bleibt 41, kein neues Speichern nötig. Erst das Dashboard aktualisieren, dann den Tasten-Dienst auf 1.7; mit älterem Dienst steht auf C weiter „Abfahrt“.
- Neue Datei `tagesdashboard_telemetrie.json` neben `device.json` (wenige Kilobyte, höchstens einmal je halbe Stunde geschrieben). Die Kurven füllen sich ab dem Update nach und nach.

## [1.120] – Zugbilanz schreibt den ganzen Tag mit, samt Ursachen
### FEATURE
- Die Zugbilanz fragt den Pendelzug an den gewählten Wochentagen auch von 4 Stunden vor bis 2 Stunden nach der Abfahrt ab, höchstens alle 10 Minuten und ohne das Bild zu ändern; sie läuft in einem eigenen Hintergrundlauf.
- Alle Züge Richtung Ausstieg schreibt sie jeden Tag von 4 bis 24 Uhr mit (höchstens alle 10 Minuten), jeweils mit ihren Ursachen: Verspätungsgründe, Qualitätsmeldungen und Störungstexte mit Uhrzeit der ersten Sicht und der Verspätung dabei.
- Je Fahrt merkt sie sich den Verlauf der Verspätung (Uhrzeit, Start, Ausstieg) und jede Meldung mit Uhrzeit der ersten Sicht, Art, Stufe und der Verspätung zu diesem Zeitpunkt, damit sich später die Wirkung von Ursachen und Störungsmeldungen auswerten lässt.
### UPGRADE
- cfgVersion bleibt 41, kein neues Speichern nötig. Die Dateien `tagesdashboard_zugbilanz.json` und `…_linie.json` wachsen; die Liniendatei hält 120 Tage (geschätzt unter 1 MB). Dazu etwa 4 Abrufe der Abfahrtstafel je 10 Minuten.

## [1.119] – Wartung als Systemdiagnose mit Protokoll
### FEATURE
- Protokoll auf dem Display: In der Wartung (Taste D) öffnet B die Zeilen von InkyPi und dem Tasten-Dienst der letzten 24 Stunden; B wechselt zwischen „Alles“ und „Warnungen/Fehler“, C blättert zu älteren Zeilen, D führt zurück (Tasten-Dienst ab 1.6).
- Selbsttest in der Wartung: Dienste, Zeitserver, WLAN-Signal, Stromversorgung, jede Datenquelle der letzten Runde und die Signatur mit `[ OK ]`, `[WARN]` oder `[FEHL]`.
### BUGFIX
- „Letzter Fehler“ nennt die Fehlermeldung selbst; bisher konnte dort nur „Traceback“ stehen.
### ÄNDERUNG
- Die Wartung heißt „Systemdiagnose“ und sieht aus wie ein Diagnoseprogramm: Balken für CPU, Last, Arbeitsspeicher und Speicherkarte, Kästen für Anzeige, Updates und Weboberfläche, unten eine Tastenleiste mit der jeweils gültigen Belegung. Alle Werte sind gemessen.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 41, Neuspeichern nicht nötig. Für das Protokoll zusätzlich den Tasten-Dienst 1.6 einspielen, am besten nach dem Dashboard; mit einem älteren Dienst zeigt die Tastenleiste weiter „Wetter groß“.

---

## [1.118] – Einstellungsseite: Kacheln, Icons und Schalter
### ÄNDERUNG
- Die Einstellungsseite zeigt jeden Abschnitt mit einem Icon; die Abschnitte einer Gruppe stehen als Kacheln mit Kurzstatus nebeneinander (Handy zwei, Desktop drei je Reihe), ein geöffneter Abschnitt nimmt die volle Breite ein.
- Die Häkchen sind Schalter. Die grauen Erklärtexte unter den Schaltern stehen hinter einem kleinen i und erscheinen erst per Tipp.
### UPGRADE
- Nur Darstellung der Einstellungsseite, keine neuen Einstellungen, `cfgVersion` bleibt 41, Neuspeichern nicht nötig, kein Neustart des Dienstes nötig. Updates laufen über das signierte Tag.

---

## [1.117] – Geschenkte Minuten: kein „Los jetzt“ zu spät
### BUGFIX
- „Los jetzt“ in der Zugkarte stand nach Ablauf der verschobenen Zeit bis zur Abfahrt, auch wenn der Zug nicht mehr zu schaffen war. Jetzt erscheint der grüne Hinweis nur, solange man mit Weg und 2 Minuten Reserve noch vor der Abfahrt am Bahnhof ist; danach verschwindet er ganz.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 41. Version 1.116 nicht freigeben, 1.117 ersetzt sie. Updates laufen über das signierte Tag.

---

## [1.116] – Geschenkte Minuten: bei Regen zu Fuß
### ÄNDERUNG
- Die Zeit zum Losgehen („Los erst 7:58 statt 7:54“) rechnet beim festen Zug bei Regen, Regenrisiko, Sturm oder Glätte auf dem Weg mit dem Fußweg statt dem Rad, weil die Busverbindung zum Bahnhof über staubelastete Straßen führt; die Zeile nennt dann „· zu Fuß“. Ist der Fußweg länger als 35 Minuten, gilt der ÖPNV-Weg („· ÖPNV“). Die Schwelle fürs Regenrisiko ist die der Anfahrt (Einstellungen → Anfahrt).
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 41. Updates laufen über das signierte Tag.

---

## [1.115] – Geschenkte Minuten
### FEATURE
- Ist der Pendelzug sicher verspätet, nennt die Zugkarte eine spätere Zeit zum Losgehen: „Los erst 7:58 statt 7:54“ in Grün. Sie gilt ab 6 Minuten Verspätung, 3 Minuten bleiben als Reserve, falls der Zug wieder aufholt. Der Weg zum Bahnhof wird beim festen Zug mit dem Rad gerechnet (Radroute, sonst Luftlinie), plus 5 Minuten Puffer; bei Zugfahrten aus dem Kalender gilt der Weg, der schon fürs Zugfenster berechnet wurde. Holt der Zug auf, springt die Zeit beim nächsten Zeichnen zurück. Bei Ausfall, Teilausfall und Plan B erscheint die Zeile nicht (Einstellungen → Zug → „Geschenkte Minuten“).
### UPGRADE
- `cfgVersion` 41 (neuer Schalter, Standard an). Neu speichern ist nicht nötig. Updates laufen über das signierte Tag.

---

## [1.114] – Zugbilanz in der Zugkarte
### FEATURE
- Die Zugkarte nennt eine Auffälligkeit aus den gesammelten Tagen, zum Beispiel „Di oft spät · meist +9 min“ in Rot. Sie erscheint nur, wenn mindestens 3 der letzten 8 gleichen Wochentage spät (ab 5 min) oder ausgefallen waren, und erst ab 5 Vergleichstagen; Sperrtage zählen nicht mit. Sonst bleibt die Karte unverändert.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 40. Bis genug Tage gesammelt sind, sieht das Bild genau aus wie vorher. Updates laufen über das signierte Tag.

---

## [1.113] – Trocken ankommen
### FEATURE
- Die Aufbruch-Karte nennt eine frühere Zeit, wenn der geplante Weg laut Regenradar im Regen läge und ein früherer Aufbruch trocken bleibt: „Geh 7:44“ mit der durchgestrichenen geplanten Zeit, darunter der Weg und der Regenbeginn. Bei Bus und Bahn zählen Fußweg und Warten an der Haltestelle sowie der Fußweg am Ziel, die frühere Verbindung kommt aus derselben Auskunft; beim Rad der ganze Weg. Der Hinweis erscheint nur, wenn der Weg mindestens 3 Minuten nass wäre und höchstens 25 Minuten früher reicht (Einstellungen → Anfahrt → „Trocken ankommen“).
- Die Zeile am Termin zeigt dieselbe frühere Zeit.
### UPGRADE
- `cfgVersion` 40 (neuer Schalter, Standard an). Neu speichern ist nicht nötig. Braucht Anfahrt und Regenradar. Updates laufen über das signierte Tag.

---

## [1.112] – Zugbilanz sammelt still mit
### FEATURE
- Das Dashboard schreibt im Zugfenster mit, wie pünktlich dein Zug war: Verspätung am Start und am Ausstieg, Ausfall, Gründe der Meldungen. Zusätzlich merkt es sich die Züge in dieselbe Richtung (Linie, Verspätung, Ausfall). Die Daten bleiben auf dem Gerät. Eine Anzeige gibt es noch nicht; sie folgt, wenn genug Tage gesammelt sind.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 39. Das Bild bleibt unverändert. Updates laufen über das signierte Tag.

---

## [1.111] – Kalender lädt schneller
### ÄNDERUNG
- Das Dashboard merkt sich die Kalenderliste der Nextcloud (Adressen, Namen, Farben) bis zu einer Stunde und spart damit drei Anfragen je Bild. Termine werden weiterhin jedes Mal frisch geladen.
- Neue Kalender und geänderte Farben erscheinen nach spätestens einer Stunde, über „Jetzt aktualisieren“ oder Taste A sofort.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 39. Updates laufen über das signierte Tag.

---

## [1.110] – Strengere Prüfung von Eingaben
### BUGFIX
- Sehr lange Texte in Terminen (Titel, Ort, Beschreibung) werden gekürzt und können die Aktualisierung nicht mehr ausbremsen.
### SECURITY
- Nachrichten-Feeds werden nur noch über https und von öffentlichen Servern geladen, mit begrenzter Größe und höchstens drei Weiterleitungen.
- Zwischenspeicher der ISS-Bahndaten und Bahnhofssuche prüfen ihre Eingaben strenger; Adressen aus Nextcloud-Antworten müssen zum eigenen Server gehören.
### ÄNDERUNG
- Eigene Feed-Adressen ohne https oder im Heimnetz werden nicht mehr abgerufen.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 39. Updates laufen über das signierte Tag.

---

## [1.109] – Schnelleres Hauptbild
### ÄNDERUNG
- Das Hauptbild fragt seine Datenquellen gleichzeitig ab statt nacheinander: zuerst Wetter, Kalender, Nachrichten, Regenradar und Pollen, danach Anfahrt, Luft, Sperrungen und Zug. Auch die einzelnen Kalender, Nachrichten-Feeds und Bahnhofstafeln laufen nebeneinander. Bild und Statusanzeige bleiben gleich.
- Der große Feed der VRR-Auskunft wird für Sperrungen und Streckenmeldungen nur noch einmal geladen und ausgewertet.
- Die Tageswerte des Deutschen Wetterdienstes für die Klimaeinordnung werden mit weniger Rechenaufwand eingelesen.
- Neue Zeile im Journal mit den Teilzeiten jedes Hauptbilds: `journalctl -u inkypi.service | grep "Dashboard: Zeiten"`.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 39. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`; Updates laufen über das signierte Tag.

---

## [1.108] – Urlaubsbild wartet auf die Zugabfahrt
### ÄNDERUNG
- An einem Urlaubstag mit Zugfahrt im Kalender (Zugfahrten aus dem Kalender) bleibt das normale Bild samt Zugkarte stehen, bis der Zug abgefahren ist; erst danach erscheint das Urlaubsbild. Bei mehreren Fahrten am Tag zählt die letzte noch ausstehende.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 39. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`; Updates laufen über das signierte Tag.

---

## [1.107] – Debug-Modus im Bereich System
### FEATURE
- Im Debug-Modus lässt sich das Journal herunterladen (2 Stunden, 24 Stunden, 3 Tage), über den vorhandenen Download von InkyPi.
### ÄNDERUNG
- Der Schalter „Ausführlich protokollieren“ heißt jetzt „Debug-Modus“ und steht als eigene Karte im Bereich „System“ (vorher unter Nextcloud → Erweitert). Schlüssel und Wirkung sind unverändert.
### UPGRADE
- `cfgVersion` bleibt 39, neu speichern ist nicht nötig; die gespeicherte Einstellung gilt weiter. Nur Ordner `tagesdashboard/` ersetzen (Oberfläche, kein Neustart nötig); Updates laufen über das signierte Tag.

---

## [1.106] – Plan B: „Was jetzt gilt“ und drei Verbindungen
### FEATURE
- Die volle Plan-B-Karte zeigt bis zu drei Verbindungen (statt zwei) und darüber den Block „Was jetzt gilt“: Bei Regionalzügen „Mobilitätsgarantie greift“ (IC/ICE ohne Aufpreis nutzbar), bei Fernzügen „Zugbindung aufgehoben“ (das Ticket gilt in allen Fernzügen der Strecke), jeweils ab 20 Minuten Verspätung am Ziel oder bei Ausfall. Bei geplanten Sperrungen steht kein Block, weil dort keine Garantie gilt.
### ÄNDERUNG
- Während die volle Plan-B-Karte steht, blendet die normale Ansicht die Terminliste aus; Vorwarnung und „Zug nehmen“ lassen sie stehen. Die Karte ist neu aufgebaut: Rechte-Block zuerst, dann die Verbindungen, unten spätester Aufbruch und QR-Code (quadratisch, ganze Pixel je Modul); hochkant steht der Code neben den Verbindungen. Die Unterschrift unter dem QR-Code entfällt.
- Der Hinweis „Zug nehmen“ nennt bei Fernzügen „Zugbindung erst ab 20 min“ statt „Garantie“.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 39. Ordner `tagesdashboard/` ersetzen; Updates laufen über das signierte Tag.

---

## [1.105] – Ausführliches Protokoll
### FEATURE
- Neuer Schalter „Ausführlich protokollieren“ (Einstellungen → Erweitert, Standard aus). Mit ihm schreibt das Dashboard Begründungen der Entscheidungen ins Journal, jeweils als Zeile mit „Warum“: bei der Anfahrt, warum Rad oder ÖPNV (mit Grund und Radzeiten) und wie viele Ketten es gibt, bei der Katze die Anlässe und was gewonnen hat, beim Zug, ob das Fenster aktiv ist, und nach jedem Zeichnen, welche Karten fehlen (aus in den Einstellungen oder Bedingung nicht erfüllt). Suchen mit `journalctl -u inkypi.service | grep Warum`. Ohne Termintitel und Adressen.
- Auch ohne den Schalter steht nach jedem gezeichneten Bild eine Übersichtszeile im Journal („Bild: Ansicht normal · Karten: Zug, Laufen · Katze: zeitung“). `grep "Bild:"`.
### UPGRADE
- `cfgVersion` 39. Einstellungen einmal öffnen und speichern, damit der neue Schalter in der gespeicherten Konfiguration steht; bis dahin gilt „aus“. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`; Updates laufen über das signierte Tag.

---

## [1.104] – Anfahrt im Journal
### ÄNDERUNG
- Die Anfahrt schreibt je Terminkette eine Zeile ins Journal („Anfahrt: Kette mit 2 Termin(en), Rad, erster Aufbruch 17:40, längster Weg 22 min“, bei Bus und Bahn mit Grund, etwa „ÖPNV (regen)“). Bisher blieb eine Radfahrt ohne Spur. Ohne Titel und Orte; auf dem Bild ändert sich nichts.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 38. Ordner `tagesdashboard/` ersetzen; Updates laufen über das signierte Tag.

---

## [1.103] – Anfahrt: richtiger Ort bei Name und Adresse
### BUGFIX
- Steht im Ortsfeld eines Termins zuerst ein Name und in der nächsten Zeile die Adresse („Nova Mowa“ / „Paulstraße 5, 53111 Bonn“), sucht die Anfahrt zuerst die Adresszeile und nicht mehr den ganzen Text. Vorher konnte der Name die Ortssuche auf eine gleichnamige Straße in einer anderen Stadt lenken, und die Anfahrt zeigte Wege über Stunden.
- Nennt der Ort Bonn oder eine Bonner Postleitzahl und liegt kein Treffer im Umkreis von 40 km, gibt es keinen Ort statt eines weit entfernten falschen Treffers (Log „kein Treffer in 40 km um Zuhause“). Für diesen Termin steht dann keine Anfahrtszeile.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 38. Ordner `tagesdashboard/` ersetzen; Updates laufen über das signierte Tag.

---

## [1.102] – Plan B in zwei Stufen
### FEATURE
- Plan B warnt zuerst nur vorsichtig und entscheidet erst kurz vor der Abfahrt. Bei einer Verspätung des Zuges oder einer Prognose der Streckenlage zeigt neben der Zugkarte eine kleine gelbe, gestrichelte Karte „Vorwarnung“: Prognose, Trend (steigt, stabil, sinkt) und der Zeitpunkt der Entscheidung samt „spätestens los“ der Alternative. Zum Entscheidungszeitpunkt – 30 Minuten vor der Abfahrt oder 5 Minuten vor „spätestens los“ der Alternative, je nachdem, was früher liegt – erscheint bei mindestens 20 Minuten erwarteter Verspätung (Mobilitätsgarantie) die volle Plan-B-Karte mit Verbindungen. Darunter zeigt eine grüne Karte „Zug nehmen · Umsteigen lohnt nicht“ mit dem Trend („Verspätung sinkt (zuvor +24)“). Die volle Karte nennt den Trend ebenfalls.
- Ausfall, Teilausfall und Sperrungen zeigen Plan B wie bisher sofort. Eine gemeldete Streckenstörung oder rote Zugmeldung erscheint zuerst als Vorwarnung und wird zum Entscheidungszeitpunkt bewertet.
- Das Dashboard schreibt je Lauf eine Zeile in `tagesdashboard_verlauf.jsonl` neben `device.json` (Verspätungen, Lage, Prognose, Stufe, Meldungsarten; keine Orte), als Grundlage für eine spätere Auswertung der Prognosen. Die Datei bleibt unter 1,5 MB.
### ÄNDERUNG
- Die Regel „pünktlicher Zug überstimmt die Lage“ (1.96) bleibt; die Plan-B-Karte erscheint bei reiner Verspätung nicht mehr unter 20 Minuten.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 38. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`; Updates laufen über das signierte Tag.

---

## [1.101] – Folgezüge in der Zugkarte
### FEATURE
- Die Zugkarte nennt unter der Ankunft die nächsten zwei Züge derselben Linie in dieselbe Richtung („danach 8:34 · 9:04“). Ein Folgezug mit mindestens 5 Minuten Verspätung steht rot mit Verspätung („9:04 +9“), kleinere Verspätungen nüchtern („8:34 +3“), ein ausfallender Zug durchgestrichen. Wer den Zug verpasst oder er ausfällt, sieht sofort, was als Nächstes fährt, ohne den Navigator zu öffnen. Die Angabe stammt aus der öffentlichen Fahrplantafel des Startbahnhofs; ist sie nicht erreichbar, fehlt nur diese Zeile. Gilt auch für Fahrten aus dem Kalender; bei Plan B entfällt die Zugkarte wie bisher.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 38. Ordner `tagesdashboard/` ersetzen; Updates laufen über das signierte Tag.

---

## [1.100] – Wetterumschwung und „Sperrung vorbei“
### FEATURE
- Wetterumschwung: Eine rot gerahmte Karte über den Terminen kündigt an, wenn das Wetter kippt – Temperatursprung von mindestens 6 Grad binnen drei Stunden (kälter oder wärmer) oder ein Böensprung auf mindestens 55 km/h. Sie erscheint erst etwa eine Stunde vorher („Umschwung ab 14 Uhr · 9° kälter · Böen bis 58“), heißt dann „Umschwung jetzt“ und verschwindet mit dem Ende des Sprungs; den Rest des Tages nimmt sie keinen Platz weg. Regen steht nur als Zusatz in der Zeile (Einstellungen → Wetter → Glätte, Fotowetter und Laufen).
- Sperrung vorbei: Nach dem Ende einer erkannten Sperrung steht ab dem Vorabend (18 Uhr) des ersten Pendeltags eine grüne Karte „Musterstadt Hbf wieder offen · Sperrung vorbei · RE 1 wie geplant“, den Pendeltag über. Das Dashboard merkt sich dafür die zuletzt gezeigte Sperrung in einer kleinen Datei neben `device.json` (`tagesdashboard_sperrung.json`), weil der Feed abgelaufene Meldungen streicht. Gleicher Schalter wie die Sperrungs-Erkennung (Einstellungen → Zug).
### UPGRADE
- `cfgVersion` 38 (neuer Schalter `umschwungEnabled`, Standard an). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`; gespeicherte Einstellungen bleiben gültig, der neue Schalter gilt als an, bis die Einstellungen neu gespeichert werden.

---

## [1.99] – Fernzüge heißen nach ihrer Zugnummer
### BUGFIX
- Fernverkehr trägt in Plan B und im Journal die Zugnummer statt der Liniennummer: „ICE 822“ statt „40“ bei den Alternativverbindungen, „IC 5107“ statt „RE1“ bei einem IC, den OpenBoards unter einer Regionalverkehrs-Linie führt. Regionalzüge, Bus und Stadtbahn bleiben unverändert („RE 5“, „Bus 610“).
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 37. Ordner `tagesdashboard/` ersetzen; Updates laufen über das signierte Tag.

---

## [1.98] – Streckenlage zählt gekoppelte Züge einmal
### BUGFIX
- Gekoppelte Fernzüge (zwei Zugnummern, gleiche Abfahrtsminute, gleiche Verspätung) zählen in der Streckenlage einmal statt doppelt.
- Die Regel „zwei betroffene Züge auf zwei Linien“ zählt nur noch Nahverkehr: Ein später Fernzug plus ein leicht verspäteter Regionalzug einer anderen Linie (zum Beispiel ICE +68 und RE 1 +12) ergibt keine „Streckenlage“ und damit kein Plan B mehr aus der Lage allein.
### ÄNDERUNG
- Die Journalzeile „Streckenlage: betroffen …“ nennt zusätzlich die Tafel (Startbahnhof), aus der der Zug stammt.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 37. Ordner `tagesdashboard/` ersetzen; Updates laufen über das signierte Tag.

---

## [1.97] – Update wartet sichtbar, Streckenlage nennt ihre Züge
### BUGFIX
- Das Update (`inkypi-update` 1.3) sagt jetzt, worauf es nach dem Neustart von InkyPi wartet („Warte, bis das Ausschaltbild nach dem Start gezeichnet hat …“), und wartet bis zu 6 statt 5 Minuten. Vorher blieb die Ausgabe bis zu fünf Minuten stumm und sah wie ein Hänger aus.
### ÄNDERUNG
- Das Journal nennt bei jeder Streckenlage die betroffenen Züge („Streckenlage: betroffen IC2216 7:52 +105 (OpenBoards)“), damit Werte wie „Prognose +84“ nachvollziehbar sind. Abruf: `journalctl -u inkypi.service | grep "Streckenlage: betroffen"`.
### UPGRADE
- Keine neuen Einstellungen, `cfgVersion` bleibt 37. Ordner `tagesdashboard/` und `aktualisierung/` ersetzen; Updates laufen über das signierte Tag.

---

## [1.96] – Plan B nachvollziehbar und weniger voreilig
### BUGFIX
- „Streckenweit“ (Lage auf der Strecke) gilt erst ab drei betroffenen Zügen oder ab zwei betroffenen Zügen auf zwei verschiedenen Linien. Vorher genügten zwei verspätete Züge, auch derselben Linie, bei nur drei beobachteten Zügen; ein einzelner sehr später Zug löste so Plan B aus, obwohl der eigene Zug pünktlich war.
- Die Warnung „Zug-Anzeige: Einstellungen unvollständig“ steht höchstens einmal je Stunde im Journal (vorher in jeder Runde) und entfällt ganz, wenn Zugfahrten aus dem Kalender eingeschaltet sind: Ohne festen Pendelzug ist das gewollt. Kalenderzüge funktionieren damit auch mit leerem oder ausgeschaltetem festen Zug; das Bild ist gleich.
### ÄNDERUNG
- Der geplante Zug kommt zurück: Spricht nur die Schätzung aus der Lage für Plan B, der eigene Zug fährt laut Live-Daten aber pünktlich (unter 5 Minuten am Start und am Ausstieg) und die Abfahrt liegt höchstens 20 Minuten voraus, steht wieder die normale Zugkarte statt Plan B. Ausfall, Verspätung ab der Grenze, rote Zugmeldung, gemeldete Streckenstörung und Sperrung lösen Plan B weiterhin aus. Beide Werte (20 Minuten vor der Abfahrt, 5 Minuten Verspätung) sind einstellbar. (Einstellungen → Zug → Plan B)
- Das Journal erklärt Plan B: „Plan B: Anlass = …“ nennt Grund, Zugzustand, Lage (Urteil, Zahl der Züge, betroffene Linien, Prognose) und Sperrung; „Plan B: Lage … übergangen“ sagt, wann der pünktliche Zug die Lage überstimmt hat. Abruf: `journalctl -u inkypi.service | grep "Plan B"`.
### DOKU
- Neuer Test `dev/test_planb_196.py`; `dev/test_streckenlage.py` an die neue Schwelle angepasst, `dev/test_settings.py` um einen Fall für die beiden Felder erweitert.
### UPGRADE
- Zwei neue Textfelder unter Plan B (`planbRecoverMin`, `planbRecoverDelay`; ohne Eintrag gelten die Standardwerte, neu speichern ist nicht nötig). `cfgVersion` bleibt 37. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

---

## [1.95] – Kurz raus, Sperrung in der Wochenvorschau
### FEATURE
- „Kurz raus“: Eine Karte über den Terminen nennt eine Lücke von mindestens 20 Minuten (höchstens 3 Stunden) zwischen zwei Terminen, wenn es in dieser Zeit hell und trocken ist (−3 bis 26 °C, Böen unter 50 km/h, keine Glätte): „Kurz raus 12:30–13:15 · 11° · trocken · Sonne“. Läuft die Lücke schon, heißt es „jetzt bis 13:15“; abends gilt sie für morgen. Deckt das Lauf-Fenster die Lücke ganz ab, entfällt die Karte. (Einstellungen → Wetter)
- Die Wochenvorschau zeigt eine rote Zeile, wenn eine Sperrung auf dem Weg deines Zuges liegt: „Sperrung: Köln Hbf 8.–19.1. · Di 12.1. und Di 19.1. betroffen“ (läuft die Sperrung schon: „bis 19.1.“; ab vier Fahrten nur die Zahl). Geprüft werden die Fahrten des festen Zuges der nächsten drei Wochen und die Kalenderfahrten der gezeigten Woche; ohne betroffene Fahrt erscheint nichts. (Einstellungen → Zug, Schalter „Sperrungen“)
### DOKU
- Neue Tests: `dev/test_kurzraus.py`; `dev/test_sperrung.py` und `dev/test_settings.py` um die neuen Fälle erweitert.
### UPGRADE
- `cfgVersion` 37 (neuer Schalter „Kurz raus“, Standard an; bei älteren Einstellungen gilt der Standard, neu speichern ist nicht nötig). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

---

## [1.94] – Sperrungen: keine Mobilitätsgarantie, Siegburg Bf
### BUGFIX
- Die Plan-B-Karte bei einer Sperrung (geplante Baumaßnahme) zeigt nie „Garantie greift“, auch wenn der Zug als ausgefallen gilt: Die Mobilitätsgarantie der Bahn gilt bei geplanten Baumaßnahmen nicht.
- „Siegburg Bf“ (so nennt das Stadtwerke-Netz den Bahnhof, an dem die Stadtbahn 66 endet) wird als derselbe Bahnhof wie „Siegburg/Bonn“ erkannt; der QR-Code der Alternativverbindung braucht dafür keine Netzabfrage mehr.
### DOKU
- `dev/test_sperrung.py` prüft beides (Garantie bei Ausfall mit und ohne Sperrung, gleiche Bahnhofsnummer für beide Namen).
### UPGRADE
- Keine neue Einstellung (`cfgVersion` bleibt 36). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

---

## [1.93] – Sperrungen am Vorabend
### FEATURE
- Sperrungen auf dem Weg des Zuges (z. B. gesperrter Hauptbahnhof) werden selbst im Feed der Verbundauskunft gefunden, auch als „Vorankündigung“ und als Meldung der Bahn. Streng gefiltert: nur ein Bahnhof auf dem Weg des Zuges (eine bloße Stadt genügt nicht), nur Sperrung, Haltausfall, Umleitung oder Ersatzverkehr (kein Aufzug, keine Rolltreppe, kein einzelnes Gleis, keine Reinigung), nicht nur S-Bahn, nur wenn die Meldung zur Fahrtzeit gilt (eine Stunde vor Abfahrt bis eine halbe Stunde nach Ankunft); doppelte Meldungen werden zusammengelegt. (Einstellungen → Zug)
- Ab 18 Uhr am Vorabend zeigt das Dashboard die Plan-B-Karte „Vorabend: … gesperrt“ mit dem spätesten Aufbruch am nächsten Morgen und QR-Code; am Morgen heißt sie „… gesperrt“ und wechselt unverändert in die Plan-B-Karte. Gilt für den festen Pendelzug an seinen Wochentagen und für Zugfahrten aus dem Kalender gleichermaßen. (Zug, Plan B)
- Verbindungen, die über den gesperrten Bahnhof führen, erscheinen nicht. Lässt sich keine Verbindung sicher prüfen (Zwischenhalte fehlen oder alle führen über die Sperrung), steht „Alternative ungeprüft, bitte auf bahn.de nachsehen“ mit dem QR-Code zur Verbindungssuche der Bahn. (Plan B)
- Im Nachtbild steht ein Hinweis („Köln Hbf gesperrt · morgen RE 5 8:04 betroffen“), wenn am nächsten Tag ein Zug mit Sperrung geplant ist. (Nachtbild)
- Neue Einstellung „Bekannte Sperrung (Rückfall)“: Bahnhof und Zeitraum von Hand, falls die Sperrung nie im Feed erscheint; der Eintrag läuft durch dieselben Filter. (Einstellungen → Zug)
- Jede Entscheidung steht im Journal („Sperrung gezeigt, weil …“ / „Sperrung verworfen, weil …“, je Meldung und Grund einmal; Suchwort `Sperrung`).
### DOKU
- Neuer Test `dev/test_sperrung.py` (Filter mit Gegenprobe, Zeitfenster, fester Zug und Kalenderzug gleich, Rückfall, Journal, Aussortieren der Verbindungen); Mock-Szenario `--strecke sperrung` und `--planb sperrung|ungeprueft|vollsperr` für `dev/render.py`.
### UPGRADE
- Neue Checkbox „Sperrungen erkennen“ und neues Textfeld: `cfgVersion` 36. Ohne neu zu speichern gilt der Schalter als an (Standard), das Textfeld als leer. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.92] – Höchstdauer für Radwege
### FEATURE
- Neue Einstellung „Rad nur bis … min je Weg“ (Standard 30, 0 = ohne Grenze): Ist ein noch ausstehender Weg der Kette mit dem Rad länger, fährt die Anfahrt die ganze Kette mit Bus und Bahn, wie bei Regen. Der Grund steht nur im Log („Anfahrt: ÖPNV statt Rad – Radweg 5 h, Grenze 30 min“), nicht im Bild. Regen und Wind gehen vor. (Einstellungen → Anfahrt)
### DOKU
- Neuer Test `dev/test_anfahrt_rad.py` (Grenze, Kette, Hilfsfunktion für Dauertexte).
### UPGRADE
- Keine neue Checkbox, `cfgVersion` bleibt 35; neu speichern ist nicht nötig (ohne Eintrag gilt 30 Minuten). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.91] – Wetterstörung: alte Daten statt Fehlerkasten
### FEATURE
- Fällt nur das Wetter aus (z. B. Bright Sky antwortet mit 502), zeichnet das Dashboard das zuletzt gute Wetter weiter; der Kopf nennt es: „● Wetter seit 15:07 · Daten von 14:32“. Der Rückfall gilt bis 12 Stunden, nur für denselben Tag und nur, wenn genug Tage gespeichert sind (die Wochenvorschau braucht 8). (Statusanzeige)
### ÄNDERUNG
- Der Wetterdienst-Abruf wiederholt bei Serverfehlern (5xx) und abgebrochener Verbindung bis zu dreimal (nach 1,5 und 4 Sekunden); Zeitüberschreitungen und Ablehnungen (4xx) nicht. (dwd_wetter)
- Die Fehlermeldung unterscheidet Störung des Dienstes („Wetterdienst (Bright Sky) gestört – HTTP 502.“), Ablehnung und fehlende Verbindung; „Internetverbindung prüfen“ steht nur noch bei Letzterer. (dwd_wetter)
- Der Hinweis „Wetter“ steht bei alten Wetterdaten immer zuerst im Kopf, auch wenn andere Quellen länger ausfallen. (Statusanzeige)
- Bilder mit altem Wetter landen nicht im Bild- und Nachtbild-Cache; sobald der Dienst wieder antwortet, wird neu gezeichnet.
### DOKU
- Neuer Test `dev/test_wetterfehler.py`; `dev/render.py --stoerung 502` zeichnet die Störung (guter Lauf vorab, dann Ausfall).
### UPGRADE
- Keine neue Einstellung, `cfgVersion` bleibt 35. Ordner `tagesdashboard/` und `dwd_wetter/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.90] – Aufgeräumte Einstellungsseite
### ÄNDERUNG
- Die Einstellungen sind in sieben Gruppen (Einrichtung, Wetter, Termine und Wege, Morgens und abends, Übersichten und Nacht, Anlässe und Katze, System) gegliedert; jeder Abschnitt ist eine zugeklappte Zeile mit Kurzstatus („3 von 5 an“). Die Seite ist zugeklappt etwa so lang wie zwei bis drei Bildschirme statt sechzehn. (Einstellungen)
- Der Abschnitt Wetter ist in vier Unterbereiche geteilt: Regenradar und Luft, Pollen, Glätte, Fotowetter und Laufen, Klima und Schnee. (Einstellungen → Wetter)
- Kurze Erklärungen stehen hinter einem kleinen „i“ und erscheinen erst auf Tipp. „Alle zuklappen“ und „Alle aufklappen“ stehen oben. (Einstellungen)
- „Erweitert“ (Schlüsselname, SSL, Farben einrasten) steht jetzt im Abschnitt Nextcloud. Bei einem Fehler beim Speichern öffnet sich der betroffene Abschnitt von selbst. (Einstellungen)
### UPGRADE
- Keine neue Einstellung, `cfgVersion` bleibt 35, nichts neu speichern. Ordner `tagesdashboard/` ersetzen; ein Neustart des Dienstes ist nicht nötig, die Seite einfach neu laden.

## [1.89] – Etikett „Strecke frei“ und Hinweis „andere Strecke“
### ÄNDERUNG
- Das Etikett einer geprüften, ruhigen Alternative heißt „Strecke frei“ (vorher „Lage ruhig“). Steigt eine Alternative an einem anderen Bahnhof ein als dein Zug, steht in ihrer Zeile zusätzlich „andere Strecke“; das ist nur ein Hinweis, die Strecke wird nicht geprüft. (Zug → „Plan B“)
### UPGRADE
- Keine neue Einstellung. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.88] – Plan B bewertet das Risiko der Alternativen
### FEATURE
- Jede Alternative in Plan B bekommt einen Risikozuschlag, wenn die Strecke ab ihrem Einstiegsbahnhof gestört ist: Etikett „Risiko“, Zeile „Risiko +16 → 9:23“ und eine Spanne (schwarz = Ankunft laut Echtzeit, schraffiert = mögliche Mehrverspätung, gelber Strich = planmäßige Ankunft des Pendelzuges). Der Zuschlag kommt aus dem Streckenlage-Modell, angewendet auf den Einstiegsbahnhof der Alternative; erst ab 5 Minuten wird er gezeigt. (Zug → „Plan B“)
- Eine geprüfte, ruhige Alternative trägt das Etikett „Strecke frei“, solange eine andere Verbindung riskant ist. (Zug → „Plan B“)
- Die Streckenlage schreibt ein Kalibrierlog (`tagesdashboard_streckenlage.json` neben `device.json`, 90 Tage, nur Zugnummer, Zeiten und Zahlen); `dev/streckenlage_auswerten.py` vergleicht Prognose und tatsächliche Verspätung und schlägt einen Wert für `CARRY_STRECKE` vor.
### ÄNDERUNG
- Die Verbindungen sind nach der Ankunft inklusive Risikozuschlag sortiert: Eine ruhige Alternative steht vor einer nominell schnelleren, aber riskanten. Ohne Risiko bleibt die Reihenfolge wie bisher.
- Solange Plan B angezeigt wird, entfällt die Zugkarte des ursprünglichen Zuges (der Kopf der Plan-B-Karte nennt Zug, Abfahrt und Verspätung); Meldungen, Ziel und Gleis der Zugkarte erscheinen dann nicht.
### UPGRADE
- Keine neue Einstellung, kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`. Der Zuschlag ist eine Schätzung mit noch ungeeichten Konstanten.

## [1.87] – Plan B mit Warnkopf, großer Aufbruchzeit und Lage-Zeile
### FEATURE
- Die Plan-B-Karte beginnt mit einer roten Kopfleiste: Warndreieck, Überschrift nach Anlass und rechts „geplanter RE 5 / 8:04 · jetzt +22“ (oder „fällt aus“, „Teilausfall“). Die Überschrift lautet „Streckenstörung“ bei gemeldeter Streckenstörung oder erkannter Streckenlage, sonst „Zugausfall“, „Teilausfall“ oder „Verspätung“. (Zug → „Plan B“)
- Die späteste Aufbruchzeit steht groß am Anfang („Aufbruch spätestens 7:52, in 10 min · Bahn 66 ab Rosental“); darunter die Verbindungen. Eine Lage-Zeile nennt den Grund („Strecke: 4 von 5 Zügen +20“, „Einzelfall“) und, wenn sie greift, „Garantie greift“. (Zug → „Plan B“)
### ÄNDERUNG
- Die grüne Kachel „Garantie greift“ entfällt; der Hinweis steht klein in der Lage-Zeile.
- Quer steht der QR-Code rechts neben Aufbruchzeit und Verbindungen, die linke Spalte bricht in schmale Zeilen um (vorher Fußzeile unter den Verbindungen); die zweite Verbindung zeigt nur Zug, Zeiten und Abstand zur Planankunft.
### UPGRADE
- Keine neue Einstellung, kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.86] – QR-Code in der Plan-B-Karte
### FEATURE
- Die Plan-B-Karte zeigt einen QR-Code, der die Verbindungssuche der Bahn öffnet: Start ist der Einstiegsbahnhof der ersten Alternative, Ziel dein Ziel, Abfahrt die planmäßige Boardingzeit minus 1 Minute. Ist der DB Navigator installiert, öffnet das Handy den Link dort. Die Suche zeigt die Verbindungen des Navigators, nicht zwingend genau die Plan-B-Verbindung. Neben dem Code stehen Zug, Einstieg und Ziel; die Karte wird dafür größer. Quer entfällt dabei die Zeile unter der zweiten Alternative, die Terminliste kürzt sich bei Platzmangel mit „+ n weitere Termine“. (Zug → „Plan B“ → „QR-Code zur Verbindungssuche“)
### ÄNDERUNG
- Die Terminliste wird im Nachrichtenmodus an der Unterkante der Spalte gekürzt, auch wenn darüber eine hohe Karte steht (vorher konnte der letzte Termin angeschnitten sein).
### UPGRADE
- Neue Einstellung „QR-Code zur Verbindungssuche“ (cfgVersion 35, Standard an). Ohne neues Speichern gilt der Standard. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.85] – Regionalzüge aus dem Kalender und Plan B für Kalenderfahrten
### FEATURE
- Zugfahrten aus dem Kalender werden auch im Format „Zug: RB48 / Abfahrt: Bonn Hbf um 11.12.2026, 08:54 / Ankunft: Köln Hbf um 11.12.2026, 09:22“ erkannt, nicht nur als DB-Navigator-Export. Datum, Abfahrt und Ankunft stehen dort in den Zeilen selbst; bei mehreren Zügen zählt der erste. Die Karte zeigt auch hier die Ankunft am Ausstieg, den Chip im Nachtbild und in der Wochenvorschau gibt es ebenfalls. (Zug → „Zugfahrten aus dem Kalender zeigen“)
- Plan B und die Streckenlage gelten für Kalenderfahrten wie für den festen Zug: Fällt die Fahrt aus, ist sie spät oder ist die Strecke gestört, erscheint unter der Zugkarte eine Ausweichverbindung von zu Hause zum Ausstieg des Termins. Ohne bekannten Ausstieg (Ziel im Ausland) bleibt es bei der Zugkarte. (Zug → „Plan B“)
### UPGRADE
- Keine neue Einstellung, kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.84] – Plan B erkennt, ob nur ein Zug hängt oder die Strecke gestört ist
### FEATURE
- Streckenlage: Ein Modell wertet alle Züge in dieselbe Richtung von 90 Minuten vor bis 45 Minuten nach deinem Zug aus, aus OpenBoards (die vorhandenen Schlüssel genügen), bei Lücken ergänzt durch die öffentliche Abfahrtstafel. Es unterscheidet „ruhig“, „ein einzelner Zug hängt“, „nur deine Linie betroffen“ und „Strecke gestört“, gewichtet nach Nähe zu deinem Zug und schätzt daraus seine Verspätung (Zug, Plan B).
- Plan B erscheint auch bei pünktlich gemeldetem Zug, wenn die Schätzung mindestens 15 Minuten ergibt, zum Beispiel „Strecke: 4 von 5 Zügen +20“ oder „Vorgänger RE5 +22“. Hängt nur ein fremder Zug, bleibt die Karte aus; ist der eigene Zug spät und der Rest pünktlich, trägt die Karte das Etikett „Einzelfall“ (Zug, Plan B).
### ÄNDERUNG
- Der bisherige Auslöser „ein Zug davor hat mindestens 15 Minuten Verspätung“ entfällt zugunsten der Streckenlage: Ein einzelner verspäteter Zug einer anderen Linie löst nicht mehr aus, mehrere betroffene Züge schon.
- Die Kopfzeile der Plan-B-Karte darf zweizeilig sein, damit Grund und Etikett nicht abgeschnitten werden.
### UPGRADE
- Keine neue Einstellung, kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`. Die Abfrage braucht bis zu vier zusätzliche OpenBoards-Aufrufe je Aktualisierung im Zugfenster.

## [1.83] – Plan B für den Pendelzug, Totalausfall, Kalenderausfall
### FEATURE
- Plan B: Wackelt der Zug, erscheint unter der Zugkarte eine rot umrandete Karte mit einer Ausweichverbindung von zu Hause zum Ausstieg – „los 7:52 → an 9:07“, Einstiegsbahnhof und Zubringer (Bus/Stadtbahn), die beste Verbindung mit Fernverkehr (ICE) blau hervorgehoben, dazu die schnellste insgesamt, wenn sie mindestens 3 Minuten früher ankommt (Zug, Plan B).
- Auslöser sind Ausfall oder Teilausfall, mindestens 15 Minuten Verspätung am Start oder am Ausstieg, eine vorab gemeldete Störung auf der Strecke oder eine rote Störungsmeldung am Zug, und ein Zug davor in dieselbe Richtung mit mindestens 15 Minuten Verspätung (Zug, Plan B).
- Der Abstand zur planmäßigen Ankunft des Zuges steht je Verbindung als Abzeichen (gelb später, grün früher); „Garantie greift“ erscheint ab 20 Minuten erwarteter Verspätung oder bei Ausfall (Zug, Plan B).
- Totalausfall: Fallen Wetter und Kalender gleichzeitig aus (Internet weg), zeichnet das Dashboard mit den zuletzt guten Daten weiter und schreibt in den Kopf „Keine Verbindung seit 9:10 · Daten von 9:05“; Daten älter als 12 Stunden werden nicht mehr gezeigt.
- Prüfliste für den Pi: `aktualisierung/pi_pruefliste.sh` wertet das Journal aus und nennt je Funktion, ob sie läuft, scheitert oder keine Spur hinterlässt.
### ÄNDERUNG
- Solange Plan B sichtbar ist, weichen die anderen Karten (Aufbruch, Regen, Luft, Wäsche, Klima, Schnee, Laufen, Foto, Livestream, Wahl, Gruß).
- Bei einem Kalenderausfall steht in der Wochenvorschau „Kalender nicht erreichbar“ statt „frei“, im Nachtbild statt „Keine Termine“.
### UPGRADE
- Neue Einstellung `trainPlanB` (Standard an, cfgVersion 34), kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`. Die Prüfliste liegt im Ordner `aktualisierung/` und läuft von Hand: `bash pi_pruefliste.sh 7`.

## [1.82] – Keine doppelte Terminzeile bei der Zugfahrt
### ÄNDERUNG
- Zeigt das Nachtbild oder die Wochenvorschau den Chip einer Kalenderfahrt, entfällt die Terminzeile derselben Fahrt, weil der Chip dasselbe sagt. Andere Termine bleiben, ebenso die Terminzeile, wenn der feste Zug früher fährt und deshalb den Chip stellt. Die Fahrt zählt für „freie Abende“ weiter als Termin.
### UPGRADE
- Keine neue Einstellung, kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.81] – Zugfahrten des nächsten Tages im Nachtbild
### FEATURE
- Das Nachtbild und die Wochenvorschau zeigen die erste Zugfahrt des Tages aus dem Kalender als Chip („ICE 316 9:43 ab Köln Hbf“), genau wie den festen Zug. Gibt es am selben Tag einen festen Zug und eine Kalenderfahrt, steht die frühere da. Ohne Kalenderfahrt bleiben beide Bilder unverändert. (Zug → „Zugfahrten aus dem Kalender zeigen“)
### UPGRADE
- Keine neue Einstellung, kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.80] – Unglaubwürdige Wegzeiten der Anfahrt
### BUGFIX
- Die Anfahrt plante für Ziele in der eigenen Stadt teilweise Aufbruchzeiten von mehreren Stunden vor dem Termin. Zwei Ursachen sind abgesichert: Straßennamen gibt es in vielen Städten – nennt der Ort der Terminadresse die eigene Stadt oder eine Postleitzahl der Region, nimmt die Ortssuche jetzt den ersten Treffer in der Nähe des Startorts statt blind den ersten überhaupt. Und eine ÖPNV-Auskunft, die mehr als dreimal so lang dauert wie die Schätzung aus der Luftlinie plus eine Stunde, gilt als unglaubwürdig: Dann steht eine geschätzte Zeit mit „ca.“ da. Dasselbe gilt für den Weg zum Bahnhof bei Zugfahrten aus dem Kalender.
### DOKU
- Das Log nennt je ÖPNV-Weg Abfahrt, Ankunft, Dauer und Luftlinie (nur Koordinaten, keine Adressen), damit sich ein Ausreißer künftig nachvollziehen lässt.
### UPGRADE
- Keine neuen Einstellungen (cfgVersion 33), kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.79] – Zugfahrten aus dem Kalender
### FEATURE
- Zugfahrten, die der DB Navigator als Kalendertermin exportiert hat, erscheinen als Zugkarte mit Live-Daten (Verspätung, Gleis, Ausfall, Störungsmeldungen), ohne dass etwas eingestellt werden muss. Erkannt wird ein Termin an einer Zeile mit Zugnummer („ICE 316“) und darunter „Ab 9:43 Bahnhof“ in der Beschreibung; bei mehreren Abschnitten zählt der erste. (Zug → „Zugfahrten aus dem Kalender zeigen“)
- Die Karte erscheint zur Zeit zum Aufbrechen: Abfahrt minus Weg zum Bahnhof (ÖPNV-Auskunft, ersatzweise geschätzt aus der Entfernung zum Wetter-Ort) minus Puffer (Standard 5 min) minus Vorlauf (Standard 30 min). Je weiter der Abfahrtsbahnhof, desto früher; sie bleibt bis 15 Minuten nach der Abfahrt. Bild und Takt stellen sich zum Fensterbeginn von selbst um. Ist zugleich der feste Zug aktiv, gewinnt die Kalenderfahrt. (Zug → „Karte schon … min vor der Zeit zum Aufbrechen“, „Puffer am Bahnhof“)
- Bekannte Auslandsziele stehen deutsch auf der Karte („nach Brüssel“ statt der landessprachlichen Schreibweise); ist das Ziel für die Zeile zu lang, entfällt das „nach“.
### ÄNDERUNG
- Liegt der Ausstieg einer Kalenderfahrt im Ausland und kennt ihn die Bahn-Auskunft nicht, zeigt die Karte keine Ankunftszeile und die Statusanzeige meldet keinen Ausfall.
- Das Log nennt bei Kalenderfahrten nur Zugnummer und Uhrzeiten, keine Bahnhöfe.
### UPGRADE
- Neue Einstellungen `reiseEnabled` (Standard an), `reiseLead`, `reiseBuffer` (cfgVersion 33), kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`. Für aktuelle Live-Daten das Wechselintervall der Playlist auf 5 Minuten stellen (wie beim festen Zug).

## [1.78] – Fotowetter-Karte und Weihnachtsmützen-Katze
### FEATURE
- Neue Karte „Fotowetter“ über den Terminen, wenn sich die Kamera lohnt: Neuschnee (Schnee über Nacht, höchstens 1,5 °C), Nebel (Sicht unter 1 km), Raureif am Morgen oder mögliches Abendrot (halb offener Himmel, trocken, gute Sicht; gestrichelt, weil hohe Wolken in der Vorhersage fehlen). Abends zeigt sie den nächsten Tag („Foto morgen: …“). An einem schlichten klaren Tag erscheint keine Karte. (Einstellungen → Wetter → Fotowetter)
- Heiligabend-Bild: Die Katze sitzt mit Weihnachtsmannmütze am Ufer.
### UPGRADE
- Neue Einstellung `fotoEnabled` (cfgVersion 32, Standard an), kein neues Speichern nötig. Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.77] – Tastenseiten: Bildzeit im Log aufgeteilt
### ÄNDERUNG
- Das Log der Wetterseite (Taste B) und der Abfahrtsseite (Taste C) teilt die Zeit „Bild“ auf: `bauen` (Seite zusammensetzen), `Chromium` (Browser starten, Seite zeichnen, Screenshot) und die Größe der Seite, z. B. `Bild 9.9 s (bauen 0.4, Chromium 9.1, Seite 21 kB)`. So lässt sich auf dem Gerät erkennen, wo die Wartezeit entsteht. Am Bild selbst ändert sich nichts.
### UPGRADE
- Keine neue Einstellung (cfgVersion bleibt 31). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.76] – Abfahrt: keine Überlappung mehr, Kalender zwischengespeichert
### BUGFIX
- Seite „Abfahrt“ (Taste C), Querformat: Wechselt die Einstiegshaltestelle innerhalb einer Karte (A, B, C …), lief die dritte Haltestellenkarte in „Wann es weitergeht“. Der Haltestellenbuchstabe steht jetzt als Kreis vor der Abfahrtszeit; die eigene Zeile mit Haltestellenname und Gehminuten entfällt. Jede Karte braucht damit nur noch Ziel plus eine Zeile je Verbindung.
### ÄNDERUNG
- Der Haltestellenname und die Gehminuten stehen nicht mehr auf der Karte. Der Name steht neben dem Buchstaben auf der Karte, die Gehzeit steckt in „Los …“. Ohne Kartenausschnitt bleibt die Zeile mit Namen und Gehminuten wie bisher.
- Seite „Abfahrt“: Die Termine werden 5 Minuten zwischengespeichert, mehrmaliges Drücken von Taste C hintereinander geht schneller. Ein neu angelegter Termin erscheint dort bis zu 5 Minuten später; bei anderer Kalenderauswahl, neuem Tag oder Fehler wird sofort neu geholt.
### UPGRADE
- Keine neue Einstellung (cfgVersion bleibt 31). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.75] – Wetterdaten werden kurz zwischengespeichert
### ÄNDERUNG
- Vorhersage, aktuelle Messwerte und UV-Index werden 15 Minuten zwischengespeichert, Warnungen 5 Minuten (eine neue Unwetterwarnung erscheint so schnell). Hauptbild, Wochenansicht und Wetterseite (Taste B) nutzen denselben Speicher; das spart Netzabrufe und verkürzt vor allem wiederholte Zeichnungen. Fehlgeschlagene Abrufe werden nie gespeichert.
- Auf der Wetterseite zeigt „Stand“ jetzt den Zeitpunkt der Daten, nicht des Zeichnens.
- Das eigenständige Plugin „DWD Wetter“ bleibt unverändert und holt weiter bei jedem Zeichnen frische Daten.
### UPGRADE
- Keine neue Einstellung (cfgVersion bleibt 31). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.74] – Abfahrt: Log mit Teilzeiten
### ÄNDERUNG
- Das Log der Seite „Abfahrt“ nennt zusätzlich die Teilzeiten der Daten: Haltestellen, Termine sowie darin Kalender, Wetter und Anfahrt (`journalctl -u inkypi.service | grep "Weiter: Zeiten"`). So zeigt sich auf dem Pi, was die Wartezeit bestimmt. Das Bild ändert sich nicht.
### UPGRADE
- Keine neue Einstellung (cfgVersion bleibt 31). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.73] – Farbwandlung deutlich schneller
### ÄNDERUNG
- Das Einrasten der Farben auf die sechs Displayfarben (`eink.py`) rechnet je verschiedenem Farbwert statt je Pixel. Das Bild ist Pixel für Pixel dasselbe, die Rechnung dauert aber nur einen Bruchteil: im Sandkasten rund 15- bis 20-mal schneller, auf dem Pi sollten aus etwa 9 s (Seite „Abfahrt“) nur noch ein bis zwei Sekunden werden. Das gilt für alle Ansichten, nicht nur die Abfahrtsseite.
### UPGRADE
- Keine neue Einstellung (cfgVersion bleibt 31). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.72] – Wetterseite (Taste B) erscheint schneller
### ÄNDERUNG
- Die Wetterseite holt Vorhersage, aktuelle Messwerte, Warnungen, UV-Index und Pollen gleichzeitig statt nacheinander; die Wartezeit auf das Netz ist die des langsamsten Abrufs, nicht die Summe aller. Inhalt und Bild bleiben unverändert (pixelgleich geprüft).
- Fehler wirken wie bisher: fehlen Warnungen, Messwerte, UV-Index oder Pollen, bleibt die Seite stehen; fehlt die Vorhersage, kommt die bekannte Fehlermeldung.
- Das Log nennt die Zeiten der Seite („Tasten: Wetterseite – Zeiten – Daten …, Aufbereitung …, Bild …, Farbwandlung …“), damit sich auf dem Pi zeigt, wo die Zeit bleibt (`journalctl -u inkypi.service | grep "Wetterseite – Zeiten"`).
### UPGRADE
- Keine neue Einstellung (cfgVersion bleibt 31). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.71] – Seite „Abfahrt“ erscheint schneller
### ÄNDERUNG
- Die Seite „Abfahrt“ fragt die Haltestellen gleichzeitig ab statt nacheinander; die Wartezeit ist die der langsamsten Haltestelle, nicht die Summe aller. Reihenfolge und Inhalt der Karten bleiben gleich.
- Kalender und Wetter für „Wann es weitergeht“ werden gleichzeitig mit den Haltestellen geholt (vorher erst danach, nacheinander).
- Das Log nennt die Zeiten der Seite („Weiter: Zeiten – Daten …, Karte …, Bild …, Farbwandlung …“), damit sich auf dem Pi zeigt, wo die Zeit bleibt (`journalctl -u inkypi.service | grep "Weiter: Zeiten"`).
### UPGRADE
- Keine neue Einstellung (cfgVersion bleibt 31). Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.70] – Grußkarten mit Katze
### FEATURE
- Karte mit persönlicher Nachricht und passender Katze an einem gewählten Tag, oben in der Terminliste: einmalig an einem Datum oder jedes Jahr am selben Tag (Einstellungen → Grußkarten, Tabelle wie bei den Geburtstagen).
- Sieben Anlässe zur Auswahl, je mit eigener Katzenpose und roter Überschrift: Viel Glück (Kleeblatt), Viel Erfolg (Pokal), Du schaffst das (Stirnband), Gute Besserung (Kühlkissen), Danke (Herz), Alles Gute (Partyhut), Gute Reise (Koffer). Fünf Posen sind neu.
- Die Nachricht wird nie abgeschnitten: Die Schrift wird bei langen Texten kleiner (bis höchstens 160 Zeichen), reicht das nicht, wächst die Karte und die Terminliste darunter gibt nach. Wer am 29. Februar eine Karte einträgt, sieht sie in anderen Jahren am 28. Februar.
### UPGRADE
- cfgVersion steigt auf 31 (neuer Schalter „Karte mit persönlicher Nachricht“, standardmäßig an; ohne Einträge ändert sich nichts). Einstellungsseite einmal öffnen und speichern; Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.69] – Umkreis-Plan statt Straßenkarte
### FEATURE
- Kartenausschnitt der Seite „Abfahrt“ als Umkreis-Plan: um das Zuhause liegen gestrichelte Ringe mit Entfernung (zum Beispiel 250 m und 500 m); die Haltestellen stehen in echter Richtung und Entfernung.
### ÄNDERUNG
- Die Karte zeigt keine Straßen mehr, nur noch Wasser und größere Grünflächen als weiche, abgerundete Formen; Schmales und Kleines (Baum-Symbole, Schriftreste, einzelne Punkte) verschwindet.
- Der Maßstabsbalken entfällt, weil die Ringe die Entfernung nennen. Die früheren Kartenstile bleiben für Tests erhalten (`--stil detail|haupt|ruhig|grob`).
### UPGRADE
- cfgVersion bleibt 30, neu speichern nicht nötig; Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.68] – Haltestellen mit Buchstaben, ruhigere Karte
### FEATURE
- Seite „Abfahrt“: Jede Einstiegshaltestelle trägt einen Buchstaben (A, B, C …), auf der Karte am Haltestellenschild und auf der Verbindungskarte in der Zeile „A Haltestelle · Fußweg“; so ist klar, zu welcher Haltestelle man läuft, auch bei gleichen Namen.
### ÄNDERUNG
- Kartenausschnitt noch gröber (Stil „grob“): nur Wasser, größere Grünflächen und Hauptstraßen; Baum-Symbole, Schriftreste und verstreute Punkte verschwinden. Der Fußweg steht nicht mehr auf der Karte, sondern auf der Verbindungskarte.
- Querformat enger gesetzt, damit die Fußweg-Zeile neben drei Verbindungen und zwei Terminen Platz hat.
### UPGRADE
- cfgVersion bleibt 30, neu speichern nicht nötig; Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.67] – Schematischere Karte
### ÄNDERUNG
- Kartenausschnitt der Seite „Abfahrt“ zeigt nur noch größere Straßen (dicker), dazu Wasser und Grün abgerundet; Wohnstraßen, Hausumrisse und kleine Flecken entfallen.
### UPGRADE
- cfgVersion bleibt 30, neu speichern nicht nötig; Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.

## [1.66] – Abfahrt mit Kartenausschnitt
### FEATURE
- Seite „Abfahrt“ zeigt einen Kartenausschnitt mit Zuhause, den Einstiegshaltestellen (gelbes Schild mit grünem H) und dem Fußweg in Minuten; Quelle OpenStreetMap (Kacheln, auf das Display-Farbset umgefärbt, Quellenangabe im Bild).
- Jede Karte nennt die Aufbruchzeit („Los 18:24“); die große Zeit ist jetzt die Abfahrt an der Haltestelle, nicht mehr der Aufbruch von zu Hause.
- Verspätungen stehen als rotes „+3“ neben der Linie; Bus, Straßenbahn, Zug und Rad haben ein Symbol im Linienschild.
### ÄNDERUNG
- Je Haltestelle zwei statt drei Verbindungen (Platz für die Karte); im Querformat höchstens zwei, im Hochformat drei Termine unter „Wann es weitergeht“.
- Ohne Netz oder ohne Koordinaten der Haltestelle erscheint die Seite ohne Karte, die Haltestelle steht dann mit Fußweg in der Karte.
- Kacheln werden 30 Tage im Ordner `kartenkacheln/` neben `device.json` behalten (wenige Abrufe, wie es die OSM-Nutzungsregeln verlangen).
### DOKU
- README: Datenquellen und Fehlersuche um den Kartenausschnitt ergänzt.
### UPGRADE
- cfgVersion bleibt 30 (keine neue Einstellung). Neu speichern ist nicht nötig; Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.
- Der Pi braucht Zugriff auf `tile.openstreetmap.org`.

## [1.65] – Beliebiger Wetter-Ort
### FEATURE
- Neues Feld „Bundesland“ unter „Wetter-Ort“; die Ortssuche füllt es aus. Es bestimmt die Feiertage im Monatsbild (alle 16 Länder; ohne Angabe nur die bundesweiten, in Bonn NRW).
- Polarlicht-Schwelle nach geografischer Breite (Bonn unverändert Kp 7, weiter nördlich niedriger, im Süden höher).
- Schnee im Umland: Orte nach Region (Bonn unverändert Winterberg, Hohe Acht, Ölberg); wo im Umkreis nichts Höheres liegt, entfällt die Zeile.
- `dev/render.py --ort` rendert mit einem anderen Wetter-Ort (Köln, Hamburg, München, Dresden) für Tests.
### ÄNDERUNG
- Texte nennen den Namen des Wetter-Orts statt „Bonn“ (Schneeregen, „bis in die Stadt“ statt „bis ins Rheintal“, Weiße Weihnachten, „Zuhause in …“, Ebene „vor Ort“ in den Schlagzeilen, Ersatzmeldungen).
- Silhouette im Nachtbild (mit Rhein-Pegel und Schneekappen) und in den Weihnachts- und Silvesterbildern nur bei Wetter-Orten bis 15 km um Bonn; anderswo steht das Nachtbild als Text, die Festbilder zeigen die Landschaft ohne Stadt.
- Standardquellen für Bonn (Zug, Ziele „Abfahrt“, General-Anzeiger, WDR-Feed nur in NRW, Luft-Messstation, Pollen-Teilregion, Warnregion, Livestream-Adresse) gelten nur nahe Bonn; anderswo bleiben die Felder leer und die Funktion ist aus, bis du etwas einträgst. Bereits gespeicherte Werte gelten unverändert.
- Einige kleine Überraschungen erscheinen nur in Bonn und Umgebung.
### UPGRADE
- cfgVersion bleibt 30 (keine neue Checkbox). Neu speichern ist nicht nötig; Ordner `tagesdashboard/` ersetzen und `sudo systemctl restart inkypi.service`.
- Wer nicht in Bonn wohnt: Ort einmal neu suchen, damit das Bundesland eingetragen wird.

## [1.64] – Seite „Abfahrt“
### FEATURE
- Neue Seite „Abfahrt“ auf Taste C (kurz, 180 s; erneut C schließt): je Haltestelle eine Karte mit den nächsten drei Verbindungen von zu Hause, darunter „Wann es weitergeht“ mit den Aufbruchzeiten der nächsten Termine (braucht die Anfahrt). Verbindungen von Transitous.
- Ziele einstellbar unter „Seite „Abfahrt““ (höchstens drei, kommagetrennt, „Name = Adresse“ möglich).
- Zustandsdatei um `weiter_bis` erweitert.
### ÄNDERUNG
- Das ruhige Bild („Tageskunst“) liegt auf C lang (5 s halten; Tasten-Dienst ab 1.5).

## [1.57] – Ruhiges Bild „Tageskunst“
### FEATURE
- Taste C zeigt ein ruhiges Bild: eine Tageskunst aus Kreisen, Ringen, Streifen und Dreiecken, die vom Datum abhängt (derselbe Tag, dasselbe Bild), mit Wetterkarte unten links. Fällt das Wetter aus, steht nur das Datum da. Neues Modul `tageskunst.py`, Zustandsdatei-Angabe `ruhig_bis`.
### ÄNDERUNG
- 1.58/1.59: Die Seite endet nicht mehr nach 3 Minuten, sondern mit einem zweiten Druck (C, A, B oder D) oder zu Beginn des Nachtbilds; danach wird frisch gezeichnet. Hilfsbild (D) und Wetterseite (B) gehen vor.

## [1.56] – Wetterseite „Wetter groß“ und langer Druck
### FEATURE
- Taste B zeigt eine eigene Wetterseite: Kopf mit Sonnenauf- und -untergang, Tageslänge, UV und Pollen, dazu fünf Tage als Karten und ein 3-Stunden-Streifen für den Rest von heute. Eine laufende Warnung steht in Rot darüber. Ende nach 3 Minuten oder mit B/A.
- Langer Druck (5 s) im Tasten-Dienst: A = Update jetzt, D = Pi herunterfahren.
- Zustandsdatei um `wetter_bis` erweitert.
### ÄNDERUNG
- Das Hilfsbild nennt die neuen Belegungen. Es steht immer nur eine der Seiten.

## [1.55] – Pi-Updates aus einer Datei
### ÄNDERUNG
- Die Abfrage der Pi-Updates läuft dreimal täglich im Hintergrund (niedrigste Priorität) statt beim Zeichnen; das Ergebnis liegt in `tagesdashboard_apt.json` und übersteht Neustarts. Das Hilfsbild liest nur diese Datei und wartet nie auf apt.
- Bei Fehlern bleibt die alte Zahl stehen (Wiederholung nach einer Stunde); ist sie älter als 30 Stunden, steht sie in Rot mit dem Hinweis, dass die Abfrage klemmt.
### BUGFIX
- Eine halb geschriebene oder beschädigte Datei bringt das Hilfsbild nicht mehr aus dem Tritt (atomares Schreiben, erneuter Versuch, sonst letzter Stand).

## [1.53] – Hilfsbild zeigt Pi-Updates
### FEATURE
- Das Hilfsbild nennt unter „Updates“ die Lage des Pi-Betriebssystems: aktuell oder Anzahl der Updates (rot bei Sicherheitsupdates), „Neustart nötig“ nach neuem Kernel und einen Hinweis bei alten Paketlisten. Das Dashboard installiert nichts.

## [1.52] – Hilfsbild zeigt echten Bildwechsel
### ÄNDERUNG
- Unter „Anzeige“ steht, wann das Dashboard zuletzt wirklich neu gezeichnet hat, in welchem Abstand und wann das nächste Bild kommt (statt InkyPis Abfragetakt). Die Überschrift heißt „Wartung“ statt „Tasten“.

## [1.51] – Tasten im Updater
### FEATURE
- `inkypi-update` (Updater 1.2) prüft und installiert auch den Tasten-Dienst (`sudo inkypi-update --nur tasten`). `freigeben.sh` erkennt das Tasten-Repo.

## [1.50] – Mehr im Hilfsbild
### FEATURE
- Das Hilfsbild (Taste D) zeigt zusätzlich: Adresse der Weboberfläche mit QR-Code, letzte und nächste Zeichnung, was als Nächstes kommt (Nachtbild, Wochenvorschau, Monatsbild), Stand der signierten Updates, ausgefallene Datenquellen, WLAN-Qualität, Dienste, Uhrzeit-Abgleich und letzten Journal-Fehler. Was Aufmerksamkeit braucht, trägt einen roten Punkt.

## [1.49] – Hilfsbild für die Tasten
### FEATURE
- Neues Hilfsbild mit Tastenbelegung, Version und Zustand des Pi (nur mit dem Zusatzdienst „Tasten“): D öffnet und schließt es, sonst endet es nach 3 Minuten. A zeichnet sofort neu und umgeht dabei den Bild-Cache. Nachts tun die Tasten nichts.
### UPGRADE
- Ohne Zusatzdienst ändert sich nichts; das Dashboard liest nur die Datei `tasten_zustand.json`.

## [1.48] – Weniger Rand
### FEATURE
- Eigener Rand aus InkyPis Stileinstellungen wird pixelgenau übernommen (auch 0).
### ÄNDERUNG
- Rundum nur noch etwa 8 px Rand statt etwa 17 px (hochkant 7 px, bei 1600×1200 16 px); gilt für normale Ansicht, Wochenvorschau, Monatsbild und Nachtbild. Fest- und Urlaubsbild reichen weiter bis an die Kante.
### BUGFIX
- Lange Wörter der Kleidungsempfehlung („Übergangsjacke“) werden nicht mehr links abgeschnitten; jede Spalte ist mindestens so breit wie ihr längstes Wort.

## [1.47] – Feierabend
### FEATURE
- Nach dem letzten Termin des Tages steht unter „Heute“ eine Zeile „Feierabend seit 17:30 · 3 Termine“ (pünktlich zum Terminende, bis das Nachtbild übernimmt). Es zählen Termine mit Uhrzeit; ganztägige, abgelehnte und abgesagte nicht. Endet ein Termin nach Mitternacht, gibt es an dem Tag keinen Feierabend. (Einstellung „Feierabend“ unter „Termine“, an)
- Die Katze legt sich nach Feierabend ab und zu in einen Sessel.
### ÄNDERUNG
- Der Sonntagscomic geht vor; passt keiner in die Spalte, erscheint die Terminliste mit Feierabend-Zeile.

## [1.46] – Besuch für die Katze
### FEATURE
- Etwa einmal pro Stunde kommt ein saisonaler Gast: Rotkehlchen (Dez–Feb), Kröte (Mär–Apr), Eichhörnchen (Sep), Igel mit Apfel (Okt–Nov); von Mai bis August niemand. Der Gast geht der Wetterkatze vor, aber nie den Anlass-Posen. (gehört zum Schalter „Katze“)

## [1.45] – Updates in den Einstellungen
### FEATURE
- Neuer Abschnitt „Updates“ in den Einstellungen: installierte Version, bereitliegende Freigabe, letzter Lauf, Knopf „Jetzt prüfen und installieren“. Weicht der laufende Stand vom signiert installierten ab, erscheint ein Hinweis.
### SECURITY
- `plugin-info.json` nennt kein Repo mehr, damit der Plugin Manager das Dashboard nicht ungeprüft aktualisiert.
### BUGFIX
- `freigeben.sh` findet den Klon auch beim Start aus einem Unterordner.

## [1.44] – Signierte Updates
### FEATURE
- Neuer Ordner `aktualisierung/` mit `inkypi-update`, nächtlichem Timer (3:30–3:50 Uhr), `install.sh`, `uninstall.sh` und `freigeben.sh`. Der Pi installiert nur Stände, die mit dem eigenen SSH-Schlüssel signiert wurden, und stellt bei Fehlern den alten Stand wieder her.
### SECURITY
- Updates werden vor der Installation per Tag-Signatur, Tag-Name, Code-Version und Aktualität geprüft.

## [1.43] – Lebende Stadt, weiße Gipfel, sieben Katzenposen
### FEATURE
- Nachtbild mit lebender Stadt: Fenster gehen im Lauf der Nacht aus und ab 5 Uhr wieder an, eine Stadtbahn fährt über die Brücke, im Sommer dämmert es vor dem Sonnenaufgang. Verschwindet der Mond hinter Regenwolken, sitzt die Katze als Silhouette auf einem Dach. (Schalter „Lebende Stadt“ unter „Nachtbild“, an)
- Weiße Gipfel im Nachtbild, wenn auf dem Ölberg Schnee liegt (Modellwert ab 1 cm).
- Sieben neue Katzenposen: Schlitten, Glatteis, Stirnband/Laufschuh, Comicheft, Thermometer, Plätzchen auf dem Backblech, Laterne.
### ÄNDERUNG
- „Nur einmal zeichnen“ heißt „Nachts ruhig halten“: Daten werden weiter einmal pro Nacht geholt, das Bild wird zu jeder vollen Stunde neu gezeichnet (nur wenn es sich ändert). NINA-Warnungen erscheinen weiter sofort.
### UPGRADE
- cfgVersion 29; neuer Schalter von selbst an.

## [1.42] – Schnee-Radar
### FEATURE
- Schnee-Karte für die nächsten 48 Stunden mit Zeitraum, „bleibt liegen“ oder „taut weg“, Menge als Spanne und Stundenbalken; bei hoher Schneefallgrenze „am Wetter-Ort eher Schneeregen“ mit Höhenangabe. (Schalter „Schnee-Karte“ unter „Wetter“, an)
- Flocken statt Balken in der Tageskurve; die Kopfzeile nennt Zentimeter statt Millimeter.
- Schneekappen auf Dächern und Kamm im Nachtbild, wenn am Wetter-Ort Schnee liegt. (Schalter „Schnee auf den Dächern“ unter „Nachtbild“, an)
- Wochenvorschau: „Schnee Mi“ im Kopf, Zeile „wo Schnee liegt“ (Winterberg, Hohe Acht, Ölberg, Bonn) mit erwartetem Neuschnee, vom 15. bis 24. Dezember Hinweis auf weiße Weihnachten. (Schalter „Schnee in der Woche“, an)
- Menge, Schneefallgrenze und Schneehöhe aus dem ICON-Modell über Open-Meteo.
### UPGRADE
- cfgVersion 28; neue Schalter von selbst an.

## [1.41] – Klimaeinordnung und Wetter-Meilensteine
### FEATURE
- Tageskurve mit üblicher Temperatur des Datums (Mittel 1991–2020) als blau gestrichelte Linie; die Kopfzeile sagt „4° wärmer als üblich“. (Schalter „Übliche Temperatur in der Tageskurve“, an)
- Karte bei Ausreißern („Ungewöhnlich mild · 12° statt 7° · so mild zuletzt 2023“), nur bei Werten, die an höchstens einem von 20 Tagen vorkommen und mindestens 3° abweichen. (Schalter „Karte bei ungewöhnlicher Wärme oder Kälte“, an)
- Wetter-Meilensteine unter Höchst- und Tiefstwert: erster Frost, Eistag, Schnee, Sommertag, 30°, Tropennacht, erstmals Sonne seit Tagen, längste Regen- oder Trockenphase. (Schalter „Wetter-Meilensteine“, an)
- Quelle: Climate Data Center des DWD, Zwischenspeicher in `tagesdashboard_klima.json`.
### UPGRADE
- cfgVersion 27; neue Schalter von selbst an.

## [1.40] – Sonntagscomic
### FEATURE
- Sonntags ohne Termine steht in der Terminspalte der neueste Comic von xkcd (Titel, bei Platz Mouseover-Text), oben „Heute frei · Morgen 10:00 …“. Der Comic muss mit mindestens 70 % seiner Größe passen, sonst der vorherige (bis zu acht zurück), sonst die Terminliste. Nicht im Nachrichtenfenster, nicht nachts. (Schalter „Sonntagscomic“ unter „Termine“, an)
### UPGRADE
- cfgVersion 26. Quelle und Lizenz: xkcd.com (CC BY-NC 2.5), Urheber und Nummer stehen im Bild.

## [1.39] – Pi-Zeile wird nicht mehr abgeschnitten
### BUGFIX
- Die Zeile „Pi: …“ der Wochenvorschau wurde bei mehreren Ausfällen mitten im Wort abgeschnitten. Sie wird jetzt schrittweise gekürzt (ruhige Werte, dann Details, dann „+3 weitere“); die volle Zeile steht im Log.

## [1.38] – Warnungen, volle Woche, Laufen der Woche, Monatsbild
### FEATURE
- Rotes Band mit Warnungen des Bevölkerungsschutzes (NINA) für den Wetter-Ort, auch im Nachtbild, in der Wochenvorschau und im Monatsbild; leichte Hinweise gelb. (Schalter und Regionalschlüssel unter „Warnungen (NINA)“)
- Wochenvorschau: „Woche: 21 h Termine · deutlich mehr als sonst“ mit Vergleich zum Schnitt der letzten acht Wochen und vollstem Tag.
- Wochenvorschau: „Laufen: 17,5 km · 3 Läufe“ aus einem Laufbuch in der Nextcloud (eine Zeile je Lauf: `Datum;Kilometer;Minuten`; Pfad unter „Wochenvorschau“).
- Monatsbild am Monatsersten (6–10 Uhr): Raster mit Terminpunkten, Reisen als Band, Feiertage (NRW), Geburtstage, rechts die Liste. (Einstellung „Monatsbild“ mit eigenem Zeitfenster)
### UPGRADE
- cfgVersion 25; vier neue Schalter von selbst an.

## [1.37] – Lauf-Fenster, Glätte-Hinweis, Polarlicht, Nachtbild aufgeräumt
### FEATURE
- Lauf-Fenster: Karte mit der besten Zeit für eine Runde (hell, trocken, −3 bis 26 °C, Böen unter 50 km/h, nicht glatt, frei von Terminen). (Schalter „Lauf-Fenster“ und „Mindestens … min am Stück“ unter „Wetter“)
- Glätte-Hinweis fürs Rad am Morgen (Reif, überfrierende Nässe, Schnee), als eigene Schätzung gestrichelt gerahmt. (Schalter „Glätte-Hinweis fürs Rad“)
- Polarlicht im Nachtbild bei starkem geomagnetischem Sturm (Kp ab 7, NOAA) und klarem Himmel. (Schalter „Polarlicht“ unter „Nachtbild“)
### ÄNDERUNG
- Das Nachtbild zeigt statt bis zu vier kleiner Zeilen eine größere Himmelszeile mit dem Wichtigsten (Polarlicht, Mondfinsternis, ISS, Sternschnuppen, Planeten); die Tageslänge steht links unter dem Sonnenaufgang.
### BUGFIX
- Termine im Nachtbild werden nicht mehr mitten durchgeschnitten; was nicht passt, wandert in „+ N weitere“.
### UPGRADE
- cfgVersion 24; drei neue Schalter von selbst an.

## [1.36] – Aufgeräumte Wetterseite
### ÄNDERUNG
- Wind und Böen teilen sich eine Kachel; der UV-Index erscheint erst ab Stufe 3 (im Sommer als fünfte Kachel); meist bleiben vier Kacheln mit größeren Zahlen. Die Bewölkungs-Ersatzkachel entfällt.
- Kleidungsempfehlung ohne Rahmen; Tageskurve ohne gepunktete Nachtflächen, mit kräftigerer Linie und mehr Platz.
### UPGRADE
- cfgVersion bleibt 23; nur Python und CSS geändert.

## [1.35] – 15 weitere Katzenposen
### FEATURE
- Neue Wetterlagen: Gewitter (Katze lugt unter einer Gewitterwolke über die Linie) und Nebel (hinter Nebelschwaden). Rangfolge: Sturm > Gewitter > Schnee > Regen > Nebel > Frost > Sonne.
- Posen zu Karten: Fernglas (Regenradar), Fahrradhelm (Rad) oder Haltestelle (Bus und Bahn), Niesen (Pollen), Schild (Wahlkampf-Karte), Landkarte (Zielort).
- Ort und Zeit: Zipfelmütze ab 22 Uhr, am Wochenende gelegentlich in der Hängematte.
- Fünf neue Alltagsposen (Laptop, Kopfhörer, Ball, Papierflieger, Seifenblasen), jetzt 24.

## [1.34] – 14 neue Katzenposen
### FEATURE
- Je Wetterlage drei wechselnde Posen (Regen, Schnee, Frost, Sonne, Sturm); die Reihenfolge wird täglich neu gemischt, nie zweimal dieselbe hintereinander.
- Drei neue Alltagsposen (jetzt 19); im Advent gelegentlich eine Lichterkette.
- Neue Displayfarbe Grün für Blätter.
### ÄNDERUNG
- Findet eine hohe Wetterpose keinen Platz, nimmt die Katze eine flache Pose derselben Wetterlage. Die Alltagsreihe ist länger, die Pose zu einer Uhrzeit weicht daher von 1.33 ab.

## [1.33] – Kalenderzugriff abgesichert
### SECURITY
- Der Zugang zur Nextcloud wurde abgesichert. Das Dashboard merkt sich, zu welcher Nextcloud das App-Passwort gehört (`nextcloud_pin.json`).
### ÄNDERUNG
- Nach einem Umzug der Nextcloud auf eine andere Adresse die Datei `nextcloud_pin.json` auf dem Pi löschen und die Einstellungen speichern; eine neue Adresse erst speichern, dann aktualisieren.
- Der Name des Schlüssels muss mit `NEXTCLOUD_` oder `NC_` beginnen.
- `http://` und „SSL-Zertifikat prüfen“ aus sind nur bei einer Nextcloud im Heimnetz möglich; im Internet ist `https://` Pflicht.

## [1.32] – Takt ohne Zug
### BUGFIX
- Bei ausgeschaltetem Zug oder ohne angehakten Wochentag zeichnete das Dashboard den ganzen Tag alle 5 Minuten neu, wenn InkyPis Wechselintervall 5 Minuten betrug. Jetzt gilt außerhalb eines Zugfensters immer die eingestellte Aktualisierung (Standard 15 min); im Zugfenster bleibt es bei 5 Minuten.
### ÄNDERUNG
- Die Einstellung „Alle … min neu zeichnen“ steht in einem eigenen Abschnitt „Aktualisierung“ am Ende der Einstellungen, auch bei ausgeschaltetem Zug. Das Dashboard verlängert InkyPis Wechselintervall nie.

## [1.31] – Nachtbild bis zum Rand
### ÄNDERUNG
- Die Silhouette im Nachtbild reicht links, rechts und unten bis an den Rand, passend zum Seitenverhältnis gezeichnet (nicht gestreckt); das Band ist höher, die Stadt größer. Mit ausgeschalteter Silhouette bleibt das Nachtbild mit Rahmen.
- Der Mond mit Katze hält am linken Rand Abstand.
### BUGFIX
- Am Höhepunkt eines Planeten konnte der Punkt der Venus hinter dem Mond verschwinden; er weicht jetzt aus.

## [1.30] – Wetter am Zielort
### FEATURE
- Liegt ein Termin mindestens 30 km vom Wetter-Ort entfernt, steht darunter eine Zeile mit dem Wetter dort („Musterstadt 10° · Regen ab 14 Uhr“) für Termine von heute und morgen. Ausgewertet wird die Dauer des Termins. Der Ort wird aus dem Ortsfeld erkannt; Kurznamen kennt das Dashboard über „Eigene Orte“ der Anfahrt. (Schalter „Wetter am Zielort“ unter „Termine“, an)
### ÄNDERUNG
- Der Regenhinweis am Termin gilt bei solchen Terminen nicht mehr für den Wetter-Ort; die Kleidungsempfehlung bleibt beim Wetter-Ort.
### BUGFIX
- Seit 1.16: Kam im Querformat eine siebte Kachel (Pollenflug) dazu, verschwand die Temperaturkurve und die Stundenzahlen wurden abgeschnitten. Jetzt fällt zuerst die Symbolzeile über der Kurve weg, bei weiterer Enge wird die Regenzeile niedriger.
### UPGRADE
- cfgVersion 23; die Einstellungen einmal speichern.

## [1.29] – Adventskranz, freie Abende
### FEATURE
- Vom 1. Advent bis Heiligabend steht neben dem Datum ein Adventskranz, pro Adventssonntag brennt eine Kerze mehr (Kopf der normalen Ansicht und der Wochenvorschau am Sonntagabend). (Schalter „Adventskranz“ unter „Festtage und Geburtstage“, an)
- Wochenvorschau: „Freie Abende: Di, Sa“ statt der Terminzahl; Abendfenster einstellbar (Standard 18–22 Uhr). Mehrtägige ganztägige Abwesenheiten zählen, eintägige nicht. (Schalter „Freie Abende“ unter „Wochenvorschau“, an)
### BUGFIX
- Bei Wochen über zwei Monate wurde quer das Wäsche-Schild abgeschnitten; der Zeitraum wird jetzt kurz geschrieben („30.11.–6.12.“).
### UPGRADE
- cfgVersion 22.

## [1.28] – Rhein auf echtem Pegel, Zustand des Pi
### FEATURE
- Nachtbild: Der Rhein steht so hoch wie am Pegel Bonn, mit rot-weißer Pegellatte, Wert und Pfeil (±5 cm seit gestern). Quelle: PEGELONLINE. Bei Ausfall oder Werten über 6 Stunden Alter fließt der Rhein wie bisher. (Schalter „Rhein auf echtem Pegel“ unter „Nachtbild“, an)
- Wochenvorschau: Zeile „Pi: …“ mit Ausfällen je Datenquelle, Neustarts, Unterspannung, Laufzeit, Höchsttemperatur und freiem Speicher der letzten 7 Tage; Datei `tagesdashboard_pi.json`. (Schalter „Zustand des Pi“ unter „Wochenvorschau“, an)
### UPGRADE
- cfgVersion 21; die Einstellungen einmal speichern.

## [1.27] – Katze in der Sitzung
### FEATURE
- Solange die Livestream-Karte steht, tritt die Katze ans Rednerpult; ab 21 Uhr schläft sie auf einem Stapel Aktenordner. Wie die anderen Anlass-Posen nur bei jeder zweiten Aktualisierung, aber vor dem Wetter.
### UPGRADE
- cfgVersion bleibt 20.

## [1.26] – Abgelehnte Einladungen ausgeblendet
### ÄNDERUNG
- Abgesagte Termine erscheinen weder in der Terminliste noch in Wochenvorschau, Anfahrt oder Wahlkampf-Karte; bei Serien fehlt nur der einzelne Termin. Erkannt wird man an der E-Mail-Adresse des Nextcloud-Kontos.
### UPGRADE
- cfgVersion bleibt 20.

## [1.25] – Livestream per QR-Code
### FEATURE
- Solange ein Termin mit passendem Stichwort läuft (z. B. „Sitzung“), steht oben in der Terminliste eine rot gerahmte Karte mit QR-Code zum Livestream, der Adresse zum Abtippen und dem Ende der Sitzung. Der Code ist etwa 17 mm groß (3 Pixel je Modul). Schalter, Stichwörter und Adresse sind einstellbar unter „Termine“.
### UPGRADE
- cfgVersion 20; enthält `lib/segno/` für den QR-Code.

## [1.24] – Überraschungen
### FEATURE
- Ein paar Überraschungen. Was es ist, bleibt offen.
### UPGRADE
- cfgVersion bleibt 19.

## [1.23] – Urlaubsbild, Wahlkampf-Karte, ISS-Überflug
### FEATURE
- Urlaubsbild: Ein mehrtägiger ganztägiger Termin mit „Urlaub“, „Reise“, „Ferien“ oder „Städtetrip“ zeigt eine Abfahrtstafel mit Reiseziel, Rückreisetag, „Noch 5 Tage“ und dem Wetter am Ziel neben dem Wetter zu Hause. Findet der Dienst keinen Ort, fehlt nur die Zielwetter-Spalte.
- Wahlkampf-Karte an Tagen mit passendem Termin (Stichwörter wie „Infostand“, „Plakat“, „Wahlkampf“), am Wahltag und am Vortag, mit Tagen bis zur Wahl; Wahlart und Termin einstellbar.
- ISS-Überflug im Nachtbild (nur auffällige Überflüge: mindestens 25° hoch, hell), bei klarem Himmel mit Bahn als gestrichelter Linie. Bahndaten von Celestrak, berechnet auf dem Pi.
### UPGRADE
- cfgVersion 19; einmal speichern. Enthält `lib/sgp4/`.

## [1.22] – „4° kälter als gestern“
### FEATURE
- Die Begründung unter der Kleidungsempfehlung nennt den Unterschied zum Vortag („4° kälter als gestern“), verglichen wird der kälteste gefühlte Wert im selben Zeitfenster wie die Empfehlung (DWD-Messwerte über Bright Sky). Abends „kälter als heute“. Erst ab 3 Grad Unterschied; fehlen gestern zu viele Stundenwerte, gibt es keinen Vergleich.
### ÄNDERUNG
- Wird die Zeile zu lang, fallen hintere Gründe weg; der Vergleich bleibt. Das Dashboard lädt dafür die Stundenwerte ab gestern 0 Uhr.
### UPGRADE
- cfgVersion 18, unverändert.

## [1.21] – Statusanzeige bei Ausfällen
### FEATURE
- Roter Punkt mit dem Namen der Quelle rechts im Kopf, sobald eine Datenquelle nicht antwortet; nach etwa 2 Stunden der volle Hinweis („Kalender seit 9:10 nicht erreichbar“). Überwacht werden Wetter, UV-Index, Kalender, Zug, Streckenmeldungen, Regenradar, Luftsensoren, Pollenflug, Anfahrt und jeder Nachrichten-Feed; eine Quelle erscheint nur, solange sie gebraucht wird. Bei Platzmangel kürzt das Dashboard selbst (höchstens drei Quellen).
- Das Log zeigt Beginn, Grund und Ende jedes Ausfalls (`journalctl -u inkypi.service | grep Status`).
### UPGRADE
- cfgVersion 18; ohne Ausfall pixelgleich zu 1.20.

## [1.20] – Neun neue Katzenposen
### FEATURE
- Fünf neue Alltags-Posen (jetzt 16) und vier Anlass-Posen: Zeitung im Nachrichtenfenster, Koffer bei der Zugkarte, Socke bei der Wäsche-Karte, Partyhütchen am Geburtstag. Eine Anlass-Pose kommt nur bei jeder zweiten Aktualisierung; Vorrang: Geburtstag vor Wetter vor den übrigen Anlässen.

## [1.19] – Helle Planeten
### FEATURE
- Nachtbild: Zeile zu Venus, Jupiter, Mars oder Saturn, wenn der Höhepunkt höchstens 14 Tage entfernt ist; am Höhepunkt bei klarem Himmel zusätzlich ein großer Punkt (Venus niedrig, Oppositionen hoch). Die Zeile endet einen Tag nach dem Höhepunkt. Von Hand recherchierte Daten (Stand November 2026), die nach ihrem Ende aufgefrischt werden müssen. (Schalter „Helle Planeten anzeigen“ unter „Nachtbild“, an)
### UPGRADE
- cfgVersion 18; einmal speichern.

## [1.18] – Mondfinsternisse
### FEATURE
- Nachtbild: Zeile zu den nächsten von Bonn aus sichtbaren Mondfinsternissen (höchstens 45 Tage voraus); bei totalen Finsternissen färbt sich der Mond rötlich. Terminliste von Hand recherchiert (bis Mitte 2030), Sonnenfinsternisse sind nicht enthalten. (Schalter „Mondfinsternisse anzeigen“ unter „Nachtbild“, an)
### UPGRADE
- cfgVersion 17; einmal speichern.

## [1.17] – Sternschnuppenströme
### FEATURE
- Nachtbild: Zeile, sobald einer von elf Meteorströmen aktiv ist, in der Maximumnacht mit Fallrate; bei Quadrantiden, Perseiden und Geminiden zusätzlich Sternschnuppen am Himmel (nur im Maximum und bei klarem Himmel). Feste Kalendertabelle der IMO. (Schalter „Sternschnuppenströme anzeigen“ unter „Nachtbild“, an)
### UPGRADE
- cfgVersion 16; einmal speichern.

## [1.16] – Pollenflug
### FEATURE
- Breite Kachel im Wetterbereich („Birke mittel +1 weitere“), sobald eine gewählte Pollenart die eingestellte Stufe erreicht; gelb = mittel, rot = hoch. Alle acht Pollenarten einzeln abwählbar, „Zeigen ab“ gering/mittel/hoch, Teilregion einstellbar. Quelle: Pollenflug-Gefahrenindex des DWD. (Schalter „Pollenflug anzeigen“ unter „Wetter“, an)
### UPGRADE
- cfgVersion 15; einmal speichern.

## [1.15] – Katze auf dem Mond
### FEATURE
- Nachtbild: Die Katze schläft eingerollt auf dem Mond; der Mond steht etwas größer und tiefer, Wolken schieben sich nur vor den Mond. (Option „Auch im Nachtbild“ unter „Katze“, an)
- Drei neue Posen für tagsüber (gähnt, jagt den Schwanz, liegt auf dem Rücken); jetzt elf Alltags- und vier Wetter-Posen.
### UPGRADE
- cfgVersion 14; einmal speichern.

## [1.14] – Die Katze
### FEATURE
- Eine kleine Linien-Katze sitzt bei jeder Aktualisierung an einem anderen freien Platz (Kopfzeile oder Tageslinien); zwei Aktualisierungen hintereinander zeigen nie dieselbe Pose. Acht Alltags-Posen.
- Wetterkatze: Schirm bei Regen, roter Schal bei Frost oder Schnee, Sonnenbad ab 15 °C, geduckt bei Böen ab 60 km/h. (Option „Sie passt sich dem Wetter an“, an)
- Nur in der normalen Ansicht; ohne Katze pixelgleich zu 1.13. (Schalter „Katze“, an)
### UPGRADE
- cfgVersion 13.

## [1.13] – Streckenmeldungen
### FEATURE
- Vorwarnung mit Gleis-Symbol unter der Zugkarte, wenn auf dem Weg des Zuges eine Störung, Baustelle oder (eine Stunde lang) behobene Störung gemeldet ist, bevor die Bahn den Zug selbst als gestört meldet. Immer gelb; Rot nur bei Meldungen der Bahn zum eigenen Zug. Es zählen nur Meldungen zur eigenen Linie, die Orte zwischen Einstieg und Ausstieg nennen; dafür muss der Ausstieg eingetragen sein. (Option unter „Zug“, an)
- Quelle: VRR Open Service (opendata-oepnv.de), höchstens alle 10 Minuten und nur im Zugfenster. Fällt er aus, sieht die Zugkarte aus wie bisher.
### UPGRADE
- cfgVersion 12.

## [1.12] – Luftqualität
### FEATURE
- Karte bei mäßiger oder schlechterer Luft („Feinstaub erhöht · mäßig“, PM2,5/PM10, Sensorzahl, kurzer Hinweis): gelb = mäßig, rot = schlecht, dicker Rahmen = sehr schlecht. Daten der Bürgersensoren von sensor.community im Umkreis (Standard 3 km); bei hoher Luftfeuchte (ab 80 %) oder zu wenigen Sensoren Ersatz durch eine amtliche Messstation des Umweltbundesamts. Einstufung nach dem UBA-Index (Grenzen seit 2025). Optional Ozon und Stickstoffdioxid der Station. (Schalter „Luftqualität“ unter „Wetter“, an; Umkreis, Messstation und „Zeigen ab“ einstellbar)
### UPGRADE
- cfgVersion 11.

## [1.11] – Regenradar und Frankreich
### FEATURE
- Regenradar-Karte, wenn in den nächsten zwei Stunden Regen kommt („Regen 16:35–17:05 · mäßig · ab 17:45 wieder“) mit Fünf-Minuten-Balken, bei starkem Regen roter Rahmen. Radar des DWD über Bright Sky, gezählt wird der stärkste Wert im Umkreis von einem Kilometer. (Schalter „Regenradar“ unter „Wetter“, an)
- Vierte Nachrichtenebene „France“: eine Schlagzeile quer, hochkant bis zu zwei, im Original; Liveticker und Videos werden übersprungen. Anderer Feed einstellbar; fällt als Erstes weg, wenn es eng wird. (Schalter unter „Nachrichten am Morgen“, aus)
### BUGFIX
- InkyPi teilte dem Browser den Zeichensatz nicht mit; bei vielen Akzenten erschien „Ã©“ statt „é“. Das Dashboard (und Wetter und Kalender) gibt UTF-8 jetzt selbst an.
### UPGRADE
- cfgVersion 10; einmal speichern (das Radar ist sofort an, Frankreich muss eingeschaltet werden).

## [1.10] – Aufgeräumte Einstellungen
### ÄNDERUNG
- Die Einstellungsseite ist neu gegliedert: Abschnitte in der Reihenfolge des Tages, ein Hauptschalter je Funktion (die Einstellungen darunter sind eingerückt und werden blass, wenn sie aus ist; Werte bleiben gespeichert). Längere Erklärungen stehen hinter „So wird entschieden“ bzw. „Aktualisierung und API-Schlüssel“, Wochentage des Zuges als Schalter, Geburtstage auf dem Handy als Karten. Schlüsselname, SSL-Prüfung und „Schärfer auf Inky-Displays“ stehen unter „Erweitert“.
### BUGFIX
- Bei sehr alten Einstellungen ohne Versionsnummer zeigte die Seite ein gespeichertes „aus“ als „an“.
### UPGRADE
- cfgVersion 9; alle Schlüssel heißen wie vorher.

## [1.9] – Festtage und Geburtstage
### FEATURE
- Gruß im Kopf (Weihnachten, Silvester, Neujahr, „Alles Gute, …!“ am Geburtstag).
- Festbilder: Heiligabend (17–23 Uhr), Silvester (ab 22 Uhr Feuerwerk mit Fallblattanzeige, um Mitternacht „Frohes neues Jahr“ bis 2 Uhr) und am Geburtstag morgens (6–10 Uhr) der Name in Folienballons, mit Jahr auch das Alter in Gold.
- Geburtstage im Haushalt: Name, Tag und Monat, Jahr freiwillig; Fehler werden vor dem Speichern markiert. (Abschnitt „Festtage und Geburtstage“, an)

## [1.8] – Anfahrt zu Terminen
### FEATURE
- Vor dem Ort jedes Termins von heute und morgen steht, wann man los muss („Los 16:08 · Bus 610“, „Los 16:19 · Rad“), bei Folgeterminen „weiter 17:38 · …“. Etwa 2 Stunden vor der Abfahrt erscheint oben eine Aufbruch-Karte mit Abfahrt, Verbindung (Verspätung in Rot) und dem Grund für Rad oder ÖPNV.
- Rad nur bei schönem, sicher trockenem Wetter auf allen Wegen einer Terminkette (kein Niederschlag, Regenrisiko unter 30 %, keine Böen ab 50 km/h, keine Glätte), sonst Bus und Bahn für die ganze Kette.
- Einstellbar: Pause bis zur Kette (Standard 90 min), Ankunft vor Beginn (5 min), Startort, Heimweg, „Eigene Orte“ (`Name = Adresse` oder Koordinaten). Termine ohne Ort oder mit „Video“, „online“, „Zoom“ werden übersprungen.
- Quelle: Transitous (DELFI-Fahrplan, Echtzeit je nach Region). Ist der Dienst nicht erreichbar, schätzt das Dashboard aus der Entfernung („ca.“).
