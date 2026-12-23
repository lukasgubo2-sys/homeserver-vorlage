"""Spielt dem simulierten Display die echten Home-Assistant-Werte vor und fotografiert Seiten.
Aufruf im Container: fotos.py [Seite ...]   (ohne Angabe: alle) -> /arbeit/bilder/<seite>.png
/arbeit/szenario.json (optional): {"sensor.x": "Wert", "sensor.y|attribut": "Wert"} überschreibt Werte zum Testen."""
import asyncio, json, os, subprocess, sys
from aioesphomeapi import APIClient

STAND = {x['entity_id']: x for x in json.load(open('/arbeit/zustaende.json'))}
BEISPIEL = '--beispiel' in sys.argv   # erfundene Termine usw. für die Vorschaubilder im Repo
if BEISPIEL: sys.argv.remove('--beispiel')
SZENARIO = json.load(open('/werkzeug/beispielwerte.json' if BEISPIEL else '/arbeit/szenario.json')) if BEISPIEL or os.path.exists('/arbeit/szenario.json') else {}

def wert(entity, attribut):
    k = f'{entity}|{attribut}' if attribut else entity
    if k in SZENARIO: return SZENARIO[k]
    x = STAND.get(entity)
    if not x: return None
    v = x['attributes'].get(attribut) if attribut else x['state']
    return v if v is None or isinstance(v, str) else str(v)   # Listen kommen wie bei HA als "[1, 2]"

async def main():
    c = APIClient('127.0.0.1', 6053, None)
    for versuch in range(40):
        try:
            await c.connect(login=True); break
        except Exception:
            if versuch == 39: raise
            await asyncio.sleep(0.5)
    fehlt = set()
    def abo(entity, attribut):
        v = wert(entity, attribut)
        if v is None: fehlt.add(f'{entity} {attribut or ""}')
        else: c.send_home_assistant_state(entity, attribut, v)
    c.subscribe_home_assistant_states_and_services(on_state=lambda s: None, on_service_call=lambda s: print('Aktion', s.service),
                                                   on_state_sub=abo, on_state_request=abo)
    await asyncio.sleep(5)
    _, dienste = await c.list_entities_services()
    dienste = {d.name: d for d in dienste}
    os.makedirs('/arbeit/bilder', exist_ok=True)
    for seite in sys.argv[1:] or open('/arbeit/seiten.txt').read().split():
        # "essen:fenster_tag" = Seite öffnen, dann das Fenster (Aktionen stehen in umbauen.py)
        for aktion in ['seite_' + seite.split(':')[0]] + seite.split(':')[1:]:
            r = c.execute_service(dienste[aktion], {})
            if asyncio.iscoroutine(r): await r
            await asyncio.sleep(0.8)
        seite = seite.replace(':', '-')
        subprocess.run(['import', '-display', ':9', '-window', 'root', f'/arbeit/bilder/{seite}.png'], check=True)
    print('Von HA nicht geliefert:', ', '.join(sorted(fehlt)) or 'nichts')
    await c.disconnect()
asyncio.run(main())
