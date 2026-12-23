#!/usr/bin/env python3
"""Vergleicht die Entitäten, die dieses Repo benutzt, mit denen in der eigenen Home-Assistant-Instanz.

  python3 tools/entitaeten.py              # welche fehlen in HA? (Token in homeassistant/.ha-token)
  python3 tools/entitaeten.py --liste      # ohne HA: alle benutzten Entitäten mit Fundstelle

Fehlt eine Entität, entweder in HA umbenennen (Einstellungen → Geräte → Entitäts-ID) oder den Teil weglassen.
Einzelne Treffer sind Dienste oder Beispiele aus Kommentaren, die Liste ist also eher zu lang als zu kurz.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
HA = "http://127.0.0.1:8123"
ARTEN = ("alarm_control_panel|binary_sensor|button|calendar|climate|device_tracker|image|light|lock|media_player|number|person|"
         "select|sensor|switch|todo|vacuum|weather")
MUSTER = re.compile(rf"(?<![\w./])({ARTEN})\.([a-z0-9][a-z0-9_]*[a-z0-9])(?![\w(*~])")
DIENSTE = {"turn_on", "turn_off", "toggle", "press", "set_value", "select_option", "set_temperature", "set_hvac_mode", "set_fan_mode",
           "get_events", "create_event", "get_items", "add_item", "remove_item", "update_item", "play_media", "browse_media",
           "media_play", "media_pause", "media_stop", "media_play_pause", "media_next_track", "media_previous_track", "volume_set",
           "volume_up", "volume_down", "start", "pause", "stop", "return_to_base", "send_command", "get_forecasts", "set_preset_mode",
           "set_swing_mode", "media_seek", "shuffle_set", "repeat_set"}
ORTE = ("homeassistant/config", "homeassistant/dashboards", "esphome/designs", "ki-assistent", "homepage/config")


def benutzte():
    funde = {}
    for ort in ORTE:
        for p in sorted((WURZEL / ort).rglob("*")):
            if not p.is_file() or p.suffix in (".png", ".md", ".pyc"):
                continue
            for art, name in MUSTER.findall(p.read_text(encoding="utf-8", errors="replace")):
                if name not in DIENSTE:
                    funde.setdefault(f"{art}.{name}", set()).add(p.relative_to(WURZEL).as_posix())
    return funde


def main():
    funde = benutzte()
    if "--liste" not in sys.argv[1:]:
        token = (WURZEL / "homeassistant" / ".ha-token").read_text().strip()
        anfrage = urllib.request.Request(HA + "/api/states", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(anfrage, timeout=30) as r:
            da = {z["entity_id"] for z in json.load(r)}
        funde = {e: wo for e, wo in funde.items() if e not in da}
        print(f"{len(funde)} benutzte Entitäten fehlen in Home Assistant:")
    for e, wo in sorted(funde.items()):
        print(f"{e:62} {', '.join(sorted(wo)[:3])}{' …' if len(wo) > 3 else ''}")


if __name__ == "__main__":
    main()
