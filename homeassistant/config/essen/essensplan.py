#!/usr/bin/env python3
"""Essensplan Mo–So (Sa Sparessen, So Sonntagsessen) + Einkaufsliste (läuft im Home-Assistant-Container, aufgerufen per shell_command
bzw. command_line-Sensor, siehe essen.yaml).

Gerichte: gerichte.yaml (im Repo). Zustand: plan.json (nicht im Repo) mit
  tage:        {"2026-01-05": {"g": "Spaghetti Bolognese", "fest": false, "bew": 1}}
  bewertungen: {"Spaghetti Bolognese": 2}      Summe aus gut (+1) / schlecht (-1)
  abgehakt:    {"2026-01-05": ["Zwiebeln"]}    auf dem Display abgehakte Posten je Woche (Montag)
  gesendet:    ["Zwiebeln", ...]               zuletzt in die HA-Einkaufsliste geschriebene Posten
  extras:      {"2026-01-05": ["Brot"]}        Standard-Einkäufe (gerichte.yaml: standard) je Woche (Montag)

Befehle (Optionen immer: --modus abwechselnd|2|3 --neu woche|zwei|nie --personen N):
  anzeige                  JSON für sensor.essensplan (plant fehlende Wochen nicht)
  planen                   diese + nächste Woche auffüllen, wo noch nichts steht
  neu <montag>             Woche neu würfeln (Vergangenheit und feste Tage bleiben)
  tauschen <datum>         anderes Gericht für einen Tag (gleicher Typ, Regeln der Woche)
  setzen <datum> <nr>      Gericht Nr. (Zählung ab 0 wie in gerichte.yaml) fest eintragen
  leeren <datum>           Tag frei lassen (z. B. auswärts essen)
  reste <datum> <weg>      Reste vom Vortag: Gerichte ab <datum> rücken einen Wochentag weiter (nur Mo–Fr),
                           das Gericht am Tag <weg> (zwischen <datum> und Freitag) fällt dafür weg
  bewerten <datum> gut|schlecht|weg
  abhaken <montag> <nr>    Posten Nr. der Liste dieser Woche ab-/wieder anhaken
  extra <montag> <nr>      Standard-Einkauf Nr. (gerichte.yaml: standard) für die Woche dazu/wieder weg
  senden <montag> [bring]  JSON {text, alt, neu} für Bring! bzw. Mitteilung + HA-Einkaufsliste
  senden_ab <datum> [bring]  wie senden, aber für 7 Tage ab <datum> (Freitag früh: Sa bis Fr)
"""
import collections
import datetime as dt
import json
import math
import os
import random
import sys

import yaml

ORDNER = os.path.dirname(os.path.abspath(__file__))
PLAN = os.path.join(ORDNER, 'plan.json')
EINHEITEN = {'g', 'ml', 'Dose', 'Glas', 'Becher', 'Pck', 'Bund', 'Topf', 'Tube', 'Stange', 'Kopf', 'Laib', 'Kiste', 'Kisten'}
TAGE = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']
FLEISCH_NAME = {'hack': 'Hack', 'rind': 'Rind', 'schwein': 'Schwein', 'haehnchen': 'Hähnchen', 'pute': 'Pute', 'fisch': 'Fisch'}


def heute():
    return dt.date.today()


def planwoche(d=None):
    """Montag der laufenden Woche (die Woche geht Mo–So)."""
    d = d or heute()
    return d - dt.timedelta(days=d.weekday())


def tage_der_woche(montag):
    return [montag + dt.timedelta(days=i) for i in range(7)]


def erlaubte_tage(x):
    """Ohne Feld 'tage' nur Mo–Fr; Samstags-/Sonntagsgerichte haben Sa bzw. So in 'tage'."""
    return x.get('tage') or TAGE[:5]


def wochenende(x):
    """Gericht nur fürs Wochenende (zählt nicht beim Fleisch-Verhältnis und beim Aufwand-Limit)."""
    return all(t in ('Sa', 'So') for t in erlaubte_tage(x))


