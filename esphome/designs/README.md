# Display-Designs

Jedes Aussehen des Wohnzimmer-Displays hat hier seinen eigenen Ordner. Man kann jederzeit zwischen ihnen wechseln.

## Wechseln

- **Am Display:** Mehr → Optionen → **Design** (im Design „Klassisch“: Leiste → Optionen), dann das gewünschte antippen.
- **In Home Assistant:** Dashboard „Zuhause“ → System → **Display-Design**.
- **Auf dem Server:** `esphome/designs/design.py wechseln farbig`

Die Firmware liegt fertig gebaut auf dem Server, deshalb dauert ein Wechsel nur rund 40 Sekunden. Nach einer Änderung
am Design oder einem ESPHome-Update wird sie beim nächsten Wechsel einmal neu gebaut (1–3 Minuten). Klappt ein Wechsel nicht,
bleibt das alte Design, und in Home Assistant steht eine Meldung.

## Die Designs

<!-- LISTE -->

### Plakat

Komplett neu gedacht: jede Seite ein Plakat in einer Farbe, riesige Schrift, Wörter statt Symbole. Mit 24-Stunden-Tagesuhr, Küchen-Timer, Zettel zum Draufkritzeln, Vier gewinnt und einem Haus, das in ganzen Sätzen erzählt.  
Ordner: [7-plakat/](7-plakat/) · Stand: 7. Design

### Querschnitt

Ein Haus im Querschnitt als Startseite und Menü: Räume färben sich nach Temperatur, Licht leuchtet, Strom fließt als Punkte. Auf Grundlage von esphome-house-panel und esphome-energy-dashboard (Tristan Teufel, MIT-Lizenz).  
Ordner: [6-querschnitt/](6-querschnitt/) · Stand: 6. Design

### Himmel

Der Hintergrund ist ein Himmel, der mit Uhrzeit, Sonnenstand und Wetter mitgeht, auf der Startseite mit Hügeln und Haus. Karten wie aus Glas, schmale Leiste rechts.  
Ordner: [5-himmel/](5-himmel/) · Stand: 5. Design

### Hell

Weiße Karten auf hellem Grund, zarte Farbflächen je Thema, dunkle Schrift. Aufteilung wie „Farbig“.  
Ordner: [4-hell/](4-hell/) · Stand: 4. Design

### Farbig

Die dritte Generation: Leiste links, große Schrift (Rubik), je Thema eine volle Farbe.  
Ordner: [3-farbig/](3-farbig/) · Stand: 3. Generation

### Nachtblau

Die zweite Generation: dunkelblaue Karten, Leiste unten, Startseite mit „Als Nächstes“ und Strom-Ring.  
Ordner: [2-nachtblau/](2-nachtblau/) · Stand: 2. Generation

### Klassisch

Die erste Generation: dunkelgraue Karten, Leiste unten, gelber Strich unter der gewählten Taste.  
Ordner: [1-klassisch/](1-klassisch/) · Stand: 1. Generation

<!-- /LISTE -->

Vorschaubilder sind nicht dabei. Eigene erzeugt der Simulator (siehe „Neues Design“).

## Neues Design

```sh
cd ~/homeserver/esphome/designs
./design.py neu 8-retro "Retro" hell      # Kopie von „Hell“ als Anfang
# 8-retro/generator.py ändern, Text und Farben in 8-retro/info.json anpassen
../simulator/simulator.sh bauen retro && ../simulator/simulator.sh fotos   # alle Seiten mit echten Werten ansehen
../simulator/simulator.sh fotos --sonderfaelle   # dasselbe mit Unwetter, Einspeisung, Musik, Roboter, allen Lampen an
./design.py bilder retro                  # Vorschaubilder für diese Seite
./design.py anmelden                      # Liste in Home Assistant, am Display und hier ergänzen
./design.py wechseln retro
```

„Hell“ hat dieselbe Aufteilung wie „Farbig“, nur andere Farben: Oben in `generator.py` stehen alle Farben beisammen, dazu wenige in `display_helpers.h`.
Wer nur andere Farben will, fängt am besten dort an.

„Himmel“ ist anders gebaut: Der Himmel wird am Display gerechnet (`display_helpers.h`, Abschnitt „Himmel“), die Karten sind durchscheinend.
- Farben `GLAS`, `KNOPF`, `SPUR`, `DRUCK`, `FREI` sind Platzhalter für durchscheinende Flächen. Zur Laufzeit immer `disp::flaeche()` statt `lv_obj_set_style_bg_color` nehmen.
- Diagramme malen ihren Hintergrund mit `disp::grund` nach (durchsichtige Zeichenflächen bräuchten doppelt so viel Speicher) und müssen deshalb beim Öffnen der Seite neu gezeichnet werden (`on_load`).
- Tageszeiten und Wetter im Simulator: `simulator/arbeit/szenario.json`, z. B. `{"sun.sun|elevation": "1", "sun.sun|azimuth": "230", "weather.forecast_home": "snowy"}`; danach wieder löschen.

„Querschnitt“: Das Haus der Startseite malt der Namensraum `quer` in `display_helpers.h`, die Zimmer stehen in der Tabelle `RAEUME` oben in `generator.py`.
Die Aufteilung ist ein Beispiel und muss an das eigene Haus angepasst werden.

