#!/bin/bash
# Tägliches Homeserver-Backup auf Person1s PC (Windows-Freigabe). Der systemd-Timer homeserver-backup.timer
# ruft das Skript von 12:00 bis 23:30 alle 30 Minuten mit "--taeglich" auf: Ist der PC an und heute noch kein
# Backup gelaufen, wird gesichert – höchstens einmal am Tag. PC aus = nur 3 Sekunden Verbindungsversuch.
# Nach einem echten Fehler gibt es heute keinen weiteren Versuch (sonst sperrt Windows evtl. das Konto).
# Ohne "--taeglich" (von Hand) wird immer gesichert.
#
# Ablauf: PC erreichbar? -> InfluxDB-Backup -> sichern.py (Container, liest alles konsistent,
# auch root-eigene Dateien) nach ~/backups/staging -> restic (verschlüsselt, nur Änderungen)
# über rclone/SMB auf den PC -> alte Stände ausdünnen -> Zwischenkopie löschen -> Meldung an HA.
#
# Zugangsdaten (nicht im Repo): .backup-env (PC + Windows-Benutzer), .restic-passwort
# Manuell starten: ~/homeserver/backup/homeserver-backup.sh
#  , Log: journalctl --user -u homeserver-backup
set -uo pipefail
{   # Klammer bis zum Ende: Bash liest alles vorab ein, Änderungen am Skript stören einen laufenden Lauf nicht

DIR="$(cd "$(dirname "$0")" && pwd)"
BIN="$DIR/bin"
STAGING="$HOME/backups/staging"
STAND="$HOME/backups/.letzter-lauf"   # "JJJJ-MM-TT ok|fehler|pc_aus" des letzten Laufs
HEUTE=$(date +%F)
HA_URL="http://127.0.0.1:8123"
HA_IMAGE="ghcr.io/home-assistant/home-assistant:stable"   # hat Python + SQLite, liegt eh schon da

# shellcheck source=/dev/null
source "$DIR/.backup-env"     # PC_HOST, PC_FREIGABE, SMB_USER, SMB_PASS_OBSCURED
export RESTIC_PASSWORD_FILE="$DIR/.restic-passwort"
export RESTIC_REPOSITORY="rclone:pc:${PC_FREIGABE}/restic"
export RCLONE_CONFIG_PC_TYPE=smb
export RCLONE_CONFIG_PC_HOST="$PC_HOST"
export RCLONE_CONFIG_PC_USER="$SMB_USER"
export RCLONE_CONFIG_PC_PASS="$SMB_PASS_OBSCURED"
export RCLONE_CONFIG_PC_DOMAIN="${SMB_DOMAIN:-WORKGROUP}"
# Bei falschem Passwort nicht mehrfach probieren, sonst sperrt Windows das Konto
export RCLONE_LOW_LEVEL_RETRIES=1 RCLONE_RETRIES=1
RESTIC=("$BIN/restic" -o "rclone.program=$BIN/rclone")

melden() {   # Ereignis homeserver_backup an HA (Status ok / fehler / pc_aus)
    local daten
    daten=$(python3 -c 'import json,sys; print(json.dumps({"status": sys.argv[1], "text": sys.argv[2], "dauer_min": sys.argv[3], "groesse": sys.argv[4]}))' \
        "$1" "$2" "${3:-}" "${4:-}")
    curl -s -m 10 -X POST -H "Authorization: Bearer $(cat "$HOME/homeassistant/.ha-token")" \
        -H "Content-Type: application/json" "$HA_URL/api/events/homeserver_backup" -d "$daten" >/dev/null || true
}

aufraeumen() {   # Zwischenkopie löschen (Dateien können root gehören -> über Container)
    [ -d "$STAGING" ] || return 0
    docker run --rm --network none --entrypoint sh --security-opt label=disable \
        -v "$STAGING:/out" "$HA_IMAGE" -c 'rm -rf /out/* /out/.[!.]* 2>/dev/null; true'
    rmdir "$STAGING" 2>/dev/null || true
}

merken() { mkdir -p "$(dirname "$STAND")"; echo "$HEUTE $1" > "$STAND"; }

fehler() { echo "FEHLER: $1"; merken fehler; aufraeumen; melden fehler "$1"; exit 1; }

START=$(date +%s)

# 0) Timer: heute schon gesichert oder gescheitert? Dann ist nichts zu tun. Nie zwei Läufe gleichzeitig.
mkdir -p "$HOME/backups"
exec 9>"$HOME/backups/.sperre"
flock -n 9 || { echo "Es läuft schon ein Backup."; exit 0; }
LETZTER=$(cat "$STAND" 2>/dev/null || true)
if [ "${1:-}" = "--taeglich" ]; then
    case "$LETZTER" in "$HEUTE ok"|"$HEUTE fehler") exit 0 ;; esac
fi

# 1) PC da? (ein Verbindungsversuch auf den Windows-Freigabe-Port 445)
if ! timeout 3 bash -c "echo > /dev/tcp/$PC_HOST/445" 2>/dev/null; then
    # nur einmal am Tag melden, die weiteren Versuche bleiben still
    if [ "$LETZTER" != "$HEUTE pc_aus" ]; then
        echo "PC $PC_HOST nicht erreichbar – nächster Versuch in 30 Minuten."
        merken pc_aus
        melden pc_aus "PC war um $(date +%H:%M) nicht erreichbar"
    fi
    exit 0
fi

aufraeumen
mkdir -p "$STAGING/datenbanken"

# 2) InfluxDB (Messdaten) konsistent sichern
docker exec influxdb sh -c 'rm -rf /tmp/influx-backup && influx backup /tmp/influx-backup' >/dev/null \
    && docker cp influxdb:/tmp/influx-backup "$STAGING/datenbanken/influxdb" >/dev/null \
    && docker exec influxdb rm -rf /tmp/influx-backup \
    || fehler "InfluxDB-Backup fehlgeschlagen"

# 3) Alles andere (SQLite per Online-Backup, Immich-Dump, Systemeinstellungen)
docker run --rm --name homeserver-backup --network none --entrypoint python3 \
    --security-opt label=disable \
    -v "$HOME:/h" -v "$STAGING:/out" -v "$DIR/sichern.py:/sichern.py:ro" \
    "$HA_IMAGE" /sichern.py "$(id -u)" "$(id -g)" \
    || fehler "Kopieren (sichern.py) fehlgeschlagen"

# 4) Restic: beim ersten Mal das Archiv auf dem PC anlegen, hängende Sperren lösen, sichern
if ! "${RESTIC[@]}" cat config >/dev/null 2>&1; then
    "${RESTIC[@]}" init || fehler "Restic-Archiv auf dem PC konnte nicht angelegt werden"
fi
"${RESTIC[@]}" unlock >/dev/null 2>&1 || true
( cd "$STAGING" && "${RESTIC[@]}" backup --host homeserver --tag taeglich . ) \
    || fehler "Übertragung auf den PC abgebrochen"

# 5) Alte Stände ausdünnen: 7 Tage, 4 Wochen, 6 Monate
"${RESTIC[@]}" forget --host homeserver --keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune >/dev/null \
    || echo "Warnung: Ausdünnen fehlgeschlagen (Backup selbst ist ok)"

GROESSE=$(du -sh "$STAGING" | cut -f1)
aufraeumen
DAUER=$(( ($(date +%s) - START + 59) / 60 ))
merken ok
echo "Backup ok ($GROESSE, $DAUER min)"
melden ok "Backup ok" "$DAUER" "$GROESSE"
exit 0
}
