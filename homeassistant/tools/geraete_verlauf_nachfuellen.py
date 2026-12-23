# Fuellt sensor.display_verlauf_geraete (24 h) und sensor.display_woche_geraete (7 Tage) aus der HA-Datenbank,
# danach rechnet HA sensor.display_phasen_verlauf neu (Ereignis display_phasen_neu).
# Aufruf: T=$(cat ~/homeassistant/.ha-token) python3 homeassistant/tools/geraete_verlauf_nachfuellen.py
import json, math, os, sqlite3, time, urllib.request
T = os.environ['T']; API = 'http://127.0.0.1:8123/api/'
# Attribut: (Leistung, Zaehler[, Ersatz-Leistung fuer die Zeit vor der Messzange])
GERAETE = {
    'schreibtisch': ('sensor.steckdose_schreibtisch_leistung', 'sensor.steckdose_schreibtisch_energie'),
    'waschmaschine': ('sensor.waschmaschine_leistung', 'sensor.waschmaschine_energie'),
    'weihnachtsstern': ('sensor.steckdose_weihnachtsstern_leistung', 'sensor.steckdose_weihnachtsstern_energie'),
    'waermepumpe': ('sensor.waermepumpe_messzange_leistung', 'sensor.waermepumpe_messzange_energie', 'sensor.waermepumpe_wechselrichter_leistung'),
    'klimaanlage': ('sensor.klimaanlage_person1_leistung', 'sensor.klimaanlage_person1_energie'),
    'solar': ('sensor.balkonkraftwerk_messzange_leistung', 'sensor.balkonkraftwerk_messzange_energieeinspeisung', 'sensor.balkonkraftwerk_steckdose_leistung')}
c = sqlite3.connect('file:' + os.path.expanduser('~/homeassistant/') + 'config/home-assistant_v2.db?mode=ro', uri=True)

def rest(pfad, daten=None):
    r = urllib.request.Request(API + pfad, data=None if daten is None else json.dumps(daten).encode(),
                               headers={'Authorization': 'Bearer ' + T, 'Content-Type': 'application/json'})
    return json.load(urllib.request.urlopen(r))

def mittel(ent, step, n):
    """Zeitgewichtetes Mittel je Abschnitt (Wert gilt bis zur naechsten Aenderung)."""
    end = math.floor(time.time() / step) * step; start = end - n * step
    r = []
    for ts, v in c.execute('''select s.last_updated_ts, s.state from states s join states_meta m on s.metadata_id=m.metadata_id
                              where m.entity_id=? and s.last_updated_ts>=? order by 1''', (ent, start - 86400)):
        try: r.append((ts, float(v)))
        except ValueError: r.append((ts, None))
    summe, dauer = [0.0] * n, [0.0] * n
    for k, (ts, v) in enumerate(r):
        if v is None: continue
        a, b = max(ts, start), min(r[k + 1][0] if k + 1 < len(r) else end, end)
        while a < b:
            i = int((a - start) // step); e = min(b, start + (i + 1) * step)
            summe[i] += v * (e - a); dauer[i] += e - a; a = e
    return [summe[i] / dauer[i] if dauer[i] > step / 4 else None for i in range(n)]

for sensor, step, n in (('sensor.display_verlauf_geraete', 600, 144), ('sensor.display_woche_geraete', 3600, 168)):
    attrs = dict(rest('states/' + sensor)['attributes'])
    for g, (leistung, zaehler, *ersatz) in GERAETE.items():
        v = mittel(leistung, step, n)
        if g == 'solar': v = [None if x is None else max(-x, 0) for x in v]   # Einspeisung ist negativ
        if ersatz: v = [a if a is not None else b for a, b in zip(v, mittel(ersatz[0], step, n))]
        attrs[g] = ','.join('' if x is None else str(round(x)) for x in v)
        attrs.setdefault('z_' + g, rest('states/' + zaehler)['state'])
        print(sensor, g, sum(x is not None for x in v), '/', n)
    rest('states/' + sensor, {'state': time.strftime('%H:%M'), 'attributes': attrs})
rest('events/display_phasen_neu', {})
