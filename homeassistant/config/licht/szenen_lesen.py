"""Liest aus scenes.yaml (Szenen-Editor von Home Assistant) die Sollwerte der Wohnzimmerlampe.

Ausgabe (JSON) für sensor.wohnzimmerlampe_szenen; daraus erkennt sensor.display_licht die aktive Szene.
"""
import json
import pathlib

import yaml

LAMPEN = [f"light.wohnzimmer_{h}_{s}" for h in ("oben", "unten") for s in ("links", "rechts")]
# Die drei Tasten am Display haben feste Namen, auch wenn die Szene in HA umbenannt wird
# (wohnzimmerlampe_lesen heißt "Stimmung"; die Kennung bleibt, daran hängen Display und Dashboard)
TASTEN = {"wohnzimmerlampe_fernsehen": "Fernsehen", "wohnzimmerlampe_lesen": "Stimmung", "wohnzimmerlampe_standard": "Standard"}

szenen = {}
for s in yaml.safe_load((pathlib.Path(__file__).parent.parent / "scenes.yaml").read_text()) or []:
    werte = {}
    for e in LAMPEN:
        z = (s.get("entities") or {}).get(e)
        if z is None:
            continue
        if not isinstance(z, dict):
            z = {"state": z}
        an = z.get("state") in ("on", True)
        werte[e] = {"an": an}
        if an:
            werte[e] |= {"h": z.get("brightness"), "k": z.get("color_temp_kelvin"), "hs": z.get("hs_color"),
                         "modus": z.get("color_mode") or ("color_temp" if z.get("color_temp_kelvin") else "hs")}
    if werte:
        name = TASTEN.get(str(s.get("id")), str(s.get("name", "Szene")))
        szenen[name.replace(";", ",")] = werte
print(json.dumps({"anzahl": len(szenen), "szenen": szenen}, ensure_ascii=False))