def monate(x):
    """'9-11' / '10-3' / '3-5,9-11' / [1, 2] -> Menge der Monate."""
    if x is None:
        return set(range(1, 13))
    if isinstance(x, int):
        return {x}
    if isinstance(x, list):
        return {int(m) for m in x}
    out = set()
    for teil in str(x).split(','):
        if '-' in teil:
            a, b = (int(v) for v in teil.split('-'))
            m = a
            while True:
                out.add(m)
                if m == b:
                    break
                m = m % 12 + 1
        elif teil.strip():
            out.add(int(teil))
    return out


def zutaten_am(gericht, datum, saison):
    """Zutaten eines Gerichts für ein Datum: außerhalb der Saison durch den Ersatz getauscht.
    Rückgabe (liste, ok) – ok = False, wenn eine Saison-Zutat ohne Ersatz fehlt."""
    out, ok = [], True
    for z in gericht.get('zutaten', []):
        name = zutat_lesen(z)[2]
        sa = saison.get(name)
        if sa and datum.month not in monate(sa.get('monate')):
            if sa.get('ersatz'):
                out.append(sa['ersatz'])
                continue
            ok = False
        out.append(z)
    return out, ok


def in_saison(gericht, datum, saison):
    if gericht.get('monate') and datum.month not in monate(gericht['monate']):
        return False
    return zutaten_am(gericht, datum, saison)[1]


def laden():
    with open(os.path.join(ORDNER, 'gerichte.yaml'), encoding='utf-8') as f:
        daten = yaml.safe_load(f)
    try:
        with open(os.path.join(ORDNER, 'rezepte.yaml'), encoding='utf-8') as f:
            daten['rezepte'] = yaml.safe_load(f) or {}
    except FileNotFoundError:
        daten['rezepte'] = {}
    daten.setdefault('saison', {})
    try:
        with open(PLAN, encoding='utf-8') as f:
            plan = json.load(f)
    except FileNotFoundError:
        plan = {}
    for k, v in (('tage', {}), ('bewertungen', {}), ('abgehakt', {}), ('gesendet', []), ('extras', {})):
        plan.setdefault(k, v)
    return daten, plan


def speichern(plan):
    # alte Abhak-Listen aufräumen
    grenze = (planwoche() - dt.timedelta(days=14)).isoformat()
    plan['abgehakt'] = {k: v for k, v in plan['abgehakt'].items() if k >= grenze and v}
    plan['extras'] = {k: v for k, v in plan['extras'].items() if k >= grenze and v}
    tmp = PLAN + '.neu'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(plan, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, PLAN)


# ---------------------------------------------------------------- Planen

