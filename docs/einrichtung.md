# Einrichtung Schritt für Schritt

Die Reihenfolge ist so gewählt, dass jeder Schritt für sich läuft. Du kannst nach jedem aufhören.

## 1. Hardware

| Teil | im Original | Ersatz |
|---|---|---|
| Server | Laptop mit Linux, 8 GB RAM | jeder Linux-Rechner, x86 oder ARM, ab 8 GB RAM |
| Zigbee | USB-Stick, über ZHA | jeder von ZHA unterstützte Stick |
| Stromzähler | Messgerät mit einem Wert je Phase, dazu einzelne Messzangen | jede Messung mit einer Leistung je Phase |
| Steckdosen, Schalter, Lampen | gemischt, über WLAN, Zigbee und Bluetooth | beliebig, Entitäten passend benennen. Relais, Rauchmelder, Lampen-Skript und `shelly_*` nutzen die Schnittstelle von Shelly-Geräten, bei anderen anpassen |
| Display | Waveshare ESP32-S3 Touch LCD 7 Zoll (800 × 480) | anderes Display: Pins und Größe im Generator ändern |
| Router | Router mit Integration in Home Assistant | beliebig, sonst fehlen Gast-WLAN und Internet-Kachel |
| KI-Rechner | PC mit Grafikkarte, nicht dauerhaft an | weglassen möglich |
| Backup-Ziel | Windows-PC mit Freigabe | jedes Ziel, das restic kennt |

Arbeiten an der Hausinstallation, an Messzangen im Zählerschrank und an der Wärmepumpe gehören in die Hand einer Elektrofachkraft.

## 2. Grundlagen

1. Linux installieren, Docker mit Compose-Plugin einrichten, den eigenen Benutzer in die Gruppe `docker` aufnehmen.
2. Dem Server im Router eine feste Adresse geben.
3. Repo nach `~/homeserver` klonen. Einige Skripte erwarten zusätzlich `~/homeassistant`:
   ```sh
   ln -s ~/homeserver/homeassistant ~/homeassistant
   ln -s ~/homeserver/messdaten ~/messdaten
   ```
4. Ordner für Medien und Fotos anlegen. Fehlen sie, legt Docker sie als root an:
   ```sh
   mkdir -p ~/medien/{downloads,filme,serien,anime,musik,mediathek,mediathek-filme} ~/fotos/{immich,Bilderrahmen}
   ```
