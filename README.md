# Homeserver-Vorlage

Ein kompletter Homeserver zum Nachbauen: Smart Home, Messdaten, Medien, Fotos, Werbeblocker, Fernzugriff, Überwachung,
Backup und ein selbst gebautes 7-Zoll-Display fürs Wohnzimmer. Alles läuft in Docker auf einem stromsparenden Rechner.

Das hier ist die bereinigte Fassung eines Servers, der so im Alltag läuft. Adressen, Namen, Zugangsdaten, Orte und
persönliche Messwerte sind entfernt. An ihrer Stelle stehen **Platzhalter** wie `__SERVER_IP__`, Rollen wie `Person1` und
Beispiele wie `Tankstelle 1`.

Du kannst alles übernehmen oder dir nur einzelne Teile herausnehmen. Jeder Ordner funktioniert für sich.

## Was drin ist

| Ordner | Dienst | Port |
|---|---|---|
| [homeassistant/](homeassistant/) | Home Assistant mit rund 40 YAML-Paketen, Dashboard, Vorlagen | 8123 |
| [esphome/](esphome/) | Wohnzimmer-Display (Waveshare ESP32-S3, 7 Zoll, 800 × 480) in sieben [Designs](esphome/designs/README.md), mit Simulator | 6052 |
| [messdaten/](messdaten/) | InfluxDB + Grafana für Langzeitwerte | 8086 (nur lokal), 3000 |
| [ki-assistent/](ki-assistent/) | lokaler Sprach-Assistent mit Ollama, Whisper und Piper, täglicher Energie-Bericht | – |
| [immich/](immich/) | Fotos, mit eigenem Proxy für öffentliche Freigabelinks | 2283 |
| [jellyfin/](jellyfin/) | Filme, Serien, Musik | 8096 |
| [music-assistant/](music-assistant/) | Musik und Radio für Lautsprecher | 8095 |
| [airplay/](airplay/) | AirPlay-Empfänger, der eine Musikanlage per Bluetooth bespielt | 5000 |
| [jdownloader/](jdownloader/) | Downloads, werden geprüft (ClamAV) und einsortiert | 5800 |
| [adguard/](adguard/) | Werbeblocker per DNS | 53, 3002 |
| [tailscale/](tailscale/) | Zugriff von unterwegs (VPN) | – |
| [uptime-kuma/](uptime-kuma/) | Überwachung, dazu eine Meldung, wenn der ganze Server ausfällt | 3001 |
| [diun/](diun/) | meldet neue Container-Versionen | – |
| [homepage/](homepage/) | Startseite mit allen Diensten | 3003 |
| [backup/](backup/) | verschlüsseltes tägliches Backup auf einen Windows-PC | – |

### Ideen, die sich auch einzeln lohnen

- **Klimaanlage herunterregeln statt an/aus** mit lernendem Ausgleich: [klima_person1.yaml](homeassistant/config/klima_person1.yaml)
- **Stromverbrauch je Phase auf Geräte aufteilen**: [phasen.yaml](homeassistant/config/phasen.yaml), [phasen.jinja](homeassistant/config/custom_templates/phasen.jinja)
- **Arbeitszahl der Wärmepumpe selbst messen** und Änderungen wetterbereinigt vergleichen: [waermepumpe.yaml](homeassistant/config/waermepumpe.yaml), [Grafana-Generator](messdaten/grafana/tools/waermepumpe_vergleich_erzeugen.py)
- **Badfenster vergessen?** Erkennung nur aus dem Temperaturverlauf: [bad_fenster.yaml](homeassistant/config/bad_fenster.yaml)
- **Lampe pulsiert, wenn die Wäsche fertig ist**: [lampensignal.yaml](homeassistant/config/lampensignal.yaml)
- **Essensplan mit Einkaufsliste**: [essen/](homeassistant/config/essen/)
- **Totmannschalter ohne eigenen Server draußen**: [lebenszeichen.sh](uptime-kuma/tools/lebenszeichen.sh)
- **Hinweise überall gleichzeitig wegdrücken**, bis der Anlass neu auftritt: [hinweise.yaml](homeassistant/config/hinweise.yaml), [hinweise.jinja](homeassistant/config/custom_templates/hinweise.jinja)
- **Küchen-Timer in Home Assistant**, der auf jedem Display-Design meldet: [kuechentimer.yaml](homeassistant/config/kuechentimer.yaml)
- **Display-Oberfläche testen, ohne sie aufzuspielen**: [esphome/simulator/](esphome/simulator/)