class Planer:
    def __init__(self, daten, plan, opt):
        self.g = {x['name']: x for x in daten['gerichte']}
        self.liste = daten['gerichte']
        self.abstand = daten.get('einstellungen', {}).get('abstand', 3)
        self.plan = plan
        self.opt = opt
        self.saison = daten.get('saison') or {}

    def score(self, name):
        return self.plan['bewertungen'].get(name, 0)

    def schon_gekocht(self, name):
        h = heute().isoformat()
        return any(v.get('g') == name and k < h for k, v in self.plan['tage'].items())

    def anzahl_fleisch(self, montag):
        m = self.opt['modus']
        if m in ('2', '3'):
            return int(m)
        return 2 if montag.isocalendar()[1] % 2 == 0 else 3   # abwechselnd: gerade KW 2×, ungerade 3× Fleisch

    def neu_erlaubt(self, montag):
        n = self.opt['neu']
        return n == 'woche' or (n == 'zwei' and montag.isocalendar()[1] % 2 == 1)

    def gesperrt(self, name, montag, max_ab=99):
        """Gericht ist in einer anderen Woche näher als sein Abstand (in Wochen) geplant/gekocht."""
        ab = min(self.g[name].get('abstand', self.abstand), max_ab)
        for k, v in self.plan['tage'].items():
            if v.get('g') == name:
                d = dt.date.fromisoformat(k)
                diff = abs(((d - dt.timedelta(days=d.weekday())) - montag).days) // 7
                if 0 < diff < ab:
                    return True
        return False

    def gewicht(self, name, montag):
        s = self.score(name)
        w = 1.6 ** max(-1, min(3, s))
        # lange nicht gekocht -> etwas wahrscheinlicher
        alt = [k for k, v in self.plan['tage'].items() if v.get('g') == name and k < montag.isoformat()]
        wochen = (montag - dt.date.fromisoformat(max(alt))).days / 7 if alt else 8
        return w * (0.5 + min(wochen, 10) / 8)

    # Regeln, die bei Bedarf Stufe für Stufe gelockert werden (Abstand in Wochen; F = Fleischsorte, B = Beilage)
    STUFEN = [dict(ab=99, F=1, B=1, S=1), dict(ab=2, F=1, B=1, S=1), dict(ab=2, F=0, B=1, S=1),
              dict(ab=1, F=0, B=1, S=1), dict(ab=1, F=0, B=0, S=1), dict(ab=0, F=0, B=0, S=1),
              dict(ab=0, F=0, B=0, S=0)]

    def nachbarn(self, belegt, montag, tag_idx):
        """Gerichte am Vortag und am Folgetag (auch über die Wochengrenze, dann aus dem Plan)."""
        out = [x for i, x in belegt if abs(i - tag_idx) == 1]
        for i in (tag_idx - 1, tag_idx + 1):
            if not 0 <= i <= 6:
                e = self.plan['tage'].get((montag + dt.timedelta(days=i)).isoformat(), {})
                if e.get('g') in self.g:
                    out.append(self.g[e['g']])
        return out

    def kandidaten(self, typ, belegt, montag, tag_idx, stufe=0):
        """Erlaubte Gerichte für einen freien Tag (stufe = Index in STUFEN).
        belegt = [(Tag-Index 0–6, Gericht), …] der schon belegten Tage dieser Woche."""
        r = self.STUFEN[stufe]
        namen = {x['name'] for _, x in belegt}
        # Fleischsorte und Beilage: höchstens 2× pro Woche und nicht an zwei Tagen hintereinander
        beil = collections.Counter(x.get('beilage') for _, x in belegt)
        fl = collections.Counter(x.get('fleisch') for _, x in belegt if x['typ'] != 'veggie')
        nb = self.nachbarn(belegt, montag, tag_idx)
        nb_beil = {x.get('beilage') for x in nb}
        nb_fl = {x.get('fleisch') for x in nb if x['typ'] != 'veggie'}
        aufw = sum(x.get('aufwand') == 'aufwendig' and not wochenende(x) for _, x in belegt)
        neu = sum(self.ist_neu(x['name']) for _, x in belegt)
        out = []
        for x in self.liste:
            n = x['name']
            if n in namen or (typ and self.art(x) != typ) or self.score(n) <= -2:
                continue
            if TAGE[tag_idx] not in erlaubte_tage(x):
                continue      # z. B. Currywurst und Fisch nur freitags, Braten nur sonntags
            if r['S'] and not in_saison(x, montag + dt.timedelta(days=tag_idx), self.saison):
                continue      # Saisongericht / Zutat gibt es gerade nicht
            if self.ist_neu(n) and (neu or not self.neu_erlaubt(montag)):
                continue
            if x.get('aufwand') == 'aufwendig' and aufw and r['ab'] and tag_idx < 5:
                continue
            if r['F'] and x['typ'] != 'veggie' and (fl[x.get('fleisch')] >= 2 or x.get('fleisch') in nb_fl):
                continue
            if r['B'] and (beil[x.get('beilage')] >= 2 or x.get('beilage') in nb_beil):
                continue
            if r['ab'] and self.gesperrt(n, montag, r['ab']):
                continue
            w = self.gewicht(n, montag)
            if x.get('aufwand') == 'aufwendig' and tag_idx < 4:
                w *= 0.4            # Mo–Do ist weniger Zeit: Aufwendiges lieber freitags
            out.append((x, w))
        return out

    @staticmethod
    def art(x):
        """'fleisch' (Fleisch oder Fisch) oder 'veggie' – das zählt fürs Verhältnis."""
        return 'veggie' if x['typ'] == 'veggie' else 'fleisch'

    def ist_neu(self, name):
        return bool(self.g[name].get('neu')) and not self.schon_gekocht(name)

    @staticmethod
    def ziehen(kand, rnd):
        summe = sum(w for _, w in kand)
        r = rnd.uniform(0, summe)
        for x, w in kand:
            r -= w
            if r <= 0:
                return x
        return kand[-1][0]

    def woche_fuellen(self, montag, neu_wuerfeln=False):
        """Freie (bzw. bei neu_wuerfeln: nicht feste, nicht vergangene) Tage einer Woche belegen."""
        rnd = random.Random()
        tage = tage_der_woche(montag)
        h = heute().isoformat()
        fix, frei = {}, []
        for i, d in enumerate(tage):
            e = self.plan['tage'].get(d.isoformat())
            bleibt = e and (e.get('fest') or d.isoformat() < h or not neu_wuerfeln) and (e.get('g') in self.g or e.get('leer'))
            if bleibt:
                fix[i] = e
            elif d.isoformat() >= h:      # vergangene Tage nicht nachträglich belegen
                frei.append(i)
        if not frei:
            return False
        belegt0 = [(i, self.g[e['g']]) for i, e in fix.items() if e.get('g') in self.g]
        # Wochenende zuerst (eigene Gerichte: Sa Sparessen, So Braten); findet sich nichts, bleibt der Tag leer
        geaendert = False
        for i in sorted((i for i in frei if i >= 5), reverse=True):
            for stufe in range(len(self.STUFEN)):
                kand = self.kandidaten(None, belegt0, montag, i, stufe)
                if kand:
                    x = self.ziehen(kand, rnd)
                    self.plan['tage'][tage[i].isoformat()] = {'g': x['name'], 'fest': False}
                    belegt0.append((i, x))
                    geaendert = True
                    break
        frei = [i for i in frei if i < 5]
        fix = {i: e for i, e in fix.items() if i < 5}
        tage = tage[:5]
        if not frei:
            return geaendert
        n_fl = max(0, self.anzahl_fleisch(montag) - sum(self.art(self.g[e['g']]) == 'fleisch'
                                                          for e in fix.values() if e.get('g') in self.g))
        n_fl = min(n_fl, len(frei))
        will_neu = self.neu_erlaubt(montag) and not any(self.ist_neu(x['name']) for _, x in belegt0)
        bestes = None
        for stufe in range(len(self.STUFEN)):
            for versuch in range(60):
                typen = self.typ_folge(tage, fix, frei, n_fl, rnd)
                belegt, wahl, ok = list(belegt0), {}, True
                for i, typ in zip(frei, typen):
                    kand = self.kandidaten(typ, belegt, montag, i, stufe)
                    if will_neu and not any(self.ist_neu(x['name']) for _, x in belegt):
                        # ein "Neues" pro Woche einplanen, wenn es eins mit passendem Typ gibt
                        nk = [(x, w) for x, w in kand if self.ist_neu(x['name'])]
                        if nk and rnd.random() < 1 / max(1, len([j for j in frei if j not in wahl])):
                            kand = nk
                    if not kand:
                        ok = False
                        break
                    x = self.ziehen(kand, rnd)
                    wahl[i] = x
                    belegt.append((i, x))
                if not ok:
                    continue
                if will_neu and versuch < 40 and not any(self.ist_neu(x['name']) for _, x in belegt):
                    bestes = bestes or wahl
                    continue
                bestes = wahl
                break
            if bestes:
                break
        if not bestes:
            return geaendert
        for i, x in bestes.items():
            self.plan['tage'][tage[i].isoformat()] = {'g': x['name'], 'fest': False}
        return True

    def typ_folge(self, tage, fix, frei, n_fl, rnd):
        """Fleisch/Veggie für die freien Tage gut durchmischt: möglichst kein Fleisch an zwei Tagen
        hintereinander und nie drei vegetarische Tage am Stück (feste Tage zählen mit)."""
        fest = {}
        for i, e in fix.items():
            x = self.g.get(e.get('g'))
            fest[i] = self.art(x)[0] if x else None   # 'f' / 'v' / None (frei)
        muster = []
        for bits in range(1 << len(frei)):
            if bin(bits).count('1') != n_fl:
                continue
            folge = dict(fest)
            for k, i in enumerate(frei):
                folge[i] = 'f' if bits >> k & 1 else 'v'
            reihe = ''.join(folge.get(i) or '-' for i in range(len(tage)))
            strafe = reihe.count('ff') * 2 + reihe.count('vvv') * 2 + reihe.count('fff') * 4
            muster.append((strafe, [folge[i] for i in frei]))
        beste = min(m[0] for m in muster)
        wahl = rnd.choice([m[1] for m in muster if m[0] == beste])
        return ['fleisch' if t == 'f' else 'veggie' for t in wahl]

    def reste(self, datum, weg):
        """An <datum> gibt es Reste vom Vortag. Die Gerichte von <datum> bis zum Tag vor <weg> rücken je einen Tag
        weiter, das Gericht an <weg> fällt weg. Sa/So rücken nie (Sa/So angetippt: nur dieser Tag wird zu Resten)."""
        if datum.weekday() >= 5:
            weg = datum
        if not (datum <= weg and weg.weekday() <= max(4, datum.weekday())
                and weg - datum < dt.timedelta(days=5)):
            raise ValueError(f'{weg} liegt nicht zwischen {datum} und Freitag')
        vortag = self.plan['tage'].get((datum - dt.timedelta(days=1)).isoformat(), {})
        rest = vortag.get('g') or vortag.get('rest') or ''
        d = weg
        while d > datum:
            vor = self.plan['tage'].get((d - dt.timedelta(days=1)).isoformat())
            if vor:
                self.plan['tage'][d.isoformat()] = dict(vor)
            else:
                self.plan['tage'].pop(d.isoformat(), None)
            d -= dt.timedelta(days=1)
        self.plan['tage'][datum.isoformat()] = {'leer': True, 'fest': True, 'rest': rest}

    def tauschen(self, datum):
        montag = datum - dt.timedelta(days=datum.weekday())
        k = datum.isoformat()
        alt = self.plan['tage'].get(k, {}).get('g')
        andere = [(d.weekday(), self.g[self.plan['tage'][d.isoformat()]['g']]) for d in tage_der_woche(montag)
                  if d != datum and self.plan['tage'].get(d.isoformat(), {}).get('g') in self.g]
        typ = self.art(self.g[alt]) if alt in self.g else None
        rnd = random.Random()
        for stufe, t in [(st, typ) for st in range(4)] + [(st, None) for st in range(len(self.STUFEN))]:
            kand = [(x, w) for x, w in self.kandidaten(t, andere, montag, datum.weekday(), stufe) if x['name'] != alt]
            if kand:
                self.plan['tage'][k] = {'g': self.ziehen(kand, rnd)['name'], 'fest': False}
                return True
        return False


