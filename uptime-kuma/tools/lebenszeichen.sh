#!/bin/bash
# Meldet, wenn der ganze Homeserver (oder Strom/Internet zuhause) ausfällt – ohne Home Assistant und ohne eigenen
# Server draußen. Trick ("Totmannschalter", https://docs.ntfy.sh/publish/#scheduled-delivery):
# Alle 10 Minuten wird bei ntfy.sh eine Nachricht für "in 25 Minuten" hinterlegt und die vorige damit ersetzt.
# Lebt der Server, kommt sie nie an. Bleibt er stumm, stellt ntfy.sh sie zu.
# Thema (geheim, wer es kennt, kann mitlesen und schreiben): uptime-kuma/.ntfy-thema, nicht im Repo.
# Start: systemd-Benutzer-Timer lebenszeichen.timer. Test: lebenszeichen.sh --test
set -uo pipefail
cd "$(dirname "$0")/.."
THEMA=$(<.ntfy-thema)
STAND=${XDG_STATE_HOME:-$HOME/.local/state}/lebenszeichen; mkdir -p "$STAND"
FRIST=${FRIST:-25}   # Minuten ohne Lebenszeichen bis zur Nachricht

senden() {   # senden <Kennung> <Titel> <Text> <Priorität> <Symbol> [Verzögerung]
    T="$THEMA" K="$1" TITEL="$2" TEXT="$3" P="$4" S="$5" D="${6:-}" python3 -c '
import json, os
e = os.environ
d = dict(topic=e["T"], sequence_id=e["K"], title=e["TITEL"], message=e["TEXT"], priority=int(e["P"]), tags=[e["S"]])
if e["D"]: d["delay"] = e["D"]
print(json.dumps(d))' | curl -fsS -o /dev/null -m 20 --retry 2 -H 'Content-Type: application/json' --data-binary @- https://ntfy.sh/
}

if [ "${1:-}" = --test ]; then
    senden test "Test vom Homeserver" "Wenn du das liest, funktioniert die Ausfall-Meldung." 3 white_check_mark; exit
fi

# War er länger weg als die Frist, ist die Ausfall-Nachricht angekommen -> Entwarnung
jetzt=$(date +%s)
letztes=$(cat "$STAND/letztes" 2>/dev/null || echo "$jetzt")
weg=$(( (jetzt - letztes) / 60 ))

senden ausfall "Homeserver meldet sich nicht" \
    "Seit etwa $FRIST Minuten kein Lebenszeichen. Entweder ist zuhause Strom oder Internet weg, oder der Server hängt." \
    5 rotating_light "${FRIST}m" || exit 1
echo "$jetzt" > "$STAND/letztes"
if [ "$weg" -ge "$FRIST" ]; then
    senden wieder "Homeserver ist wieder da" "Er war etwa $weg Minuten nicht erreichbar." 3 white_check_mark
fi

# Wer überwacht die Überwachung? Uptime Kuma zweimal hintereinander stumm -> einmal melden
if curl -fsS -o /dev/null -m 15 http://127.0.0.1:3001/; then
    [ "$(cat "$STAND/kuma" 2>/dev/null || echo 0)" -ge 2 ] && senden kuma "Uptime Kuma läuft wieder" "Ausfälle werden wieder gemeldet." 3 white_check_mark
    echo 0 > "$STAND/kuma"
else
    n=$(( $(cat "$STAND/kuma" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$STAND/kuma"
    [ "$n" -eq 2 ] && senden kuma "Uptime Kuma läuft nicht" "Einzelne Dienste werden gerade nicht überwacht." 4 warning
fi
exit 0
