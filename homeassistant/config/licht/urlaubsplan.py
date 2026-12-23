"""Tagesplan für den Urlaubsmodus (Anwesenheit vortäuschen).

Aufruf: python3 urlaubsplan.py <Sonnenaufgang HH:MM> <Sonnenuntergang HH:MM> [JJJJ-MM-TT]
Ausgabe (JSON) für sensor.urlaubsplan: Blöcke "von/bis/was" je Raum für den ganzen Tag.

Alle Uhrzeiten hier sind Beispiele: an den eigenen Tagesablauf anpassen und NICHT veröffentlichen.

Der Zufall hängt nur am Datum: jeder Tag sieht anders aus, aber innerhalb eines Tages kommt bei jedem
Aufruf derselbe Plan heraus (auch nach einem Neustart von Home Assistant).
"""
import datetime as dt
import json
import random
import sys


def minuten(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def uhr(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def plan(auf, unter, tag):
    z = random.Random(tag.isoformat())
    wohnzimmer, person1 = [], []

    # morgens, solange es noch dunkel ist (nicht jeden Tag)
    start, dauer, morgens = z.randint(6 * 60 + 30, 7 * 60 + 30), z.randint(20, 45), z.random() < 0.8
    ende = min(start + dauer, auf + 10)
    if morgens and ende - start >= 10:
        wohnzimmer.append((start, ende, "Standard"))

    # abends: ab der Dämmerung bis zur Schlafenszeit, Szene wechselt, dazwischen mal kurz aus
    t = unter + z.randint(-10, 25)
    schluss = max(z.randint(21 * 60 + 45, 23 * 60), min(t + 45, 23 * 60 + 10))
    abend = t
    while t < schluss:
        szene = z.choices(["Standard", "Fernsehen", "Stimmung"], [2, 6, 2] if t >= 20 * 60 else [6, 2, 2])[0]
        ende = t + z.randint(35, 110)
        if schluss - ende < 20:
            ende = schluss
        wohnzimmer.append((t, ende, szene))
        t = ende + (z.randint(5, 25) if z.random() < 0.4 else 0)

    # Person1s Zimmer: ein paar kürzere Zeiten, zuletzt kurz nach dem Wohnzimmer ("geht ins Bett")
    if z.random() < 0.7:
        s = max(abend, 17 * 60) + z.randint(10, 90)
        person1.append((s, s + z.randint(20, 60), "an"))
    if z.random() < 0.6:
        s = max(abend, 20 * 60) + z.randint(20, 80)
        person1.append((s, s + z.randint(15, 45), "an"))
    # die Zeiten zwischendurch enden vor der Schlafenszeit und überschneiden sich nicht (im Sommer fallen sie oft weg)
    frei, bisher = 0, []
    for a, b, w in sorted(person1):
        a, b = max(a, frei), min(b, schluss - 15)
        if b - a >= 10:
            bisher.append((a, b, w))
            frei = b + 10
    s = schluss + z.randint(-5, 3)
    bisher.append((s, min(s + z.randint(12, 40), 23 * 60 + 58), "an"))
    return {"wohnzimmer": wohnzimmer, "person1": bisher}


if __name__ == "__main__":
    tag = dt.date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else dt.date.today()
    p = plan(minuten(sys.argv[1]), minuten(sys.argv[2]), tag)
    print(json.dumps({"datum": tag.isoformat()} | {
        raum: [{"von": uhr(a), "bis": uhr(b), "was": w} for a, b, w in bloecke] for raum, bloecke in p.items()
    }, ensure_ascii=False))
