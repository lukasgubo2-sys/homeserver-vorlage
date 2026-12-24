#!/usr/bin/env python3
"""Display-Designs: ansehen, bauen, wechseln, neu anlegen.

  design.py liste                      alle Designs, * = läuft gerade
  design.py wechseln farbig            Design aufs Display spielen (baut vorher, falls nötig)
  design.py bauen [farbig]             Firmware bauen (ohne Angabe: alle, die nicht mehr aktuell sind)
  design.py bilder [farbig]            Vorschaubilder im Simulator machen (Beispielwerte statt echter Termine)
  design.py neu 8-name "Titel" [farbig]  neues Design als Kopie eines vorhandenen beginnen
  design.py anmelden                   Liste in Home Assistant und designs/README.md neu schreiben
  design.py auftrag                    von systemd: Auswahl aus Home Assistant ausführen

Jedes Design ist ein Ordner: generator.py (erzeugt die ESPHome-YAML), display_helpers.h, info.json, bilder/.
esphome/config/ enthält immer nur das erzeugte, laufende Design. Fertige Firmware liegt in esphome/config/.firmware/
(nicht im Repo: darin stecken der API-Schlüssel und das Passwort des Notfall-WLANs)."""
import fcntl, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request
from pathlib import Path

HIER = Path(__file__).resolve().parent
ESP, CONFIG = HIER.parent, HIER.parent / 'config'
FIRMWARE, AKTIV = CONFIG / '.firmware', CONFIG / '.design-aktiv'
HA_CONFIG = HIER.parents[1] / 'homeassistant/config'
WUNSCH, HA_YAML = HA_CONFIG / '.display-design', HA_CONFIG / 'display_design.yaml'
YAML, IP = 'wohnzimmer-display.yaml', '__DISPLAY_IP__'
sys.path.insert(0, str(HIER / 'gemeinsam'))
sys.dont_write_bytecode = True
from auswahl import einbauen
from wegdruecken import wegdruecken


class Design:
    def __init__(self, ordner):
        self.ordner, self.id = ordner, ordner.name
        self.info = json.loads((ordner / 'info.json').read_text())
        self.titel, self.bin = self.info['titel'], FIRMWARE / f'{ordner.name}.bin'

    def erzeugen(self, ziel):
        """Schreibt YAML (mit eingebauter Design-Auswahl) und Zeichenfunktionen nach ziel."""
        ziel.mkdir(parents=True, exist_ok=True)
        neu = ziel / ('.' + YAML)
        subprocess.run([sys.executable, '-B', self.ordner / 'generator.py', neu], check=True)
        (ziel / YAML).write_text(einbauen(wegdruecken(neu.read_text()), self.titel, self.info)); neu.unlink()
        shutil.copyfile(self.ordner / 'display_helpers.h', ziel / 'display_helpers.h')

    def stand(self):
        """Prüfsumme von allem, was in der Firmware steckt."""
        h = hashlib.sha256()
        for f in (self.ordner / 'generator.py', self.ordner / 'display_helpers.h', self.ordner / 'info.json',
                  *sorted((HIER / 'gemeinsam').glob('*.py')), CONFIG / 'secrets.yaml'): h.update(f.read_bytes())
        h.update(befehl('docker', 'inspect', '-f', '{{.Image}}', 'esphome').encode())
        return h.hexdigest()

    def aktuell(self):
        s = self.bin.with_suffix('.stand')
        return self.bin.exists() and s.exists() and s.read_text() == self.stand()


def befehl(*a, **k): return subprocess.run(a, check=True, capture_output=True, text=True, **k).stdout.strip()
def designs(): return [Design(p.parent) for p in sorted(HIER.glob('*/info.json'))]


def finde(name):
    for d in designs():
        if name.strip().lower() in (d.id.lower(), d.id.split('-', 1)[-1].lower(), d.titel.lower()): return d
    raise SystemExit(f'Kein Design „{name}“. Es gibt: ' + ', '.join(d.titel for d in designs()))


