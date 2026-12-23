#!/bin/sh
# KI-Assistent in Home Assistant einrichten (Zustand aus ../ki.yaml). Details: ki_einrichten.py
#   sh ~/homeserver/ki-assistent/tools/ki_einrichten.sh            # einrichten
#   sh ~/homeserver/ki-assistent/tools/ki_einrichten.sh --probe    # nur anzeigen
# Der bisherige Freigabe-Stand wird vorher in ../sicherung/ gespeichert (nicht im Repo).
set -e
DIR="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$DIR/sicherung"
SICHERUNG="$DIR/sicherung/freigaben-$(date +%Y%m%d-%H%M%S).json"
docker exec -i \
  -e HA_TOKEN="$(cat "$HOME/homeassistant/.ha-token")" \
  -e KI_CONFIG="$(cat "$DIR/ki.yaml")" \
  -e KI_PROMPT="$(cat "$DIR/prompt.md")" \
  homeassistant python3 - "$@" < "$DIR/tools/ki_einrichten.py" > "$SICHERUNG" || { rm -f "$SICHERUNG"; exit 1; }
[ -s "$SICHERUNG" ] || rm -f "$SICHERUNG"
case " $* " in *" --probe "*) rm -f "$SICHERUNG" ;; *) echo "Sicherung der vorherigen Freigaben: $SICHERUNG" ;; esac