5. Platzhalter eintragen und einsetzen (siehe [README](../README.md#loslegen)).
6. Auf einem Laptop: [system.md](system.md) durchgehen.

Ein Dienst startet immer gleich. Vorher seine `env.example` kopieren und ausfüllen, falls es eine gibt:

```sh
cd ~/homeserver/<ordner>
cp env.example .env && chmod 600 .env
docker compose up -d
```

Aktualisieren: `docker compose pull && docker compose up -d`.

## 3. Home Assistant

1. In `homeassistant/config`: `cp secrets.example.yaml secrets.yaml`, Werte eintragen.
2. In [homeassistant/docker-compose.yml](../homeassistant/docker-compose.yml) den Zigbee-Stick prüfen (`ls /dev/serial/by-id/`). Ohne Stick den
   Block `devices` löschen, sonst startet der Container nicht.
3. Für den Anfang in [configuration.yaml](../homeassistant/config/configuration.yaml) alle Pakete auskommentieren, zu denen die Geräte
   noch fehlen. Dann nach und nach einschalten.
4. Starten, `http://<server>:8123` öffnen, Konto anlegen.
5. Unter *Profil → Sicherheit* ein langlebiges Token anlegen und in `homeassistant/.ha-token` speichern (`chmod 600`). Die Skripte lesen es dort.
6. Integrationen in der Oberfläche hinzufügen:

   | Integration | gebraucht für |
   |---|---|
   | ZHA und die Integrationen deiner Steckdosen, Schalter und Lampen (z. B. Shelly, Tuya Local) | Sensoren, Schalter, Lampen |
   | Integration deiner Wärmepumpe | „Abfragen aktivieren“ in den Systemoptionen ausschalten, siehe Kopf von [waermepumpe.yaml](../homeassistant/config/waermepumpe.yaml) |
   | Integration deiner Klimaanlage | `climate.klimaanlage_person1` |
   | Integration deines Saugroboters | Entitäten `saugroboter_*`; Zustände und Modi in [saugroboter.jinja](../homeassistant/config/custom_templates/saugroboter.jinja) mit dem eigenen Gerät vergleichen |
   | Integration deines Routers, Drucker (IPP), System Monitor | Seite „Haus“ am Display, Entitäten `router_*` |
   | Tankerkönig | Spritpreise, eigener kostenloser API-Schlüssel |
   | Deutscher Wetterdienst Warnungen, Met.no | Wetter und Warnungen |
   | Lokaler Kalender | `mullabfuhr`, `geburtstage`, `familie`, `sport`, `formel_1`, `motogp`, `fussball`, `feiertage` |
   | Music Assistant, AdGuard Home, InfluxDB, Ollama, Wyoming, ESPHome | die Dienste aus diesem Repo |
   | Bring! | Einkaufsliste aufs Handy |

7. Entitäten so umbenennen, wie die Pakete sie erwarten. Was fehlt, zeigt `python3 tools/entitaeten.py`.
8. Personen `person1` bis `person5` anlegen (so viele wie nötig) und die Handys zuordnen. Die Mitteilungen gehen an
   `notify.mobile_app_handy_person1` usw., das ist der Gerätename in der Home-Assistant-App.

### Dashboard

Das Dashboard „Zuhause“ liegt als Export in [homeassistant/dashboards/](../homeassistant/dashboards/). Es braucht die HACS-Karte
**mini-graph-card**.

Einspielen: in Home Assistant ein neues Dashboard mit der Adresse `dashboard-zuhause` anlegen. Im Raw-Editor den Inhalt von
`data.config` einfügen. Den gibt dieser Befehl aus:

```sh
python3 -c 'import json; print(json.dumps(json.load(open("homeassistant/dashboards/lovelace.dashboard_zuhause"))["data"]["config"], ensure_ascii=False, indent=1))'
```

JSON ist gültiges YAML, der Editor nimmt es so an. Einzelne Ansichten waren im Original nur für bestimmte Benutzer sichtbar; hier sieht sie
jeder. Einschränken: Ansicht bearbeiten → *Sichtbarkeit*.

### Müllkalender

[muellkalender.py](../homeassistant/tools/muellkalender.py) funktioniert nur, wenn dein Landkreis AWIDO nutzt. Kürzel des Landkreises und Ort sind
Platzhalter, die Kennung der eigenen Straße kommt in `homeassistant/tools/.awido-oid`. Sonst die Termine von Hand in `calendar.mullabfuhr`
eintragen oder eine passende Integration nehmen.

## 4. Wohnzimmer-Display

1. `esphome/env.example` und `esphome/config/secrets.example.yaml` kopieren und ausfüllen, dann ESPHome starten.
2. Firmware bauen (beim ersten Mal lädt ESPHome rund 2 GB Werkzeuge):
   ```sh
   esphome/designs/design.py bauen farbig
   ```
3. Das erste Mal per USB aufspielen: USB-C an Buchse „UART1“, BOOT halten, RESET drücken, BOOT loslassen. Dann im Browser über
   <https://web.esphome.io> die Firmware auswählen.
4. Das Display öffnet das WLAN „Wohnzimmer-Display“ (Passwort `ap_password`). Dort das eigene WLAN eintragen.
5. Im Router eine feste Adresse vergeben, sie muss zu `DISPLAY_IP` passen. In Home Assistant die ESPHome-Integration hinzufügen und dort
   erlauben, dass das Gerät Aktionen ausführen darf.
6. Ab jetzt per WLAN: `esphome/designs/design.py wechseln farbig`.

Statt `farbig` geht jedes der sieben Designs: `klassisch`, `nachtblau`, `farbig`, `hell`, `himmel`, `querschnitt`, `plakat`.
„Querschnitt“ zeigt ein Beispielhaus. Die eigenen Räume trägst du in der Tabelle `RAEUME` oben in
[generator.py](../esphome/designs/6-querschnitt/generator.py) ein.

Designs wechseln und eigene anlegen: [esphome/designs/README.md](../esphome/designs/README.md).

Bekannte Fallen:

- ESP-IDF ist im Generator auf eine Version festgelegt. Mit neueren ist dieses Display hier nicht getestet.
- Der Start dauert über 10 s, weil alle Seiten aufgebaut werden. Deshalb steht die Watchdog-Zeit auf 30 s. Ist sie zu kurz, springt das
  Display nach einem Update still auf die alte Firmware zurück.
- Namen und Texte dürfen nur Zeichen enthalten, die in der jeweiligen Schrift eingebaut sind (Liste `glyphs` im Generator).

## 5. Messdaten

1. `messdaten/env.example` kopieren. Passwörter und `INFLUX_ADMIN_TOKEN` ausfüllen, `INFLUX_GRAFANA_TOKEN` noch leer lassen. Den Ordner
   `messdaten/grafana/data` anlegen, er muss dem Benutzer 1000 gehören. Starten.
2. Bucket für die Langzeitwerte anlegen:
   ```sh
   docker exec influxdb influx bucket create -n ha_langzeit -o zuhause -r 0
   ```
3. Aufgabe, die Minutenmittel dorthin schreibt (InfluxDB-Oberfläche → *Tasks*, oder `influx task create`):
   ```flux
   option task = {name: "Minutenmittel", every: 5m, offset: 30s}
   from(bucket: "ha_roh")
     |> range(start: -10m)
     |> filter(fn: (r) => r._field == "value")
     |> aggregateWindow(every: 1m, fn: mean, createEmpty: false)
     |> to(bucket: "ha_langzeit")
   ```
4. Lese-Token anlegen, als `INFLUX_GRAFANA_TOKEN` eintragen und auch in `homeassistant/config/.influx-lesetoken` speichern
   (für den Energie-Bericht):
   ```sh
   docker exec influxdb influx auth create -o zuhause --read-buckets -d "Grafana lesen"
   docker compose up -d
   ```
   InfluxDB zeigt Token seit 2.9 nur einmal an.
5. In Home Assistant die Integration InfluxDB einrichten: `http://127.0.0.1:8086`, Organisation `zuhause`, Bucket `ha_roh`. Welche
   Entitäten gespeichert werden, steht in `configuration.yaml`.

Das Dashboard „Wärmepumpe Vorher/Nachher“ braucht einen Stichtag: `BASIS_BIS` in
[waermepumpe_vergleich_erzeugen.py](../messdaten/grafana/tools/waermepumpe_vergleich_erzeugen.py) und den Start in der `.flux`-Datei daneben anpassen,
Skript laufen lassen.

## 6. Medien und Fotos

- **Jellyfin:** starten, Bibliotheken auf `/media/filme`, `/media/serien` usw. legen.
- **Immich:** `env.example` ausfüllen. Fotos liegen in `UPLOAD_LOCATION`. **Sie sind nicht im Backup dieses Repos**, extra sichern.
  Öffentliche Freigabelinks laufen über den Proxy und Tailscale Funnel, siehe Kommentar in der [docker-compose.yml](../immich/docker-compose.yml).
- **Diashow am Display:** Fotos nach `~/fotos/Bilderrahmen` legen oder in Immich ein Album „Bilderrahmen“ anlegen.
- **JDownloader:** Der Sortierer verschiebt fertige Downloads nach `~/medien/…`. Lade nur, wozu du berechtigt bist.
- **Music Assistant:** Anbieter in der Oberfläche anmelden. Playlists und Sender fürs Display stehen als Beispiel in
  [display_musik.yaml](../homeassistant/config/display_musik.yaml), die Nummern kommen aus der eigenen Bibliothek.
- **Ein/Aus und AirPlay-Neustart aus Home Assistant:** Home Assistant bekommt keinen Docker-Zugriff, sondern schreibt in eine Datei, auf die
  systemd reagiert:
  ```sh
  mkdir -p ~/.config/systemd/user
  ln -sf ~/homeserver/music-assistant/tools/music-assistant-steuerung.{path,service} ~/.config/systemd/user/
  systemctl --user daemon-reload && systemctl --user enable --now music-assistant-steuerung.path
  loginctl enable-linger $USER
  ```
- **AirPlay:** Bluetooth-Adapter der Anlage mit `bluetoothctl` koppeln und `trust` setzen. In
  [shairport-sync.conf](../airplay/shairport-sync.conf) muss `interface` die eigene Netzwerkkarte nennen (`ip link`).

## 7. Netzwerk und Überwachung

- **Tailscale:** Container starten, dann einmalig `docker exec tailscale tailscale up --hostname=homeserver --accept-dns=false` und den Link öffnen.
- **AdGuard Home:** Einrichtung über `http://<server>:3002`. Danach im Router den Server als bevorzugten DNS-Server eintragen und einen
  öffentlichen als alternativen. Dann geht das Internet auch, wenn der Server aus ist.
- **Uptime Kuma:** starten, dann die Monitore mit [einrichten.js](../uptime-kuma/tools/einrichten.js) anlegen (Aufruf steht im Kopf der Datei).
- **Meldung bei Totalausfall:** App ntfy installieren, ein langes zufälliges Thema ausdenken (`openssl rand -hex 16`), in
  `uptime-kuma/.ntfy-thema` speichern und in der App abonnieren. Wer das Thema kennt, kann mitlesen. Timer einschalten:
  ```sh
  cp ~/homeserver/uptime-kuma/tools/lebenszeichen.{service,timer} ~/.config/systemd/user/
  systemctl --user daemon-reload && systemctl --user enable --now lebenszeichen.timer
  ~/homeserver/uptime-kuma/tools/lebenszeichen.sh --test
  ```
- **Diun:** `WEBHOOK_TOKEN` in `diun/.env` und `diun_webhook` in `secrets.yaml` müssen gleich sein.
- **Homepage:** Schlüssel der Dienste in `homepage/.env` eintragen.

## 8. Backup

1. `restic` und `rclone` für die eigene Architektur herunterladen, Prüfsummen vergleichen, nach `backup/bin/` legen.
2. Auf dem Windows-PC (PowerShell als Administrator) einen eigenen Benutzer und eine Freigabe anlegen. Namen frei wählen:
   ```powershell
   $pw = Read-Host -AsSecureString "Passwort"
   New-LocalUser -Name <benutzer> -Password $pw -PasswordNeverExpires -UserMayNotChangePassword
   New-Item -ItemType Directory -Path C:\<ordner>
   New-SmbShare -Name <freigabe> -Path C:\<ordner> -ChangeAccess <benutzer>
   icacls C:\<ordner> /grant "<benutzer>:(OI)(CI)M"
   ```
   Das Netzwerkprofil muss „Privat“ sein, die Datei- und Druckerfreigabe in der Firewall erlaubt.
3. [backup-env.example](../backup/backup-env.example) und eine Datei mit einem langen Restic-Passwort im Ordner `backup/` anlegen. Die Namen stehen im Kopf von
   [homeserver-backup.sh](../backup/homeserver-backup.sh). **Das Restic-Passwort zusätzlich in einen Passwortmanager legen**, ohne es ist das
   Backup nicht lesbar.
4. Von Hand testen (`backup/homeserver-backup.sh`), dann `homeserver-backup.{service,timer}` nach `~/.config/systemd/user/` kopieren und den Timer einschalten.
5. Eine Wiederherstellung wirklich ausprobieren: `restic restore latest --target /tmp/test`.

Medien und Fotos sind nicht dabei.

## 9. KI-Assistent

Siehe [ki-assistent/README.md](../ki-assistent/README.md).