def ha(weg, daten=None):
    kopf = {'Authorization': 'Bearer ' + (HIER.parents[1] / 'homeassistant/.ha-token').read_text().strip(), 'Content-Type': 'application/json'}
    r = urllib.request.Request('http://127.0.0.1:8123/api/' + weg, json.dumps(daten).encode() if daten is not None else None, kopf)
    with urllib.request.urlopen(r, timeout=15) as a: return json.load(a)


def laeuft():
    """Titel des Designs, das das Display selbst meldet (None, wenn es nicht erreichbar ist)."""
    try: z = ha('states/sensor.wohnzimmer_display_design')['state']
    except Exception: return None
    return None if z in ('unknown', 'unavailable') else z


def bauen(d):
    print(f'{d.titel}: wird gebaut (1–3 min) …', flush=True)
    stand = d.stand()   # vor dem Bau: wer währenddessen etwas ändert, bekommt beim nächsten Mal einen neuen Bau
    d.erzeugen(CONFIG)
    r = subprocess.run(['docker', 'exec', 'esphome', 'esphome', 'compile', '/config/' + YAML], capture_output=True, text=True)
    if r.returncode:
        print('\n'.join((r.stdout + r.stderr).splitlines()[-25:])); return False
    FIRMWARE.mkdir(mode=0o700, exist_ok=True)
    d.bin.with_suffix('.stand').unlink(missing_ok=True)
    d.bin.unlink(missing_ok=True); d.bin.touch(mode=0o600)
    with d.bin.open('wb') as f:
        subprocess.run(['docker', 'exec', 'esphome', 'cat', '/config/.esphome/build/wohnzimmer-display/build/firmware.ota.bin'], stdout=f, check=True)
    d.bin.with_suffix('.stand').write_text(stand)
    print(f'{d.titel}: gebaut ({d.bin.stat().st_size / 1e6:.1f} MB)'); return True


def aktives_zurueck():
    """esphome/config/ zeigt immer das laufende Design (auch nach dem Bauen eines anderen)."""
    if AKTIV.exists(): finde(AKTIV.read_text()).erzeugen(CONFIG)


def wechseln(d):
    if not d.aktuell() and not bauen(d):
        if not d.bin.exists(): aktives_zurueck(); raise SystemExit(f'{d.titel} lässt sich nicht bauen, das Display bleibt unverändert.')
        print('Bau fehlgeschlagen, nehme die vorhandene ältere Firmware.')
    d.erzeugen(CONFIG)
    for versuch in (1, 2):   # in der ersten Minute nach einem Neustart nimmt das Display noch nichts an
        r = subprocess.run(['docker', 'exec', 'esphome', 'esphome', 'upload', '/config/' + YAML, '--device', IP, '--file', f'/config/.firmware/{d.bin.name}'],
                           capture_output=True, text=True)
        gut = not r.returncode and 'OTA successful' in r.stdout + r.stderr
        if gut: break
        if versuch == 1: print('Display nimmt noch nichts an, neuer Versuch in 45 s …', flush=True); time.sleep(45)
    if not gut:
        aktives_zurueck(); raise SystemExit('Aufspielen fehlgeschlagen:\n' + '\n'.join((r.stdout + r.stderr).splitlines()[-8:]))
    AKTIV.write_text(d.id)
    for _ in range(45):   # Neustart ~20 s; erst das Display selbst bestätigt den Wechsel
        time.sleep(2)
        if laeuft() == d.titel: print(f'{d.titel} läuft auf dem Display.'); return
    raise SystemExit(f'{d.titel} ist aufgespielt, das Display meldet sich aber noch nicht damit.')


def auftrag():
    """Auswahl aus Home Assistant. Scheitert sie, zeigt die Auswahl wieder das laufende Design."""
    if not WUNSCH.exists(): return
    try:
        d = finde(WUNSCH.read_text())
        if laeuft() != d.titel: wechseln(d)
    except (SystemExit, Exception) as e:
        ha('services/persistent_notification/create', {'title': 'Display-Design nicht gewechselt', 'message': str(e)[:600], 'notification_id': 'display_design'})
        if laeuft(): ha('services/input_select/select_option', {'entity_id': 'input_select.display_design', 'option': laeuft()})
        raise


