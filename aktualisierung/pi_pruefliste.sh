#!/usr/bin/env bash
# Prüfliste für den Pi (seit 1.83): Welche Funktionen des Tagesdashboards laufen wirklich, welche scheitern still?
#
# Aufruf auf dem Pi:   bash pi_pruefliste.sh [Tage]        (Standard: 7 Tage)
#
# Liest nur das Journal von inkypi.service und gibt je Funktion eine Zeile aus:
#   läuft    mindestens ein Erfolgseintrag, und der letzte Ausfall (falls einer) liegt davor
#   FEHLER   die Statusanzeige meldete einen Ausfall, und danach kam kein Erfolgseintrag mehr
#   unklar   Erfolg und Ausfall wechseln sich ab oder der Ausfall ist neuer als der Erfolg – nachsehen
#   keine Spur  nie ein Eintrag: Funktion ausgeschaltet, nie dran gewesen (Zug nur dienstags …) oder sie läuft ohne Log
# Gezeigt werden nur Zählungen, Uhrzeiten und der Grund des letzten Ausfalls; keine Termine, Orte oder Schlüssel.
set -u
DAYS="${1:-7}"
case "$DAYS" in ''|*[!0-9]*) echo "Aufruf: bash $0 [Tage]"; exit 2;; esac
LOG="$(journalctl -u inkypi.service --since "$DAYS days ago" -o short-iso --no-pager 2>/dev/null)"
if [ -z "$LOG" ]; then
  echo "Kein Journal von inkypi.service gefunden (läuft der Dienst? Brauchst du sudo?)"; exit 1
fi

# Name in der Statusanzeige | Muster eines Erfolgseintrags (Extended Regex)
FEATURES='Wetter|Bright Sky|Wetter:
Kalender|Kalender:|Kalender
Zug|Zug|Zugdaten
Strecke|Strecke: |Strecken
Anfahrt|Anfahrt: |Anfahrt
Plan B|Plan B: |Plan B
Radar|Radar|Regen in den nächsten
Luft|Luft: |Luft:
Pollen|Pollen: |Pollenflug
Klimadaten|Klimadaten: |Klimadaten
Schnee|Schnee: |Schnee
Pegel|Pegel: |Pegel
Warnungen|Warnungen: |NINA
Polarlicht|Polarlicht: |Polarlicht
ISS|ISS: |ISS
Comic|xkcd|xkcd
Zielort|Zielort: |Zielort
Weiter|Weiter|Weiter'

printf '%-12s %-11s %6s %6s  %s\n' "Funktion" "Urteil" "Erfolg" "Ausfall" "letzter Ausfall (Grund)"
echo "$FEATURES" | while IFS='|' read -r NAME PAT1 PAT2; do
  [ -z "$NAME" ] && continue
  PAT="$(printf '%s' "$PAT1" | sed 's/ $//')"
  OKLINES="$(printf '%s\n' "$LOG" | grep -E "(tagesdashboard|plugins).*(${PAT}|${PAT2:-$PAT})" | grep -vE "Status: .*(nicht erreichbar|wieder erreichbar)|WARNING|ERROR" )"
  FAILLINES="$(printf '%s\n' "$LOG" | grep -E "Status: ${NAME} nicht erreichbar")"
  BACK="$(printf '%s\n' "$LOG" | grep -E "Status: ${NAME} wieder erreichbar")"
  OKN=$(printf '%s' "$OKLINES" | grep -c .)
  FAILN=$(printf '%s' "$FAILLINES" | grep -c .)
  LASTOK="$(printf '%s' "$OKLINES" | tail -1 | cut -d' ' -f1)"
  LASTFAIL="$(printf '%s' "$FAILLINES" | tail -1 | cut -d' ' -f1)"
  LASTBACK="$(printf '%s' "$BACK" | tail -1 | cut -d' ' -f1)"
  if [ "$FAILN" -eq 0 ] && [ "$OKN" -gt 0 ]; then V="läuft"
  elif [ "$FAILN" -eq 0 ]; then V="keine Spur"
  elif [ -n "$LASTBACK" ] && [[ "$LASTBACK" > "$LASTFAIL" ]]; then V="läuft"      # Ausfall ist wieder behoben
  elif [ "$OKN" -eq 0 ] || [[ "$LASTFAIL" > "$LASTOK" ]]; then V="FEHLER"
  else V="unklar"; fi
  REASON="$(printf '%s' "$FAILLINES" | tail -1 | sed -E 's/.*nicht erreichbar \((.*)\)$/\1/' | cut -c1-70)"
  [ "$FAILN" -eq 0 ] && REASON=""
  [ -n "$LASTFAIL" ] && REASON="${LASTFAIL:5:11} ${REASON}"
  printf '%-12s %-11s %6s %6s  %s\n' "$NAME" "$V" "$OKN" "$FAILN" "$REASON"
done

echo
echo "Takt und Bildzeit (Stichprobe):"
printf '%s\n' "$LOG" | grep -E "Zeiten|Bild .* s \(" | tail -2 | cut -c1-150
printf '%s\n' "$LOG" | grep -cE "Image already displayed" | sed 's/^/übersprungene Neuzeichnungen (Bild unverändert): /'
printf '%s\n' "$LOG" | grep -E "Keine Verbindung seit" | tail -1 | cut -c1-120
echo
echo "Hinweis: „keine Spur“ ist kein Fehler (Funktion aus oder nicht dran gewesen); „FEHLER“ heißt: gemeldeter Ausfall ohne spätere Genesung."