# ---------------------------------------------------------------- Einkaufsliste

def zutat_lesen(text):
    t = str(text).split()
    try:
        menge = float(t[0].replace(',', '.'))
    except ValueError:
        return None, '', ' '.join(t)
    if len(t) > 2 and t[1] in EINHEITEN:
        return menge, t[1], ' '.join(t[2:])
    return menge, '', ' '.join(t[1:])


def zahl(x):
    s = f'{x:.1f}'.rstrip('0').rstrip('.')
    return s.replace('.', ',')


def menge_text(menge, einheit):
    if menge is None:
        return ''
    if einheit in ('g', 'ml'):
        menge = math.ceil(menge / (10 if menge < 100 else 50)) * (10 if menge < 100 else 50)
        if menge >= 1000:
            return f"{zahl(menge / 1000)} {'kg' if einheit == 'g' else 'l'}"
        return f'{int(menge)} {einheit}'
    menge = math.ceil(menge - 1e-9)
    return f'{menge} {einheit}'.strip()


def einkaufsliste(daten, plan, montag, personen, tage=None):
    """Liste für die Woche ab montag (bzw. für die Tage in tage). Standard-Einkäufe: die der Woche montag,
    bei tage die aller Wochen, die der Zeitraum berührt (jeder Standard-Einkauf nur einmal)."""
    basis = daten.get('einstellungen', {}).get('personen_basis', 4)
    faktor = personen / basis
    g = {x['name']: x for x in daten['gerichte']}
    reihenfolge, kat_von = list(daten.get('kategorien', {})), {}
    for k, namen in daten.get('kategorien', {}).items():
        for n in namen:
            kat_von[n] = k
    summe, ordnung = {}, []
    for d in tage or tage_der_woche(montag):
        e = plan['tage'].get(d.isoformat(), {})
        if e.get('g') not in g or d < heute():   # laufende Woche: nur was noch gekocht wird
            continue
        for z in zutaten_am(g[e['g']], d, daten.get('saison') or {})[0]:
            menge, einheit, name = zutat_lesen(z)
            key = (name, einheit)
            if key not in summe:
                summe[key] = None
                ordnung.append(key)
            if menge is not None:
                summe[key] = (summe[key] or 0) + menge * faktor
    wochen = {(d - dt.timedelta(days=d.weekday())).isoformat() for d in tage} if tage else {montag.isoformat()}
    gewaehlt = {n for w in wochen for n in plan['extras'].get(w, [])}
    for s in daten.get('standard') or []:
        if s['name'] not in gewaehlt:
            continue
        for z in s.get('zutaten', []):
            menge, einheit, name = zutat_lesen(z)
            key = (name, einheit)
            if key not in summe:
                summe[key] = None
                ordnung.append(key)
            if menge is not None:
                summe[key] = (summe[key] or 0) + menge
    posten = []
    for name, einheit in ordnung:
        kat = kat_von.get(name, 'Sonstiges')
        posten.append({'name': name, 'menge': menge_text(summe[(name, einheit)], einheit), 'kat': kat})
    rang = {k: i for i, k in enumerate(reihenfolge + ['Sonstiges'])}
    posten.sort(key=lambda p: (rang.get(p['kat'], 99), p['name'].lower()))
    # gleiche Zutat mit verschiedenen Einheiten -> eine Zeile ("1 kg + 2 Pck")
    zusammen = []
    for p in posten:
        if zusammen and zusammen[-1]['name'] == p['name']:
            zusammen[-1]['menge'] = ' + '.join(m for m in (zusammen[-1]['menge'], p['menge']) if m)
        else:
            zusammen.append(p)
    ab = set(plan['abgehakt'].get(montag.isoformat(), []))
    for p in zusammen:
        p['ab'] = p['name'] in ab
    return zusammen