„Plakat“ hat einen eigenen Generator (rund 1200 Zeilen statt 4500) und ist die beste Vorlage für etwas ganz Neues: je Seite ein Aufruf
`seite(name, elemente, skript)`, das Skript füllt die Seite, sobald neue Werte da sind. Eigene Funktionen (Tagesuhr, Zettel, Vier gewinnt)
stehen im Namensraum `plakat` in `display_helpers.h`.

Regeln, damit das Wechseln überall funktioniert:

- **Ein neues Design überschreibt nie ein altes.** Neuer Ordner, nächste Nummer.
- Die Seite `einstellungen` (Optionen) ist die letzte Seite und hat einen freien Platz für die Taste „Design“
  (`taste` in `info.json`: x, y, Breite, Höhe). Taste und Auswahlfenster baut [gemeinsam/auswahl.py](gemeinsam/auswahl.py) in jedes Design ein.
- Schriften `font_s`, `font_m` und `font_l` müssen vorhanden sein; höchstens 8 Designs passen ins Auswahlfenster (`MAX` in `gemeinsam/auswahl.py`; 7 sind belegt).
- Daten kommen aus denselben Home-Assistant-Sensoren (`sensor.display_*`). Wer dort etwas umbenennt oder entfernt, muss alle Designs prüfen.
- Neue Funktionen kommen nur ins neueste Design. Die älteren bleiben, wie sie waren.

## Aufbau

| Datei | Inhalt |
|---|---|
| `<nr>-<name>/generator.py` | erzeugt die ESPHome-YAML mit allen Seiten |
| `<nr>-<name>/display_helpers.h` | Zeichenfunktionen für Graphen, Kalender, Songtext |
| `<nr>-<name>/info.json` | Titel, Beschreibung, Platz und Farben der Design-Auswahl |
| `<nr>-<name>/bilder/` | Vorschaubilder |
| `gemeinsam/auswahl.py` | die Design-Auswahl, die jedes Design bekommt |
| `gemeinsam/wegdruecken.py` | ✕ und „Alle weg“ auf der Seite Hinweise, für jedes Design |
| `design.py` | das Werkzeug (Aufruf ohne Angabe zeigt die Hilfe) |
| `display-design.path`, `.service` | führen eine Auswahl aus Home Assistant auf dem Server aus |

Ablauf: Auswahl → `input_select.display_design` → Datei `.display-design` → `display-design.path` → `design.py auftrag` → Display.
Das Display meldet danach selbst, welches Design läuft (`sensor.wohnzimmer_display_design`).

Einmalig einrichten (nach einer Neuinstallation des Servers):

```sh
systemctl --user enable --now ~/homeserver/esphome/designs/display-design.path
systemctl --user link ~/homeserver/esphome/designs/display-design.service
```

## Was aus fremden Projekten stammt

- **Designs 1–5 und 7:** kein fremder Code. Benutzt werden nur ESPHome/LVGL, Schriften von Google Fonts und die Material-Design-Symbole.
- **Design 6 „Querschnitt“:** Haus im Querschnitt, Farben und Raumtönung nach
  [esphome-house-panel](https://github.com/firsttris/esphome-house-panel), Energiekreise mit laufenden Punkten nach
  [esphome-energy-dashboard](https://github.com/firsttris/esphome-energy-dashboard), beide von Tristan Teufel, MIT-Lizenz
  ([Lizenztext](6-querschnitt/LIZENZ-fremd.txt)).
- Wer weiteres übernimmt: nur Projekte mit freier Lizenz (MIT, Apache), den Lizenztext mit in den Ordner legen. Nicht übernehmen, nur
  anschauen: homeassistant_espscreen (AGPL), Hemma (GPL) sowie RyanEwen/esphome-lvgl und esphome_lvgl_hmi_garage (keine Lizenz).

## Ideen von anderen Projekten

| Projekt | Was daran interessant ist |
|---|---|
| [Tessera / homeassistant_espscreen](https://github.com/MaxGramser/homeassistant_espscreen) | fertige Kachel-Oberfläche mit Editor in Home Assistant, unterstützt auch das 7-Zoll-Waveshare; helle und dunkle Ansicht |
| [lvgl_theme_shadcn](https://github.com/AlixANNERAUD/lvgl_theme_shadcn) | sehr schlichtes Schwarz-Weiß-Aussehen, hell/dunkel umschaltbar |
| [RyanEwen/esphome-lvgl](https://github.com/RyanEwen/esphome-lvgl) | Wochenwetter mit Temperaturbalken, Uhr und Termin auf dem Fotobild |
| [esphome_lvgl_hmi_garage](https://github.com/bennydiamond/esphome_lvgl_hmi_garage) | gleiche Display-Größe, leuchtende Ränder an eingeschalteten Tasten |
| [Guition-ESP32-S3-4848S040](https://github.com/alaltitov/Guition-ESP32-S3-4848S040) | große Uhr in der Mitte, runder Temperaturring |
| [Hemma](https://github.com/willsanderson/Hemma), [Aura domu](https://github.com/krystianokris/aura-domu) | Dashboards für Tablet und Handy, gute Vorlagen für Farben und Aufteilung |
| [ESPHomeDesigner](https://github.com/koosoli/ESPHomeDesigner) | Display-Seiten mit der Maus zusammenklicken; LVGL dort noch als Versuch |
