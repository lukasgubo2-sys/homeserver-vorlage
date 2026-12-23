"""Musik-Cover fürs Wohnzimmer-Display: lädt ein Bild aus dem Internet, rechnet es auf 240x240 JPEG
um und legt es unter /config/www/display/ ab (im Display: http://__SERVER_IP__:8123/local/display/...).
So braucht das Display selbst keinen Internetzugang.

Aufruf (shell_command.display_cover_laden): python3 cover_laden.py <url>
Ausgabe: Dateiname (cover_<hash>.jpg) oder nichts bei Fehler (Rückgabewert 1).
"""
import hashlib
import io
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

ZIEL = Path("/config/www/display")
GROESSE = 240          # das Display zeigt 240x240
AUFHEBEN_S = 600       # ältere Cover löschen (das aktuelle bleibt, weil es gerade neu geschrieben wird)


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else ""
    if not url.startswith(("http://", "https://")):
        return 1
    name = "cover_" + hashlib.sha1(url.encode()).hexdigest()[:12] + ".jpg"
    ZIEL.mkdir(parents=True, exist_ok=True)
    datei = ZIEL / name
    if not datei.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "HomeAssistant-Display"})
        with urllib.request.urlopen(req, timeout=8) as r:
            daten = r.read(5_000_000)
        bild = Image.open(io.BytesIO(daten)).convert("RGB")
        bild.thumbnail((GROESSE, GROESSE), Image.LANCZOS)
        if bild.size != (GROESSE, GROESSE):   # nicht quadratisch -> mittig auf Schwarz
            leer = Image.new("RGB", (GROESSE, GROESSE))
            leer.paste(bild, ((GROESSE - bild.width) // 2, (GROESSE - bild.height) // 2))
            bild = leer
        tmp = datei.with_suffix(".tmp")
        bild.save(tmp, "JPEG", quality=88)
        tmp.replace(datei)                     # erst fertig, dann sichtbar
    else:
        datei.touch()
    jetzt = time.time()
    for alt in ZIEL.glob("cover_*.jpg"):
        if alt != datei and jetzt - alt.stat().st_mtime > AUFHEBEN_S:
            alt.unlink(missing_ok=True)
    print(name)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001 – Fehler nur melden, Display zeigt dann den Platzhalter
        print(f"Fehler: {e}", file=sys.stderr)
        sys.exit(1)