# ---------------------------------------------------------------- Anzeige

def text_sauber(t):
    return str(t).replace('|', '/').replace('^', ' ').replace('~', '-').replace(';', ',').replace('\n', ' ').strip()


def rezept_text(daten, gericht, datum, personen):
    """'Zeit^Zutat~Zutat^Schritt~Schritt' für das Display (Mengen für die Personenzahl)."""
    faktor = personen / daten.get('einstellungen', {}).get('personen_basis', 4)
    zut = []
    for z in zutaten_am(gericht, datum, daten.get('saison') or {})[0]:
        menge, einheit, name = zutat_lesen(z)
        m = menge_text(menge * faktor, einheit) if menge is not None else ''
        zut.append(text_sauber(f'{m} {name}'.strip()))
    r = daten.get('rezepte', {}).get(gericht['name']) or {}
    schritte = [text_sauber(x) for x in r.get('schritte', [])] or ['Noch kein Rezept hinterlegt (essen/rezepte.yaml).']
    info = f'für {personen} Personen' + (f" · ca. {r['zeit']}" if r.get('zeit') else '')
    return '^'.join([text_sauber(info), '~'.join(zut), '~'.join(schritte)])


def kw(montag):
    return montag.isocalendar()[1]


def anzeige(daten, plan, opt):
    g = {x['name']: x for x in daten['gerichte']}
    pl = Planer(daten, plan, opt)
    h = heute()
    out = {}
    m0 = planwoche()
    for wi, montag in enumerate((m0, m0 + dt.timedelta(days=7))):
        zeilen, voll, rezepte = [], 0, []
        for d in tage_der_woche(montag):
            e = plan['tage'].get(d.isoformat(), {})
            x = g.get(e.get('g'))
            rezepte.append(rezept_text(daten, x, d, opt['personen']) if x else '')
            if x:
                voll += 1
                typ = 'n' if pl.ist_neu(x['name']) else {'fleisch': 'f', 'fisch': 'i'}.get(x['typ'], 'v')
                teile = [FLEISCH_NAME.get(x.get('fleisch'), 'Vegetarisch')]
                if pl.ist_neu(x['name']):
                    teile.append('Neu')
                if x.get('hinweis'):
                    teile.append(x['hinweis'])
                if x.get('monate'):
                    teile.append('Saison')
                if x.get('aufwand') == 'aufwendig':
                    teile.append('aufwendig')
                name = x['name']
            else:
                typ, teile = '-', []
                name = ('Reste' + (f": {e['rest']}" if e.get('rest') else '')) if 'rest' in e else 'frei' if e.get('leer') else '–'
            bew = {1: '+', -1: '-'}.get(e.get('bew'), '')
            rel = 'heute' if d == h else 'morgen' if d == h + dt.timedelta(days=1) else ''
            zeilen.append(';'.join([f'{TAGE[d.weekday()]} {d.day}.{d.month}.', name.replace(';', ',').replace('|', '/'),
                                    typ, ' · '.join(teile), rel, bew, d.isoformat()]))
        liste = einkaufsliste(daten, plan, montag, opt['personen'])
        out[f'w{wi}'] = '|'.join(zeilen)
        out[f'w{wi}_titel'] = f"{'Diese' if wi == 0 else 'Nächste'} Woche · KW {kw(montag)}"
        out[f'w{wi}_montag'] = montag.isoformat()
        out[f'w{wi}_geplant'] = voll
        out[f'w{wi}_liste'] = '|'.join(';'.join([p['name'], p['menge'], p['kat'], '1' if p['ab'] else '0'])
                                       for p in liste)
        out[f'w{wi}_offen'] = sum(not p['ab'] for p in liste)
        out[f'w{wi}_rezepte'] = '|'.join(rezepte)
        gewaehlt = plan['extras'].get(montag.isoformat(), [])
        out[f'w{wi}_standard'] = '|'.join(f"{text_sauber(s['name'])};{'1' if s['name'] in gewaehlt else '0'}"
                                          for s in daten.get('standard') or [])
    e = plan['tage'].get(h.isoformat(), {})
    out['heute'] = e.get('g', '')
    m = plan['tage'].get((h + dt.timedelta(days=1)).isoformat(), {})
    out['morgen'] = m.get('g', '')
    out['gerichte'] = [x['name'] for x in daten['gerichte']]
    out['bewertungen'] = {k: v for k, v in sorted(plan['bewertungen'].items()) if v}
    out['standard'] = [{'name': x['name'], 'inhalt': ', '.join(x.get('zutaten', []))} for x in daten.get('standard') or []]
    out['ohne_rezept'] = [x['name'] for x in daten['gerichte'] if x['name'] not in daten.get('rezepte', {})]
    return out


