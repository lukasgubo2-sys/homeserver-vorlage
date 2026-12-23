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
./design.py neu 4-hell "Hell" farbig      # Kopie von „Farbig“ als Anfang
# 4-hell/generator.py ändern, Text und Farben in 4-hell/info.json anpassen
../simulator/simulator.sh bauen hell && ../simulator/simulator.sh fotos   # alle Seiten mit echten Werten ansehen
./design.py bilder hell                   # Vorschaubilder für diese Seite
./design.py anmelden                      # Liste in Home Assistant, am Display und hier ergänzen
./design.py wechseln hell
```

Regeln, damit das Wechseln überall funktioniert:

- **Ein neues Design überschreibt nie ein altes.** Neuer Ordner, nächste Nummer.
- Die Seite `einstellungen` (Optionen) ist die letzte Seite und hat einen freien Platz für die Taste „Design“
  (`taste` in `info.json`: x, y, Breite, Höhe). Taste und Auswahlfenster baut [gemeinsam/auswahl.py](gemeinsam/auswahl.py) in jedes Design ein.
- Schriften `font_s`, `font_m` und `font_l` müssen vorhanden sein; höchstens 8 Designs passen ins Auswahlfenster.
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
| `design.py` | das Werkzeug (Aufruf ohne Angabe zeigt die Hilfe) |
| `display-design.path`, `.service` | führen eine Auswahl aus Home Assistant auf dem Server aus |

Ablauf: Auswahl → `input_select.display_design` → Datei `.display-design` → `display-design.path` → `design.py auftrag` → Display.
Das Display meldet danach selbst, welches Design läuft (`sensor.wohnzimmer_display_design`).

Einmalig einrichten (nach einer Neuinstallation des Servers):

```sh
systemctl --user enable --now ~/homeserver/esphome/designs/display-design.path
systemctl --user link ~/homeserver/esphome/designs/display-design.service
```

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