## Loslegen

```sh
git clone <adresse-dieses-repos> ~/homeserver && cd ~/homeserver
cp platzhalter.beispiel.txt platzhalter-werte.txt    # eigene Werte eintragen
python3 tools/platzhalter.py                         # zeigt, was ersetzt würde und was noch fehlt
python3 tools/platzhalter.py --einsetzen
```

Die ganze Anleitung Schritt für Schritt: **[docs/einrichtung.md](docs/einrichtung.md)**.
Einstellungen am Betriebssystem (Deckel zu, Akku, Bluetooth): **[docs/system.md](docs/system.md)**.

> **Nach dem Einsetzen stehen deine Daten in den Dateien.** Lade diese Fassung nur in ein **privates** Repo.
> Zum Mitentwickeln an der Vorlage einen zweiten, unausgefüllten Klon benutzen.

## Was du anpassen musst

- **Platzhalter** `__NAME__`: stehen alle in [platzhalter.beispiel.txt](platzhalter.beispiel.txt).
- **Zugangsdaten**: neben jeder `docker-compose.yml`, die welche braucht, liegt eine `env.example`. Als `.env` kopieren und
  ausfüllen. Für Home Assistant und ESPHome gibt es `secrets.example.yaml`.
- **Entitäten**: Die YAML-Pakete erwarten bestimmte Namen, z. B. `sensor.wohnzimmer_temperatur`.
  `python3 tools/entitaeten.py` zeigt, welche in deinem Home Assistant fehlen.
- **Personen**: `person1` ist die Person mit Klimaanlage und Schreibtisch im Zimmer, `person3` bekommt die Hinweise zur
  Wärmepumpe. Angezeigte Namen setzt das Platzhalter-Skript, die Entitäts-IDs bleiben `person1` bis `person5`.
- **Eigene Listen**: Räume des Saugroboters, Tankstellen, Playlists, Radiosender, Gerichte und Geräte je Phase stehen als
  Beispiel in den Dateien.
- **Zahlen**: Schwellen, Heizkurven und Uhrzeiten sind Beispiele. An der eigenen Anlage nachmessen.

Was du nicht hast, lässt du weg: in [configuration.yaml](homeassistant/config/configuration.yaml) die Zeile des Pakets
auskommentieren.

## Sicherheit

- Kein Dienst ist für das offene Internet gedacht. Von unterwegs nur über Tailscale, keine Portfreigaben im Router.
- Grafana zeigt seine Diagramme im Heimnetz ohne Anmeldung (`GF_AUTH_ANONYMOUS_ENABLED`). Wer das nicht will, schaltet es ab.
- Der Commit-Hook in [tools/git-hooks/](tools/git-hooks/pre-commit) hält Passwörter und deine Platzhalter-Werte aus Commits heraus.
  Einschalten: `git config core.hooksPath tools/git-hooks` (braucht [gitleaks](https://github.com/gitleaks/gitleaks)).
- Der Urlaubsmodus täuscht Anwesenheit vor. Die Zeiten hier sind Beispiele; behalte deine eigenen für dich.

## Was fehlt

- Vorschaubilder der Display-Designs. Der Simulator erzeugt sie mit deinen Werten.
- Daten von Home Assistant aus `.storage` (Integrationen, Geräte, Anmeldungen). Integrationen richtest du in der Oberfläche ein.
- Fremder Code: HACS-Karten und Integrationen installierst du selbst, die Liste steht in der Anleitung.

## Mitmachen

Fehler, Fragen und Verbesserungen gern als Issue oder Pull Request. Bitte keine eigenen Adressen, Namen oder Token mitschicken.

Lizenz: [MIT](LICENSE). Das Display-Design „Querschnitt“ enthält abgewandelten Code von Tristan Teufel, ebenfalls MIT
([Lizenztext](esphome/designs/6-querschnitt/LIZENZ-fremd.txt)). Spritpreise: [Tankerkönig](https://www.tankerkoenig.de), Songtexte: [LRCLIB](https://lrclib.net).