def senden_text(daten, plan, montag, opt, ziel='ha', tage=None):
    liste = einkaufsliste(daten, plan, montag, opt['personen'], tage)
    g = {x['name']: x for x in daten['gerichte']}
    if tage:
        a, b = tage[0], tage[-1]
        zeitraum = f'{TAGE[a.weekday()]} {a.day}.{a.month}. bis {TAGE[b.weekday()]} {b.day}.{b.month}.'
    else:
        zeitraum = f'KW {kw(montag)}'
    zeilen = [f'Einkaufsliste {zeitraum} ({opt["personen"]} Personen)']
    for d in tage or tage_der_woche(montag):
        e = plan['tage'].get(d.isoformat(), {})
        if e.get('g') in g and d >= heute():
            zeilen.append(f"{TAGE[d.weekday()]}: {e['g']}")
    kat = None
    offen = [p for p in liste if not p['ab']]
    for p in offen:
        if p['kat'] != kat:
            kat = p['kat']
            zeilen.append(f'\n{kat}:')
        zeilen.append(f"• {p['name']}" + (f" – {p['menge']}" if p['menge'] else ''))
    if ziel == 'bring':
        # Bring!: Artikelname + Menge als Beschreibung ("Spezifikation" in der App)
        neu = [{'item': p['name'], 'description': p['menge']} for p in offen]
    else:
        neu = [{'item': p['name'] + (f" ({p['menge']})" if p['menge'] else ''), 'description': ''} for p in offen]
    return {'text': '\n'.join(zeilen), 'alt': plan.get('gesendet', []), 'neu': neu, 'kw': kw(montag),
            'gleiche_woche': plan.get('gesendet_montag') == montag.isoformat()}


