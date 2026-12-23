#!/usr/bin/env python3
"""Setzt die eigenen Werte für die Platzhalter (__SERVER_IP__ usw.) in alle Dateien ein.

  cp platzhalter.beispiel.txt platzhalter-werte.txt     # Werte eintragen (die Datei bleibt lokal, .gitignore)
  python3 tools/platzhalter.py                          # nur anzeigen: was fehlt, was würde ersetzt
  python3 tools/platzhalter.py --einsetzen              # wirklich ersetzen

Danach enthalten die Dateien eigene Daten: nur noch in ein PRIVATES Repo hochladen.
Leere Werte bleiben als Platzhalter stehen. PERSON1 … PERSON5 ersetzen nur den angezeigten Namen ("Person1"),
nicht die Entitäts-IDs (sensor.person1_…).
"""
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
WERTE = WURZEL / "platzhalter-werte.txt"
AUSLASSEN = {"README.md", "platzhalter.beispiel.txt", "platzhalter-werte.txt", "platzhalter.py", "pre-commit", "LICENSE"}
ENDUNGEN = {".yaml", ".yml", ".py", ".js", ".jinja", ".json", ".conf", ".sh", ".h", ".md", ".flux", ".example", ".dashboard_zuhause"}
IP = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
TOKEN = re.compile(r"__[A-Z][A-Z0-9_]*[A-Z0-9]__")


def werte_lesen():
    if not WERTE.exists():
        sys.exit("platzhalter-werte.txt fehlt. Zuerst: cp platzhalter.beispiel.txt platzhalter-werte.txt")
    werte = {}
    for nr, zeile in enumerate(WERTE.read_text(encoding="utf-8").splitlines(), 1):
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#"):
            continue
        if "=" not in zeile:
            sys.exit(f"platzhalter-werte.txt, Zeile {nr}: '=' fehlt")
        name, wert = (x.strip() for x in zeile.split("=", 1))
        if wert and name.endswith("_IP") and not IP.match(wert):
            sys.exit(f"platzhalter-werte.txt, Zeile {nr}: {name} ist keine IPv4-Adresse")
        if wert:
            werte[name] = wert
    if "BT_MAC" in werte:   # PipeWire und BlueZ schreiben die Adresse mit Unterstrichen
        werte["BT_MAC"] = werte["BT_MAC"].upper()
        werte["BT_MAC_UNTERSTRICH"] = werte["BT_MAC"].replace(":", "_")
    return werte


def dateien():
    for p in sorted(WURZEL.rglob("*")):
        rel = p.relative_to(WURZEL)
        if p.is_file() and rel.parts[0] not in (".git", "docs") and p.name not in AUSLASSEN and p.suffix in ENDUNGEN:
            yield p, rel


def ersetzen(text, werte):
    for name, wert in werte.items():
        if re.fullmatch(r"PERSON\d", name):
            text = re.sub(rf"\b{name.capitalize()}(?=s?\b)", lambda m: wert, text)
        else:
            text = text.replace(f"__{name}__", wert)
    return text


def main():
    einsetzen = "--einsetzen" in sys.argv[1:]
    werte = werte_lesen()
    offen, geaendert = {}, 0
    for p, rel in dateien():
        try:
            alt = p.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        neu = ersetzen(alt, werte)
        for t in TOKEN.findall(neu):
            offen.setdefault(t, set()).add(rel.as_posix())
        if neu != alt:
            geaendert += 1
            if einsetzen:
                p.write_bytes(neu.encode("utf-8"))
    print(f"{geaendert} Dateien {'geändert' if einsetzen else 'würden geändert (nichts geschrieben, dafür --einsetzen)'}")
    for t, wo in sorted(offen.items()):
        print(f"noch offen: {t}  in {', '.join(sorted(wo)[:4])}{' …' if len(wo) > 4 else ''}")


if __name__ == "__main__":
    main()