def bilder(d):
    subprocess.run([ESP / 'simulator/simulator.sh', 'design', d.id], check=True)
    (d.ordner / 'bilder').mkdir(exist_ok=True)
    for b in ('home', 'energie', 'klima', 'licht', 'essen', 'einstellungen'):
        shutil.copyfile(ESP / f'simulator/arbeit/bilder/{b}.png', d.ordner / f'bilder/{b}.png')


def anmelden():
    alle = designs()
    t = HA_YAML.read_text()
    neu = re.sub(r'(?m)^    options: \[.*\].*$', '    options: ' + json.dumps([d.titel for d in alle], ensure_ascii=False) + '   # schreibt design.py anmelden', t)
    if neu != t: HA_YAML.write_text(neu); ha('services/input_select/reload', {})
    p = HIER / 'README.md'
    a, rest = p.read_text().split('<!-- LISTE -->')[0], p.read_text().split('<!-- /LISTE -->')[1]
    teil = ''.join(f'\n### {d.titel}\n\n{d.info["text"]}  \nOrdner: [{d.id}/]({d.id}/) · Stand: {d.info["stand"]}\n\n'
                   f'| Start | Energie | Klima |\n|---|---|---|\n| ' + ' | '.join(f'![{b}]({d.id}/bilder/{b}.png)' for b in ('home', 'energie', 'klima')) + ' |\n'
                   f'| ' + ' | '.join(f'![{b}]({d.id}/bilder/{b}.png)' for b in ('licht', 'essen', 'einstellungen')) + ' |\n' for d in reversed(alle))
    p.write_text(a + '<!-- LISTE -->\n' + teil + '\n<!-- /LISTE -->' + rest)
    print('Angemeldet:', ', '.join(d.titel for d in alle))


def neu(ordner, titel, von=None):
    if not re.fullmatch(r'\d+-[a-z0-9-]+', ordner): raise SystemExit('Ordnername bitte wie „8-retro“ (Nummer, Strich, Kleinbuchstaben).')
    v = finde(von) if von else designs()[-1]
    if any(d.titel.lower() == titel.lower() for d in designs()): raise SystemExit(f'„{titel}“ gibt es schon.')
    shutil.copytree(v.ordner, HIER / ordner, ignore=shutil.ignore_patterns('bilder', '__pycache__'))
    i = dict(v.info, titel=titel, stand='seit ' + time.strftime('%d.%m.%Y'), text=f'Neu, begonnen als Kopie von {v.titel}.')
    (HIER / ordner / 'info.json').write_text(json.dumps(i, ensure_ascii=False, indent=2) + '\n')
    print(f'{ordner}/ angelegt (Kopie von {v.titel}). Danach: generator.py ändern, design.py bilder {ordner}, design.py anmelden.')


def main():
    was, rest = (sys.argv[1:2] or ['hilfe'])[0], sys.argv[2:]
    if was == 'liste':
        l = laeuft()
        for d in designs(): print('*' if d.titel == l else ' ', d.id.ljust(14), d.titel.ljust(12), 'Firmware fertig' if d.aktuell() else 'wird beim Wechseln gebaut')
        return
    if was == 'yaml': finde(rest[0]).erzeugen(Path(rest[1])); return   # für den Simulator
    if was in ('neu', 'anmelden', 'bilder'):
        if was == 'bilder': [bilder(d) for d in ([finde(rest[0])] if rest else designs())]
        else: {'neu': neu, 'anmelden': anmelden}[was](*rest)
        return
    if was not in ('bauen', 'wechseln', 'auftrag') or (was == 'wechseln' and not rest): print(__doc__); return
    with (CONFIG / '.design-sperre').open('w') as s:   # nie zwei Bau- oder Aufspielvorgänge gleichzeitig
        fcntl.flock(s, fcntl.LOCK_EX)
        if was == 'auftrag': auftrag()
        elif was == 'wechseln': wechseln(finde(rest[0]))
        else:
            ok = [bauen(d) for d in ([finde(rest[0])] if rest else [d for d in designs() if not d.aktuell()])]
            aktives_zurueck(); sys.exit(not all(ok))


if __name__ == '__main__': main()
