"""Spielt dem simulierten Display die echten Home-Assistant-Werte vor und fotografiert Seiten.
Aufruf im Container: fotos.py [Seite ...]   (ohne Angabe: alle) -> /arbeit/bilder/<seite>.png
/arbeit/szenario.json (optional): {"sensor.x": "Wert", "sensor.y|attribut": "Wert"} überschreibt Werte zum Testen."""
import asyncio, json, os, subprocess, sys
from aioesphomeapi import APIClient

STAND = {x['entity_id']: x for x in json.load(open('/arbeit/zustaende.json'))}
# --beispiel: erfundene Termine für die Vorschaubilder im Repo · --sonderfaelle: Unwetter, Einspeisung, alles an … zum Prüfen eines Designs
DATEI = '/arbeit/szenario.json'
for wahl, datei in (('--beispiel', 'beispielwerte'), ('--sonderfaelle', 'sonderfaelle')):
    if wahl in sys.argv: sys.argv.remove(wahl); DATEI = f'/werkzeug/{datei}.json'
SZENARIO = json.load(open(DATEI)) if os.path.exists(DATEI) else {}

def wert(entity, attribut):
    k = f'{entity}|{attribut}' if attribut else entity
    if k in SZENARIO: return SZENARIO[k]
    x = STAND.get(entity)
    if not x: return None
    v = x['attributes'].get(attribut) if attribut else x['state']
    return v if v is None or isinstance(v, str) else str(v)   # Listen kommen wie bei HA als "[1, 2]"

async def finger(p):
    """Antippen (x, y) oder Ziehen (x1, y1, x2, y2, …) mit der Maus des virtuellen Bildschirms"""
    x = lambda *a: subprocess.run(['xdotool', *map(str, a)], check=True, env={**os.environ, 'DISPLAY': ':9'})
    x('mousemove', p[0], p[1]); await asyncio.sleep(0.05)
    x('mousedown', 1); await asyncio.sleep(0.12)
    punkte = list(zip(p[::2], p[1::2]))
    for (ax, ay), (bx, by) in zip(punkte, punkte[1:]):
        n = max(1, int(max(abs(bx - ax), abs(by - ay)) / 12))
        for i in range(1, n + 1):
            x('mousemove', ax + (bx - ax) * i // n, ay + (by - ay) * i // n); await asyncio.sleep(0.035)
    x('mouseup', 1)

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
    c.subscribe_home_assistant_states_and_services(on_state=lambda s: None, on_service_call=lambda s: print('Aktion', s.service, dict(s.data)),
                                                   on_state_sub=abo, on_state_request=abo)
    await asyncio.sleep(5)
    _, dienste = await c.list_entities_services()
    dienste = {d.name: d for d in dienste}
    os.makedirs('/arbeit/bilder', exist_ok=True)
    for seite in sys.argv[1:] or open('/arbeit/seiten.txt').read().split():
        # "essen:fenster_tag" = Seite öffnen, dann das Fenster (Aktionen stehen in umbauen.py)
        # "timer:tipp=500x100" = dort antippen, "zettel:zieh=100x100x300x200" = mit dem Finger ziehen (beliebig viele Punkte), "warte=3" = Sekunden
        for aktion in ['seite_' + seite.split(':')[0]] + seite.split(':')[1:]:
            if '=' in aktion:
                was, _, zahlen = aktion.partition('=')
                if was == 'warte': await asyncio.sleep(float(zahlen)); continue
                await finger([int(z) for z in zahlen.split('x')])
                await asyncio.sleep(0.8)
                continue
            r = c.execute_service(dienste[aktion], {})
            if asyncio.iscoroutine(r): await r
            await asyncio.sleep(0.8)
        seite = seite.split('=')[0].replace(':', '-') if '=' in seite else seite.replace(':', '-')
        subprocess.run(['import', '-display', ':9', '-window', 'root', f'/arbeit/bilder/{seite}.png'], check=True)
    print('Von HA nicht geliefert:', ', '.join(sorted(fehlt)) or 'nichts')
    await c.disconnect()
asyncio.run(main())
