# Einstellungen am Betriebssystem

Getestet auf einem Laptop mit Fedora. Auf anderen Rechnern braucht man nur, was passt. Diese Einstellungen liegen im System
und nicht in diesem Repo.

## Laptop als Dauerläufer (Deckel zu)

```sh
sudo mkdir -p /etc/systemd/logind.conf.d
sudo tee /etc/systemd/logind.conf.d/10-homeserver.conf <<'EOF'
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
EOF
sudo systemctl reload systemd-logind
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target suspend-then-hibernate.target
```

## Ohne grafische Oberfläche (spart rund 250 MB RAM)

```sh
sudo systemctl set-default multi-user.target      # zurück: graphical.target
```

Der Bildschirm bleibt dabei an. Ein kleiner Dienst schaltet ihn aus, `/etc/systemd/system/bildschirm-aus.service`.
`<anzeige>` ist der Name aus `ls /sys/class/backlight`:

```ini
[Unit]
After=systemd-backlight@backlight:<anzeige>.service

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'echo 0 > /sys/class/backlight/<anzeige>/brightness; echo 4 > /sys/class/backlight/<anzeige>/bl_power; true'

[Install]
WantedBy=multi-user.target
```

```sh
sudo systemctl enable bildschirm-aus.service
```

## Akku schonen (Ladelimit 80 %)

Nur wenn der Laptop das unterstützt. `<akku>` ist der Name aus `ls /sys/class/power_supply`, oft `BAT0`:

```sh
echo 'ACTION=="add|change", SUBSYSTEM=="power_supply", KERNEL=="<akku>", ATTR{charge_control_end_threshold}="80"' \
  | sudo tee /etc/udev/rules.d/90-battery-charge-limit.rules
sudo udevadm control --reload
echo 80 | sudo tee /sys/class/power_supply/<akku>/charge_control_end_threshold
```

## Bluetooth-Ton ohne Anmeldung am Bildschirm

Ohne angemeldete Sitzung schaltet WirePlumber Bluetooth-Ton ab. Abhilfe in
`~/.config/wireplumber/wireplumber.conf.d/51-bluetooth-ohne-anmeldung.conf`:

```
wireplumber.profiles = { main = { monitor.bluez.seat-monitoring = disabled } }
```

```sh
systemctl --user restart wireplumber
loginctl enable-linger $USER       # Benutzer-Dienste laufen auch ohne Anmeldung
```

## USB-Hub schläft ein

Manche USB-C-Hubs wachen unter Linux nicht auf, wenn ein langsames Gerät (z. B. ein Zigbee-Stick) eingesteckt wird. Dann den Stromsparmodus für
diesen Hersteller abschalten. `<id>` ist der erste Teil der Nummer, die `lsusb` anzeigt:

```sh
echo 'ACTION=="add", SUBSYSTEM=="usb", ATTR{idVendor}=="<id>", TEST=="power/control", ATTR{power/control}="on"' \
  | sudo tee /etc/udev/rules.d/50-usb-hub-kein-schlaf.rules
sudo udevadm control --reload
```

Den Zigbee-Stick an eine kurze USB-Verlängerung stecken. USB-3-Geräte direkt daneben stören den Funk.

## Was die Compose-Dateien voraussetzen

- `security_opt: label=disable` ist für SELinux (Fedora). Auf Debian/Ubuntu schadet es nicht.
- Home Assistant braucht `NET_ADMIN`, `NET_RAW` und `/run/dbus` für Bluetooth-Sensoren.
- Viele Dienste laufen als Benutzer 1000. Hat dein Benutzer eine andere Nummer (`id -u`), die Werte in den Compose-Dateien ändern.
- Der Sensor „Homeserver Leistung“ liest den Verbrauch aus `/sys/class/hwmon`. Das gibt es nicht auf jedem Rechner.