# ---------------------------------------------------------------- Aufruf

def main(argv):
    opt = {'modus': 'abwechselnd', 'neu': 'zwei', 'personen': 4}
    args = []
    i = 0
    while i < len(argv):
        if argv[i].startswith('--') and i + 1 < len(argv):
            opt[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            args.append(argv[i])
            i += 1
    try:
        opt['personen'] = max(1, min(12, int(float(opt['personen']))))
    except ValueError:
        opt['personen'] = 4
    if not args:
        print(__doc__)
        return 1
    befehl = args[0]
    daten, plan = laden()
    pl = Planer(daten, plan, opt)

    def datum(n):
        return dt.date.fromisoformat(args[n])

    if befehl == 'anzeige':
        out = anzeige(daten, plan, opt)
        print(json.dumps(out, ensure_ascii=False))
        return 0
    if befehl == 'planen':
        m0 = planwoche()
        for m in (m0, m0 + dt.timedelta(days=7)):
            pl.woche_fuellen(m)
    elif befehl == 'neu':
        m = datum(1)
        pl.woche_fuellen(m - dt.timedelta(days=m.weekday()), neu_wuerfeln=True)
    elif befehl == 'tauschen':
        pl.tauschen(datum(1))
    elif befehl == 'setzen':
        nr = int(args[2])
        plan['tage'][args[1]] = {'g': daten['gerichte'][nr]['name'], 'fest': True}
        datum(1)
    elif befehl == 'reste':
        pl.reste(datum(1), datum(2))
    elif befehl == 'leeren':
        datum(1)
        plan['tage'][args[1]] = {'leer': True, 'fest': True}
    elif befehl == 'bewerten':
        d = datum(1).isoformat()
        e = plan['tage'].get(d, {})
        if e.get('g'):
            neu = {'gut': 1, 'schlecht': -1}.get(args[2], 0)
            alt = e.get('bew', 0)
            plan['bewertungen'][e['g']] = plan['bewertungen'].get(e['g'], 0) - alt + neu
            e['bew'] = neu
    elif befehl == 'abhaken':
        m = datum(1)
        liste = einkaufsliste(daten, plan, m, opt['personen'])
        nr = int(args[2])
        if 0 <= nr < len(liste):
            ab = plan['abgehakt'].setdefault(m.isoformat(), [])
            n = liste[nr]['name']
            ab.remove(n) if n in ab else ab.append(n)
    elif befehl == 'extra':
        m = datum(1)
        std = daten.get('standard') or []
        nr = int(args[2])
        if 0 <= nr < len(std):
            ex = plan['extras'].setdefault(m.isoformat(), [])
            n = std[nr]['name']
            ex.remove(n) if n in ex else ex.append(n)
    elif befehl in ('senden', 'senden_ab'):
        if befehl == 'senden_ab':
            # 7 Tage ab datum (Freitag früh: morgen Sa bis nächsten Fr); Standard-Einkäufe aus beiden Wochen
            tage = [datum(1) + dt.timedelta(days=i) for i in range(7)]
            m = tage[-1] - dt.timedelta(days=tage[-1].weekday())
        else:
            tage, m = None, datum(1)
        out = senden_text(daten, plan, m, opt, args[2] if len(args) > 2 else 'ha', tage)
        plan['gesendet'] = [x['item'] for x in out['neu']]
        plan['gesendet_montag'] = m.isoformat()
        speichern(plan)
        print(json.dumps(out, ensure_ascii=False))
        return 0
    else:
        print(f'Unbekannter Befehl: {befehl}', file=sys.stderr)
        return 1
    speichern(plan)
    print(json.dumps({'ok': True}))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
