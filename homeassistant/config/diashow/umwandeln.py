#!/usr/bin/env python3
"""Diashow fürs Wohnzimmer-Display: Fotos aus ~/fotos/Bilderrahmen (im HA-Container
/media/bilderrahmen) auf genau 800x480 umrechnen und unter /config/www/diashow ablegen.
Home Assistant liefert sie dann unter http://<server>:8123/local/diashow/<name>.jpg aus.

- Querformat füllt den Bildschirm, Hochformat bekommt links/rechts einen unscharfen,
  abgedunkelten Hintergrund aus demselben Foto (wie bei digitalen Bilderrahmen).
- Drehung aus den EXIF-Daten wird beachtet, gespeichert wird als normales (baseline) JPEG,
  weil der Decoder des Displays kein progressives JPEG kann.
- Bereits umgerechnete Fotos werden übersprungen (Name = Hash aus Pfad, Größe, Änderungszeit),
  gelöschte Fotos werden auch hier entfernt. Pro Lauf höchstens MAX_NEU neue Fotos, der Rest
  kommt beim nächsten Lauf (alle 5 Minuten).

Zusätzlich: alle Fotos aus Immich-Alben namens "Bilderrahmen" (eigene und geteilte Alben des
Benutzers, dem der Schlüssel in /config/.immich-diashow-key gehört; Rechte nur album.read,
asset.read, asset.view). Geladen wird Immichs Vorschaubild (JPEG, 1440 px) – so gehen auch
HEIC- und RAW-Fotos. Ist Immich nicht erreichbar, bleiben die schon umgerechneten Fotos stehen.

Ausgabe (für den command_line-Sensor): {"anzahl": n, "bilder": "a.jpg|b.jpg|..."}
"""
import hashlib
import io
import json
import os
import random
import sys
import urllib.request

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

QUELLE = "/media/bilderrahmen"
ZIEL = "/config/www/diashow"
B, H = 800, 480
ENDUNGEN = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff")
MAX_NEU = 15
MAX_LISTE = 300
IMMICH = "http://127.0.0.1:2283/api"
IMMICH_SCHLUESSEL = "/config/.immich-diashow-key"
IMMICH_ALBUM = "Bilderrahmen"


def immich(pfad, daten=None):
    with open(IMMICH_SCHLUESSEL) as f:
        kopf = {"x-api-key": f.read().strip(), "Accept": "application/json"}
    if daten is not None:
        kopf["Content-Type"] = "application/json"
        daten = json.dumps(daten).encode()
    with urllib.request.urlopen(urllib.request.Request(IMMICH + pfad, daten, kopf), timeout=30) as r:
        return r.read()


def immich_fotos():
    """{Dateiname: ("immich", asset_id)} für alle Fotos der Bilderrahmen-Alben.
    None, wenn Immich gerade nicht antwortet (dann nichts löschen)."""
    if not os.path.exists(IMMICH_SCHLUESSEL):
        return {}
    try:
        alben = json.loads(immich("/albums")) + json.loads(immich("/albums?shared=true"))
        ids = {a["id"] for a in alben if a["albumName"].strip().lower() == IMMICH_ALBUM.lower()}
        fotos = {}
        for album in ids:
            seite = 1
            while seite:
                r = json.loads(immich("/search/metadata", {"albumIds": [album], "type": "IMAGE",
                                                           "size": 1000, "page": seite}))["assets"]
                for a in r["items"]:
                    h = hashlib.sha1(f"immich|{a['id']}|{a.get('checksum')}".encode()).hexdigest()[:16]
                    fotos["i" + h[1:] + ".jpg"] = ("immich", a["id"])
                seite = int(r["nextPage"]) if r.get("nextPage") else 0
        return fotos
    except Exception as e:
        print(f"Immich nicht erreichbar: {e}", file=sys.stderr)
        return None


def name_fuer(pfad, st):
    h = hashlib.sha1(f"{pfad}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]
    return h + ".jpg"


def umrechnen(quelle, ziel):
    if isinstance(quelle, tuple):  # Foto aus Immich: Vorschaubild holen
        quelle = io.BytesIO(immich(f"/assets/{quelle[1]}/thumbnail?size=preview"))
    with Image.open(quelle) as bild:
        bild = ImageOps.exif_transpose(bild).convert("RGB")
        # Hintergrund: Foto füllend skaliert, stark weichgezeichnet und abgedunkelt
        hg = ImageOps.fit(bild, (B // 4, H // 4), Image.Resampling.BILINEAR)
        hg = hg.filter(ImageFilter.GaussianBlur(6)).resize((B, H), Image.Resampling.BILINEAR)
        hg = ImageEnhance.Brightness(hg).enhance(0.45)
        # Vordergrund: Querformat (auch 4:3 vom Handy) füllt den Bildschirm, oben/unten wird etwas
        # abgeschnitten; Hochformat und Panoramen werden ganz gezeigt (mit unscharfem Rand)
        seiten = bild.width / bild.height
        if abs(seiten - B / H) / (B / H) < 0.22:
            vg = ImageOps.fit(bild, (B, H), Image.Resampling.LANCZOS)
        else:
            vg = ImageOps.contain(bild, (B, H), Image.Resampling.LANCZOS)
        hg.paste(vg, ((B - vg.width) // 2, (H - vg.height) // 2))
        tmp = ziel + ".tmp"
        hg.save(tmp, "JPEG", quality=85, progressive=False, optimize=True)
        os.replace(tmp, ziel)


def main():
    os.makedirs(ZIEL, exist_ok=True)
    soll = {}
    for wurzel, _, dateien in os.walk(QUELLE):
        for d in sorted(dateien):
            if d.startswith(".") or not d.lower().endswith(ENDUNGEN):
                continue
            p = os.path.join(wurzel, d)
            try:
                soll[name_fuer(p, os.stat(p))] = p
            except OSError:
                continue
    aus_immich = immich_fotos()
    if aus_immich is None:  # Immich weg: vorhandene Immich-Bilder behalten
        aus_immich = {d: None for d in os.listdir(ZIEL) if d.startswith("i")}
    soll.update(aus_immich)
    neu = 0
    for name, p in sorted(soll.items(), key=lambda x: str(x[1])):
        if p is None:
            continue
        z = os.path.join(ZIEL, name)
        if os.path.exists(z):
            continue
        if neu >= MAX_NEU:
            break
        try:
            umrechnen(p, z)
            neu += 1
        except Exception as e:  # kaputte Datei o. ä.: überspringen, nicht alles abbrechen
            print(f"Fehler bei {p}: {e}", file=sys.stderr)
    for d in os.listdir(ZIEL):
        if d not in soll:
            try:
                os.remove(os.path.join(ZIEL, d))
            except OSError:
                pass
    fertig = sorted(n for n in soll if os.path.exists(os.path.join(ZIEL, n)))
    # Liste fürs Display klein halten: bei vielen Fotos eine zufällige Auswahl (wechselt alle 5 min)
    liste = random.sample(fertig, MAX_LISTE) if len(fertig) > MAX_LISTE else fertig
    print(json.dumps({"anzahl": len(fertig), "bilder": "|".join(liste)}))


if __name__ == "__main__":
    main()
