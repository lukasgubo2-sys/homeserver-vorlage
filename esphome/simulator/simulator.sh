#!/bin/bash
# Display-Simulator: baut die erzeugte Display-YAML als Programm und fotografiert die Seiten – ohne das echte Display.
#   simulator.sh bauen [Design]   Design bauen, z. B. farbig (ohne Angabe: das laufende)
#   simulator.sh fotos [Seite …]  aktuelle HA-Werte holen, Bilder nach esphome/simulator/arbeit/bilder/
#       --sonderfaelle            statt der echten Werte: Unwetter, Einspeisung, alles an … (sonderfaelle.json)
#   simulator.sh design <Design>  Vorschaubilder fürs Repo (mit Beispielwerten, siehe designs/design.py bilder)
#   simulator.sh weg              Container löschen
# Läuft in einem eigenen Netz (Home Assistant entdeckt das Schein-Display nicht) und ohne Zugangsdaten im Container.
set -euo pipefail
HIER="$(cd "$(dirname "$0")" && pwd)"; ARBEIT="$HIER/arbeit"; ESP="$HIER/.."; NAME=display-simulator
mkdir -p "$ARBEIT"
an() {
    docker image inspect $NAME >/dev/null 2>&1 || docker build -q -t $NAME "$HIER" >/dev/null
    [ "$(docker inspect -f '{{.State.Running}}' $NAME 2>/dev/null)" = true ] && return
    docker rm -f $NAME >/dev/null 2>&1 || true
    docker run -d --name $NAME --entrypoint sh --security-opt label=disable --cpus 6 --memory 3g -e TZ=Europe/Berlin -w /arbeit \
        -v "$ARBEIT:/arbeit" -v "$HIER:/werkzeug:ro" $NAME \
        -c 'Xvfb :9 -screen 0 800x480x24 >/dev/null 2>&1 & exec sleep infinity' >/dev/null
}
case "${1:-}" in
bauen)
    python3 "$ESP/designs/design.py" yaml "${2:-$(cat "$ESP/config/.design-aktiv")}" "$ARBEIT/quelle"
    an
    docker exec $NAME sh -c 'python3 /werkzeug/umbauen.py && cp /arbeit/quelle/display_helpers.h /arbeit/ && esphome compile sim.yaml > bau.log 2>&1' \
        && echo "gebaut" || { grep -E "error|Error|ERROR|INVALID|\[.*\]:" "$ARBEIT/bau.log" | head -30 || true; tail -25 "$ARBEIT/bau.log"; exit 1; }
    ;;
fotos)
    shift; an
    curl -sf -m 10 -H "Authorization: Bearer $(cat "$HOME/homeassistant/.ha-token")" http://127.0.0.1:8123/api/states > "$ARBEIT/zustaende.json"
    docker exec $NAME sh -c 'pkill -x program; sleep 0.3; true'
    docker exec -d -e DISPLAY=:9 -e SDL_VIDEODRIVER=x11 $NAME sh -c '.esphome/build/simulator/.pioenvs/simulator/program > lauf.log 2>&1'
    docker exec $NAME python3 /werkzeug/fotos.py "$@"
    ;;
design)
    "$0" bauen "$2"
    "$0" fotos --beispiel home energie klima licht essen einstellungen
    ;;
weg) docker rm -f $NAME ;;
*) grep '^#' "$0" | sed 's/^# \?//'; exit 1 ;;
esac
