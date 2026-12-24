#!/usr/bin/env python3
"""Display-Design "Plakat": komplett eigener Generator, nichts aus den anderen Designs außer den Daten aus Home Assistant.

Idee: jede Seite ist ein Plakat – eine volle Farbe, riesige Schrift, keine Karten, keine Symbole. Unten eine Zeile aus Wörtern
zum Umschalten, dazu Wischen nach links/rechts. Eigene Funktionen: Tagesuhr (24-Stunden-Ring mit Sonne, Strom, Regen, Terminen),
Küchen-Timer, Zettel zum Draufkritzeln, Vier gewinnt, „Das Haus erzählt“ in ganzen Sätzen, „Alles aus“.
Aufruf: generator.py <Ziel.yaml> (macht designs/design.py)"""
import sys

# ---------- Farben: Seite -> (Grund, Schrift)
TINTE, PAPIER, ROT, BLAU, GELB = '0x141414', '0xF4ECDD', '0xE5341F', '0x1F4FE0', '0xFFC800'   # wie in plakat:: (display_helpers.h)
GRUEN, ROSA, LILA, ORANGE, ZETTEL = '0x0B7A48', '0xFF8FC2', '0x5A2BDB', '0xFF7A1A', '0xFFF0A3'
SEITEN = {   # Reihenfolge = Nummer in id(seite); die ersten acht stehen unten als Wörter
    'home': (PAPIER, TINTE), 'wetter': (BLAU, PAPIER), 'energie': (GELB, TINTE), 'klima': (ROT, PAPIER),
    'licht': (TINTE, PAPIER), 'essen': (GRUEN, PAPIER), 'musik': (ROSA, TINTE), 'mehr': (LILA, PAPIER),
    'klimaanlage': (ROT, PAPIER), 'timer': (ORANGE, TINTE), 'zettel': (ZETTEL, TINTE), 'spiel': (PAPIER, TINTE),
    'hinweise': (ORANGE, TINTE), 'kalender': (PAPIER, TINTE), 'haus': (TINTE, PAPIER), 'einstellungen': (TINTE, PAPIER)}
NR = {s: i for i, s in enumerate(SEITEN)}
WORTE = [('home', 'HEUTE'), ('wetter', 'WETTER'), ('energie', 'STROM'), ('klima', 'WÄRME'), ('licht', 'LICHT'), ('essen', 'ESSEN'), ('musik', 'MUSIK'), ('mehr', 'MEHR')]
RAEUME = [('wohnzimmer', 'Wohnen', 'sensor.wohnzimmer_temperatur'), ('person1', 'Person1', 'sensor.person1_wohnzimmer_temperatur'),
          ('eltern', 'Eltern', 'sensor.schlafzimmer_temperatur'), ('bad', 'Bad', 'sensor.bad_temperatur'),
          ('aussen', 'Draußen', 'sensor.waermepumpe_aussentemperatur')]
KLIMA_ENT = 'climate.klimaanlage_person1'
SPIELER = "!lambda 'return id(m_player).state;'"
RING = 412   # Tagesuhr

# ---------- Helfer
def ind(s, n): return '\n'.join((' ' * n + z) if z.strip() else z for z in s.split('\n'))

def ha(aktion, **daten):
    """Home-Assistant-Aktion; Werte als YAML-Text (auch !lambda)."""
    return f"- homeassistant.action:\n    action: {aktion}\n" + ("    data:\n" + ''.join(f"      {k}: {v}\n" for k, v in daten.items()) if daten else '')

# Abstand vom oberen Rand des Textfelds bis zur Oberkante der Großbuchstaben (Anteil der Schriftgröße)
OBEN = {'a': 0.31, 't': 0.19}
GROESSE = {'font_a22': 22, 'font_a30': 30, 'font_l': 42, 'font_a56': 56, 'font_a74': 74, 'font_a92': 92, 'font_a190': 190, 'font_a290': 290, 'font_s': 19, 'font_m': 24}
def txt(x, y, text, font, id=None, w=None, h=None, farbe=None, align=None, wrap=False, extra=''):
    """Text; y = Oberkante der Großbuchstaben. Mit w: abgeschnitten mit … (oder umbrochen mit wrap=True)."""
    art = 't' if font in ('font_s', 'font_m') else 'a'
    oben = y - round(GROESSE[font] * OBEN[art])
    s = "- label:\n" + (f"    id: {id}\n" if id else '') + f"    x: {x}\n    y: {oben}\n    text_font: {font}\n"
    if w:
        zeile = round(GROESSE[font] * (1.1 if art == 't' else 1.52)) + 1
        s += f"    width: {w}\n    height: {h or zeile}\n    long_mode: {'WRAP' if wrap else 'DOT'}\n"
    if farbe: s += f"    text_color: {farbe}\n"
    if align: s += f"    text_align: {align}\n"
    if font == 'font_a290' or font == 'font_a190': s += "    clickable: false\n"
    return s + extra + f"    text: \"{text}\"\n"

def taste(x, y, w, h, klick, kinder=(), id=None, grund=None, farbe=None, extra=''):
    """Fläche zum Antippen; ohne grund unsichtbar, blitzt beim Drücken auf."""
    s = "- button:\n" + (f"    id: {id}\n" if id else '') + f"    x: {x}\n    y: {y}\n    width: {w}\n    height: {h}\n    radius: 0\n    pad_all: 0\n    border_width: 0\n    shadow_width: 0\n"
    s += f"    bg_color: {grund}\n    bg_opa: COVER\n    pressed:\n      bg_opa: 70%\n" if grund else "    bg_color: 0x808080\n    bg_opa: TRANSP\n    pressed:\n      bg_color: 0x808080\n      bg_opa: 35%\n"
    s += f"    text_color: {farbe or '@FARBE@'}\n"   # @FARBE@ = Schriftfarbe der Seite (wird beim Einsetzen ersetzt)
    s += extra + "    on_click:\n" + ind(klick.rstrip('\n'), 6) + "\n"
    if kinder: s += "    widgets:\n" + ind(''.join(kinder).rstrip('\n'), 6) + "\n"
    return s

def wort(x, y, w, h, text, font, klick, id=None, lid=None, grund=None, farbe=None, extra=''):
    """Taste mit einem Wort in der Mitte."""
    kind = "- label:\n" + (f"    id: {lid}\n" if lid else '') + f"    align: CENTER\n    y: {-round(GROESSE[font] * 0.02)}\n    text_font: {font}\n    text: \"{text}\"\n"
    return taste(x, y, w, h, klick, [kind], id, grund, farbe, extra)

def balken(x, y, w, h, farbe, id=None, extra=''):
    """Rechteck."""
    return ("- obj:\n" + (f"    id: {id}\n" if id else '') + f"    x: {x}\n    y: {y}\n    width: {w}\n    height: {h}\n    radius: 0\n    border_width: 0\n    pad_all: 0\n"
            f"    bg_color: {farbe}\n    bg_opa: COVER\n    clickable: false\n    scrollbar_mode: \"off\"\n{extra}")

def geh(seite): return f"- lvgl.page.show: {seite}"
def lam(code): return "- lambda: |-\n" + ind(code, 4) + "\n"
def ids(muster, n): return ', '.join(f'id({muster.format(i)})' for i in range(n))

aus = []
P = aus.append
seiten = {}

# ---------- Gerät (Waveshare ESP32-S3-Touch-LCD-7)
P(r"""# Wohnzimmer-Display: Waveshare ESP32-S3-Touch-LCD-7 (800x480, GT911-Touch, CH422G)
# Design "Plakat": eine Farbe je Seite, riesige Schrift, Wörter statt Symbole; Tagesuhr, Küchen-Timer, Zettel, Vier gewinnt.
# Updates per WLAN aus dem ESPHome-Dashboard (http://__SERVER_IP__:6052), Notfall: USB an "UART1".
# Diese Datei wird erzeugt aus designs/7-plakat/generator.py (mit designs/design.py)
substitutions:
  name: wohnzimmer-display
  friendly_name: Wohnzimmer Display

esphome:
  name: ${name}
  friendly_name: ${friendly_name}
  min_version: 2026.10.0
  includes:
    - display_helpers.h
  on_boot:
    priority: -100
    then:
      - lambda: |-
          plakat::z_start(id(cv_zettel));
          plakat::v_start(id(brett));
          // Wischen: jede Bewegung über 60 Pixel zählt, auch eine langsame
          for (lv_indev_t *i = lv_indev_get_next(nullptr); i != nullptr; i = lv_indev_get_next(i)) { lv_indev_set_gesture_min_velocity(i, 0); lv_indev_set_gesture_min_distance(i, 60); }
          // Regler: Ziehen soll nicht als Wischen zur nächsten Seite zählen
          for (lv_obj_t *o : {id(l_wohn), id(l_ess), id(l_p1), id(mu_laut)}) lv_obj_remove_flag(o, LV_OBJ_FLAG_GESTURE_BUBBLE);
          id(neu) = true;

esp32:
  board: esp32-s3-devkitc-1
  flash_size: 16MB
  framework:
    type: esp-idf
    # bewusst festgelegt: ESPHome 2026.12 nimmt sonst ESP-IDF 6.1; damit ist dieses RGB-Display noch nicht getestet
    version: 5.5.6
    sdkconfig_options:
      CONFIG_ESP32S3_DATA_CACHE_64KB: "y"
      CONFIG_ESP32S3_DATA_CACHE_LINE_64B: "y"   # schnellerer PSRAM-Zugriff für das RGB-Display
      CONFIG_SPIRAM_FETCH_INSTRUCTIONS: "y"
      CONFIG_SPIRAM_RODATA: "y"
      CONFIG_ESP_TASK_WDT_TIMEOUT_S: "30"       # der Aufbau aller Seiten beim Start dauert mehrere Sekunden

psram:
  mode: octal
  speed: 80MHz

logger:
  hardware_uart: UART0   # Buchse "UART1" am Display (USB-Seriell-Chip) -> Improv/WLAN-Eingabe dort

api:
  encryption:
    key: !secret api_key
  actions:
    # gibt es in jedem Design; hier öffnet sie die Seite Strom
    - action: phase_oeffnen
      variables:
        phase: int
        woche: bool
      then:
        - lvgl.page.show: energie
    # Meldefenster über allen Seiten (bis zum Antippen); leerer Titel = schließen. Schaltet den Bildschirm nachts nicht ein.
    - action: meldung
      variables:
        titel: string
        nachricht: string
      then:
        - lambda: |-
            if (!titel.empty()) {
              lv_label_set_text(id(lbl_meld_titel), plakat::gross(titel).c_str());
              lv_label_set_text(id(lbl_meld_text), nachricht.c_str());
            }
            plakat::zeigen(id(box_meldung), !titel.empty());

ota:
  - platform: esphome
    encryption: {}    # nutzt den api-Schlüssel

# Kein WLAN-Passwort in dieser Datei: es wurde beim ersten Aufspielen per Improv eingegeben
# und ist auf dem Gerät gespeichert. Notfalls öffnet das Display einen eigenen Hotspot.
wifi:
  id: wlan
  ap:
    ssid: "Wohnzimmer-Display"
    password: !secret ap_password

captive_portal:
improv_serial:
debug:
  update_interval: 120s

http_request:
  verify_ssl: false
  timeout: 8s
  watchdog_timeout: 20s   # ein hängender Download darf das Display nicht neu starten

image:
  - platform: online_image   # Cover der Musik (Adresse kommt aus Home Assistant)
    id: cover
    url: http://__SERVER_IP__:8123/
    format: AUTO
    type: RGB565
    resize: 240x240
    on_download_finished:
      - lambda: |-
          lv_image_set_src(id(img_cover), (const void *) nullptr);
          lv_image_set_src(id(img_cover), (const void *) id(cover)->get_lv_image_dsc());
          plakat::zeigen(id(img_cover), true);
    on_error:
      - lambda: plakat::zeigen(id(img_cover), false);

i2c:
  sda: GPIO8
  scl: GPIO9
  scan: false

ch422g:
  - id: ch422g_hub

display:
  - platform: mipi_rgb
    model: ESP32-S3-TOUCH-LCD-7-800X480
    id: main_display
    update_interval: never
    auto_clear_enabled: false
    # Hintergrundbeleuchtung (CH422G EXIO2) wird unten als eigener Schalter gesteuert
    enable_pin:
      - ch422g: ch422g_hub
        number: 6

touchscreen:
  - platform: gt911
    id: touch
    interrupt_pin: GPIO4
    reset_pin:
      ch422g: ch422g_hub
      number: 1
    # Bildschirm aus (Nacht) -> Antippen schaltet ihn wieder ein, ohne etwas auszulösen
    on_release:
      - if:
          condition:
            switch.is_off: backlight
          then:
            - switch.turn_on: backlight

globals:
  - id: seite         # Nummer der sichtbaren Seite (Reihenfolge SEITEN im Generator)
    type: int
    initial_value: "0"
  - id: neu           # neue Werte da: Seite auffrischen
    type: bool
    initial_value: "true"
  - id: klima_soll
    type: int
    initial_value: "20"
  - id: timer_min     # eingestellte Minuten des Küchen-Timers
    type: int
    initial_value: "10"

switch:
  # Hintergrundbeleuchtung: nur an/aus möglich (die Platine kann nicht dimmen)
  - platform: gpio
    id: backlight
    name: Bildschirm
    icon: mdi:monitor
    pin:
      ch422g: ch422g_hub
      number: 2
    restore_mode: ALWAYS_ON
    on_turn_off:
      - lvgl.pause:
    on_turn_on:
      - lvgl.resume:
      - lambda: |-
          if (lv_display_get_default() != nullptr) lv_display_trigger_activity(nullptr);
      - lvgl.widget.redraw:
  # Nachtmodus: 22-6 Uhr geht der Bildschirm nach 30 s ohne Berührung aus
  - platform: template
    id: nachtmodus
    name: Nachtmodus
    icon: mdi:weather-night
    optimistic: true
    restore_mode: RESTORE_DEFAULT_ON
    on_turn_on:
      - lambda: id(neu) = true;
    on_turn_off:
      - lambda: id(neu) = true;
  # Abends abdunkeln: 20-7 Uhr legt sich nach 20 s ohne Berührung ein dunkler Schleier über das Bild; Antippen macht wieder hell
  - platform: template
    id: abdunkeln
    name: Abends abdunkeln
    icon: mdi:brightness-4
    optimistic: true
    restore_mode: RESTORE_DEFAULT_ON
    on_turn_on:
      - lambda: id(neu) = true;
    on_turn_off:
      - lambda: id(neu) = true;

interval:
  - interval: 500ms
    then:
      - lambda: |-
          auto t = id(ha_time).now();
          bool dunkel = id(abdunkeln).state && t.is_valid() && (t.hour >= 20 || t.hour < 7) &&
                        lv_display_get_inactive_time(nullptr) > 20000;
          plakat::zeigen(id(schleier), dunkel);
          plakat::z_sichern(false);   // Zettel 4 s nach dem letzten Strich speichern
          // Vier gewinnt: das Haus ist am Zug
          auto &v = plakat::vier();
          if (v.haus_ab && millis() >= v.haus_ab) { v.haus_ab = 0; plakat::v_setzen(plakat::v_zug_haus()); }
      - if:
          condition:
            lambda: return id(neu) || id(seite) == @timer@ || plakat::vier().neu || millis() % 8000 < 500;
          then:
            - lambda: id(neu) = false;
            - script.execute: zeigen
  - interval: 2s
    then:
      # ohne Berührung zurück zu "Heute": nach 2 min, bei Timer, Zettel und Spiel nach 10 min, bei laufender Musik gar nicht
      - if:
          condition:
            lambda: |-
              int s = id(seite);
              if (s == 0 || (s == @musik@ && id(m_status).state == "playing")) return false;
              return lv_display_get_inactive_time(nullptr) > (s == @timer@ || s == @zettel@ || s == @spiel@ ? 600000 : 120000);
          then:
            - lvgl.page.show: home
      - if:
          condition:
            lambda: |-
              if (!id(nachtmodus).state || !id(backlight).state) return false;
              if (disp::rauch_aktiv(id(rauch).state)) return false;  // Rauchalarm: an lassen
              auto t = id(ha_time).now();
              if (!t.is_valid() || !(t.hour >= 22 || t.hour < 6)) return false;
              return lv_display_get_inactive_time(nullptr) > 30000;
          then:
            - switch.turn_off: backlight
  - interval: 30s
    then:
      - lambda: |-
          int s = millis() / 1000;
          std::string ip = "--";
          for (auto &a : id(wlan).get_ip_addresses()) if (a.is_set() && a.is_ip4()) { char b[network::IP_ADDRESS_BUFFER_SIZE]; ip = a.str_to(b); break; }
          plakat::text(id(lbl_info), str_sprintf("WLAN %s dBm · %s\nLäuft seit %d T %d h · Server-RAM %.0f %%", std::isnan(id(wlan_signal).state) ? "--" : to_string((int) id(wlan_signal).state).c_str(),
                                                 ip.c_str(), s / 86400, (s / 3600) % 24, id(srv_ram).state));

time:
  - platform: homeassistant
    id: ha_time
    timezone: Europe/Berlin
    on_time_sync:
      - lambda: id(neu) = true;
    on_time:
      - seconds: 0
        then:
          - lambda: id(neu) = true;
      # morgens Bildschirm wieder an
      - seconds: 0
        minutes: 0
        hours: 6
        then:
          - switch.turn_on: backlight

""".replace('@timer@', str(NR['timer'])).replace('@musik@', str(NR['musik'])).replace('@zettel@', str(NR['zettel'])).replace('@spiel@', str(NR['spiel'])))

# ---------- Schriften: Anton (Plakatschrift) für alles Große, Archivo für kleine Texte
ZIFFERN = "0123456789,.:-–°%W€k +"
P("font:\n")
for fid, datei, voll in (('font_a22', 'Anton', True), ('font_a30', 'Anton', True), ('font_l', 'Anton', True), ('font_a56', 'Anton', True), ('font_a74', 'Anton', True),
                         ('font_a92', 'Anton', False), ('font_a190', 'Anton', False), ('font_a290', 'Anton', False), ('font_s', 'Archivo@500', True), ('font_m', 'Archivo@600', True)):
    P(f"  - file: \"gfonts://{datei}\"\n    id: {fid}\n    size: {GROESSE[fid]}\n    bpp: 4\n" + ("    glyphsets: [GF_Latin_Core]\n" + ('    glyphs: ["²"]\n' if fid == 'font_s' else '') if voll else f"    glyphs: \"{ZIFFERN}\"\n"))

# ---------- Werte aus Home Assistant; jeder neue Wert frischt die sichtbare Seite auf (gesammelt, höchstens 2x je Sekunde)
NEU = "    on_value:\n      - lambda: id(neu) = true;\n"
S = ["""
sensor:
  - platform: wifi_signal
    id: wlan_signal
    name: WLAN-Signal
    update_interval: 60s
  # Diagnose: Speicher und Auslastung (zeigt, ob das Display an seine Grenzen kommt)
  - platform: debug
    free:
      name: Freier Speicher intern
      entity_category: diagnostic
    block:
      name: Größter freier Block
      entity_category: diagnostic
    psram:
      name: Freier PSRAM
      entity_category: diagnostic
    loop_time:
      name: Längste Schleife
      entity_category: diagnostic
  # Diagnose: Laufzeit seit dem letzten Start (springt bei Neustart auf 0)
  - platform: uptime
    name: Laufzeit
    update_interval: 60s
"""]
def zahl(id, entity, attr=None):
    S.append(f"  - platform: homeassistant\n    id: {id}\n    entity_id: {entity}\n" + (f"    attribute: {attr}\n" if attr else '') + NEU)
for r, _, ent in RAEUME: zahl(f't_{r}', ent)
for id, ent, attr in (('w_temp', 'weather.forecast_home', 'temperature'), ('w_feuchte', 'weather.forecast_home', 'humidity'), ('w_wind', 'weather.forecast_home', 'wind_speed'),
                      ('sonne_hoehe', 'sun.sun', 'elevation'), ('netz', 'sensor.netzleistung_gesamt', None), ('solar', 'sensor.balkonkraftwerk_leistung', None),
                      ('solar_heute', 'sensor.balkonkraftwerk_heute', None), ('bezug_heute', 'sensor.netzbezug_heute', None), ('kosten_heute', 'sensor.stromkosten_heute', None),
                      ('kosten_gestern', 'sensor.stromkosten_heute', 'gestern'), ('srv_ram', 'sensor.server_ram_auslastung', None), ('m_vol', 'sensor.display_musik', 'lautstaerke')): zahl(id, ent, attr)
P(''.join(S))

T = ["\ntext_sensor:\n"]
def wert(id, entity, attr=None, extra=''):
    T.append(f"  - platform: homeassistant\n    id: {id}\n    entity_id: {entity}\n" + (f"    attribute: {attr}\n" if attr else '') + NEU + extra)
for id, ent, attr in (
        ('w_zustand', 'weather.forecast_home', None), ('w_tage', 'sensor.display_wetter', 'tage'), ('w_stunden', 'sensor.display_wetter', 'stunden'),
        ('s_auf', 'sun.sun', 'next_rising'), ('s_unter', 'sun.sun', 'next_setting'),
        ('k_liste', 'sensor.display_kalender', 'liste'), ('k_muell', 'sensor.display_kalender', 'muell'), ('k_geb', 'sensor.display_kalender', 'geburtstag'),
        ('e_heute', 'sensor.display_essen', None), ('e_morgen', 'sensor.display_essen', 'morgen'), ('e_woche', 'sensor.display_essen', 'w0'), ('e_liste', 'sensor.display_essen', 'w0_liste'),
        ('h_hinweise', 'sensor.display_haus', 'hinweise'), ('h_warnung', 'sensor.display_haus', 'warnung'), ('h_personen', 'sensor.display_haus', 'personen'),
        ('h_steckdose', 'sensor.display_haus', 'steckdose'), ('h_server', 'sensor.display_haus', 'server'), ('h_drucker', 'sensor.display_haus', 'drucker'),
        ('v_netz', 'sensor.display_verlauf_netz', 'werte'), ('g_a', 'sensor.display_phasen_jetzt', 'a'), ('g_b', 'sensor.display_phasen_jetzt', 'b'), ('g_c', 'sensor.display_phasen_jetzt', 'c'),
        ('li_daten', 'sensor.display_licht', 'daten'), ('li_person1', 'sensor.display_licht', 'person1'), ('li_led', 'sensor.display_licht', 'led'), ('li_stern', 'sensor.display_licht', 'stern'),
        ('li_ez', 'sensor.display_licht', 'esszimmer'), ('kl_daten', 'sensor.display_klimaanlage', 'daten'), ('wp_daten', 'sensor.display_waermepumpe', 'daten'),
        ('m_status', 'sensor.display_musik', None), ('m_player', 'sensor.display_musik', 'player'), ('m_name', 'sensor.display_musik', 'name'), ('m_titel', 'sensor.display_musik', 'titel'),
        ('m_kuenstler', 'sensor.display_musik', 'kuenstler'), ('m_playlists', 'sensor.display_musik', 'playlists'),
        ('sr_daten', 'sensor.display_saugroboter', 'daten'), ('sp_haupt', 'sensor.display_sprit', 'haupt'),
        ('ti_zustand', 'timer.kuechentimer', None), ('ti_ende', 'timer.kuechentimer', 'finishes_at'), ('ti_dauer', 'timer.kuechentimer', 'duration'),
        ('werbung', 'switch.adguard_home_schutz', None), ('ma_an', 'switch.music_assistant', None)): wert(id, ent, attr)
wert('m_bild', 'sensor.display_musik', 'bild', """      - if:
          condition:
            lambda: return x.empty() || x == "unknown" || x.rfind("http", 0) != 0;
          then:
            - lambda: plakat::zeigen(id(img_cover), false);
          else:
            - online_image.set_url:
                id: cover
                url: !lambda return x;
""")
# Rauchalarm: roter Vollbild-Alarm, Bildschirm einschalten (auch nachts)
wert('rauch', 'sensor.display_rauchalarm', extra="""      - if:
          condition:
            lambda: return disp::rauch_aktiv(x);
          then:
            - switch.turn_on: backlight
      - lambda: disp::rauchalarm(x, id(font_a74)->get_lv_font(), id(font_m)->get_lv_font());
""")
T.append("""  - platform: debug
    reset_reason:
      name: Neustart-Grund
""")

# ---------- Seiten. je Seite: Elemente und ein Skript (C++), das sie füllt
SKRIPT = {}
def seite(name, elemente, skript='', oeffnen=''): seiten[name] = (elemente, oeffnen); SKRIPT[name] = skript

# ----- Heute: links die Tagesuhr, rechts vier Schlagzeilen und die Mitteilungen
E = [f"- canvas:\n    id: cv_uhr\n    x: 6\n    y: 6\n    width: {RING}\n    height: {RING}\n",
     txt(82, 152, '--:--', 'font_a92', 'h_uhr', w=260, align='CENTER'), txt(82, 242, '', 'font_a30', 'h_tag', w=260, align='CENTER'), txt(112, 277, '', 'font_s', 'h_datum', w=200, align='CENTER'),
     # Zettel da / Timer läuft: Zettel und Fähnchen in den Ecken neben der Uhr
     wort(0, 384, 92, 38, 'ZETTEL', 'font_a22', geh('zettel'), 'h_zettel', grund=ZETTEL, farbe=TINTE),
     wort(338, 384, 90, 38, '', 'font_a22', geh('timer'), 'h_timer', 'h_timer_l', grund=ROT, farbe=PAPIER)]
for i, ziel in enumerate(('wetter', 'essen', 'kalender', 'kalender')):
    y = 14 + i * 71
    E.append(taste(436, y - 6, 364, 70, geh(ziel), [txt(8, 7, '', 'font_a30', f'h{i}_t', w=342), txt(8, 41, '', 'font_s', f'h{i}_u', w=342)]))
    if i: E.append(balken(444, y - 9, 342, 3, TINTE, f'h_linie{i}'))
E.append(balken(436, 300, 364, 126, ROT, 'h_kasten'))
for i in range(2):
    y = 303 + i * 60
    E += [taste(436, y, 304, 60, geh('hinweise'), [txt(12, 9, '', 'font_a22', f'hm{i}_t', w=286), txt(12, 35, '', 'font_s', f'hm{i}_u', w=286)], f'hm{i}', farbe=PAPIER),
          wort(740, y, 60, 60, 'WEG', 'font_a22', lam(f"id(weg_text) = id(weg_liste)[{i}];") + "- script.execute: hinweis_weg\n", f'hm{i}_x', farbe=PAPIER)]
E.append(taste(436, 300, 364, 126, geh('energie'), [txt(8, 14, '', 'font_a56', 'h_strom', w=350), txt(8, 82, '', 'font_s', 'h_strom_u', w=350)], 'h_stromkasten'))
seite('home', E, r"""
auto t = id(ha_time).now();
static const char *const TAGE[] = {"SONNTAG", "MONTAG", "DIENSTAG", "MITTWOCH", "DONNERSTAG", "FREITAG", "SAMSTAG"};
static const char *const MONATE[] = {"Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"};
plakat::text(id(h_uhr), t.is_valid() ? t.strftime("%H:%M") : std::string("--:--"));
plakat::text(id(h_tag), t.is_valid() ? TAGE[t.day_of_week - 1] : "");
plakat::text(id(h_datum), t.is_valid() ? str_sprintf("%d. %s", t.day_of_month, MONATE[t.month - 1]) : std::string(""));
// nach Sonnenuntergang schwarzes Papier
bool nacht = std::isnan(id(sonne_hoehe).state) ? t.is_valid() && (t.hour >= 20 || t.hour < 7) : id(sonne_hoehe).state < -3;
static int war = -1;
if ((int) nacht != war) {
  war = nacht;
  uint32_t grund = nacht ? plakat::TINTE : plakat::PAPIER, tinte = nacht ? plakat::PAPIER : plakat::TINTE;
  plakat::flaeche(id(home)->obj, grund);
  for (lv_obj_t *l : {@TEXTE@}) plakat::schrift(l, tinte);
  for (lv_obj_t *l : {id(h_linie1), id(h_linie2), id(h_linie3)}) plakat::flaeche(l, tinte);
  id(nav_farbe) = tinte;
  plakat::nav({@NAV@}, 0, tinte);
}
// Tagesuhr: neu zeichnen, wenn sich etwas geändert hat, höchstens alle 20 s
plakat::Tag d;
d.nacht = nacht;
d.jetzt = t.is_valid() ? t.hour + t.minute / 60.0f : NAN;
d.auf = plakat::stunde(plakat::iso(id(s_auf).state));
d.unter = plakat::stunde(plakat::iso(id(s_unter).state));
for (auto &x : disp::teile(id(w_stunden).state, '|')) {
  auto f = disp::teile(x, ';');
  if (f.size() >= 4) d.regen.push_back({strtof(f[0].c_str(), nullptr), strtof(f[3].c_str(), nullptr)});
}
auto termine = id(k_liste).state.empty() ? std::vector<std::string>{} : disp::teile(id(k_liste).state, '|');
for (auto &x : termine) {
  auto f = disp::teile(x, ';');
  if (f.size() >= 3 && f[0] == "Heute" && f[1].size() >= 5) d.termine.push_back(atoi(f[1].c_str()) + atoi(f[1].c_str() + 3) / 60.0f);
}
bool laeuft = id(ti_zustand).state == "active";
time_t ende = laeuft ? plakat::iso(id(ti_ende).state) : 0;
if (ende > t.timestamp && t.is_valid()) d.timer = plakat::stunde(ende);
static uint32_t gemalt = 0, gemalt_zahl = 0;
static std::string spur;
std::string jetzt_spur = str_sprintf("%d %d %.1f %.1f %zu %zu %.2f ", nacht, t.is_valid() ? t.hour * 60 + t.minute : -1, d.auf, d.unter, d.termine.size(), id(v_netz).state.size(), d.timer) + id(w_stunden).state;
if (jetzt_spur != spur && (gemalt == 0 || millis() - gemalt > (gemalt_zahl < 12 ? 2000 : 20000))) {
  spur = jetzt_spur;
  gemalt = millis() | 1;
  gemalt_zahl++;   // am Anfang trudeln die Werte einzeln ein: öfter zeichnen
  d.strom = disp::liste(id(v_netz).state);
  plakat::tagesuhr(id(cv_uhr), @RING@, id(font_a22)->get_lv_font(), d);
}
// Schlagzeilen
auto tage = disp::teile(id(w_tage).state, '|');
auto w0 = disp::teile(tage[0], ';');
plakat::text(id(h0_t), std::isnan(id(w_temp).state) ? std::string("WETTER --") : plakat::gross(str_sprintf("%.0f° ", id(w_temp).state) + disp::wetter_text(id(w_zustand).state)));
plakat::text(id(h0_u), w0.size() >= 5 ? "heute " + w0[3] + "° bis " + w0[2] + "°" + (strtof(w0[4].c_str(), nullptr) >= 0.1f ? ", " + disp::komma(w0[4]) + " mm Regen" : std::string(", trocken")) : std::string(""));
bool plan = !id(e_heute).state.empty() && id(e_heute).state != "unknown" && id(e_heute).state != "unavailable";
plakat::text(id(h1_t), plan ? plakat::gross(id(e_heute).state) : std::string("KEIN ESSEN GEPLANT"));
plakat::text(id(h1_u), id(e_morgen).state.empty() ? std::string("gibt es heute") : "heute, morgen " + id(e_morgen).state);
// zwei nächste Termine: Müll am Vorabend zuerst, laufende mehrtägige Termine gar nicht
std::vector<std::pair<std::string, std::string>> zeilen;
for (int runde = 0; runde < 2; runde++)
  for (auto &x : termine) {
    auto f = disp::teile(x, ';');
    if (f.size() < 4 || f[2].empty() || f[0].rfind("bis ", 0) == 0 || f[0].rfind("Heute –", 0) == 0) continue;
    bool muell = f[0] == "Morgen" && f[3] == "m";
    if (muell != (runde == 0)) continue;
    zeilen.push_back({plakat::gross(f[2]), muell ? std::string("morgen, heute rausstellen") : f[0] + (f[1].empty() ? std::string("") : ", " + f[1] + " Uhr")});
  }
lv_obj_t *zt[] = {id(h2_t), id(h3_t)}, *zu[] = {id(h2_u), id(h3_u)};
for (int i = 0; i < 2; i++) {
  bool da = i < (int) zeilen.size();
  plakat::text(zt[i], da ? zeilen[i].first : i == 0 ? "KEINE TERMINE" : "");
  plakat::text(zu[i], da ? zeilen[i].second : i == 0 ? "in den nächsten Wochen" : "");
}
// Mitteilungen im roten Kasten, jede mit WEG; ohne Mitteilungen steht dort der Strom
auto h = id(h_hinweise).state.empty() ? std::vector<std::string>{} : disp::teile(id(h_hinweise).state, '|');
lv_obj_t *mo[] = {id(hm0), id(hm1)}, *mx[] = {id(hm0_x), id(hm1_x)}, *mt[] = {id(hm0_t), id(hm1_t)}, *mu[] = {id(hm0_u), id(hm1_u)};
id(weg_liste).assign(8, "");
for (size_t i = 0; i < h.size() && i < 8; i++) id(weg_liste)[i] = h[i];
for (int i = 0; i < 2; i++) {
  bool da = i < (int) h.size();
  plakat::zeigen(mo[i], da);
  plakat::zeigen(mx[i], da && h[i].rfind("RAUCH", 0) != 0);
  if (!da) continue;
  std::string kopf = h[i], rest;
  size_t p;
  if (h[i].rfind("Warnung: ", 0) == 0) { kopf = h[i].substr(9); rest = "Wetterwarnung"; }
  else if ((p = h[i].find(" meld")) != std::string::npos || (p = h[i].find(" (")) != std::string::npos || (p = h[i].find(": ")) != std::string::npos) { kopf = h[i].substr(0, p); rest = h[i].substr(p + (h[i][p] == ':' ? 2 : 1)); }
  if (i == 1 && h.size() > 2) rest = str_sprintf("und %d weitere", (int) h.size() - 2);
  plakat::text(mt[i], plakat::gross(kopf));
  plakat::text(mu[i], rest.empty() ? std::string("antippen für Details") : rest);
}
plakat::zeigen(id(h_kasten), !h.empty());
lv_obj_set_height(id(h_kasten), h.size() > 1 ? 126 : 66);
plakat::zeigen(id(h_stromkasten), h.empty());
float n = id(netz).state;
plakat::text(id(h_strom), std::isnan(n) ? std::string("-- W") : str_sprintf("%.0f W", fabsf(n)));
plakat::text(id(h_strom_u), std::string(n < 0 ? "gehen ins Netz" : "aus dem Netz") + (std::isnan(id(kosten_heute).state) ? std::string("") : disp::zahl(", heute %.2f €", id(kosten_heute).state)));
plakat::zeigen(id(h_zettel), plakat::zettel().b != nullptr && plakat::zettel().b->n > 0);
plakat::zeigen(id(h_timer), laeuft && ende > t.timestamp);
if (laeuft) { int s = std::max<long>(0, (long) (ende - t.timestamp)); plakat::text(id(h_timer_l), s >= 60 ? str_sprintf("%d MIN", (s + 59) / 60) : str_sprintf("%d S", s)); }
""".replace('@RING@', str(RING)).replace('@TEXTE@', ', '.join(f'id({i})' for i in ['h_uhr', 'h_tag', 'h_datum', 'h_strom', 'h_strom_u'] + [f'h{i}_{k}' for i in range(4) for k in 'tu'])))

# ----- Wetter: riesige Temperatur, fünf Tage, Regen-Säulen der nächsten 24 Stunden
E = [txt(16, 14, '--°', 'font_a290', 'w_gross'), txt(470, 18, '', 'font_a56', 'w_text', w=324), txt(472, 82, '', 'font_s', 'w_mehr', w=320)]
E.append(txt(16, 292, 'Die nächsten 24 Stunden, Säulen: Regen', 'font_s'))
for i in range(5):
    y = 122 + i * 33
    E += [txt(472, y, '', 'font_a22', f'wd{i}_t', w=74), txt(552, y, '', 'font_a22', f'wd{i}_g', w=100), txt(652, y + 1, '', 'font_s', f'wd{i}_x', w=142)]
for i in range(8):
    x = 16 + i * 97
    E += [balken(x, 398, 89, 6, PAPIER, f'ws{i}_b'), txt(x, 408, '', 'font_s', f'ws{i}_z', w=89), txt(x, 372, '', 'font_a22', f'ws{i}_g', w=89)]
seite('wetter', E, r"""
plakat::text(id(w_gross), std::isnan(id(w_temp).state) ? std::string("--°") : str_sprintf("%.0f°", id(w_temp).state));
plakat::text(id(w_text), plakat::gross(disp::wetter_text(id(w_zustand).state)));
plakat::text(id(w_mehr), std::isnan(id(w_wind).state) ? std::string("") : str_sprintf("Wind %.0f km/h, Luftfeuchte %.0f %%", id(w_wind).state, id(w_feuchte).state));
lv_obj_t *dt[] = {@wd{}_t@}, *dg[] = {@wd{}_g@}, *dx[] = {@wd{}_x@};
auto tage = disp::teile(id(w_tage).state, '|');
for (int i = 0; i < 5; i++) {
  auto f = i < (int) tage.size() ? disp::teile(tage[i], ';') : std::vector<std::string>{};
  bool ok = f.size() >= 5;
  plakat::text(dt[i], ok ? plakat::gross(f[0]) : std::string(""));
  plakat::text(dg[i], ok ? f[2] + "° / " + f[3] + "°" : std::string(""));
  plakat::text(dx[i], !ok ? std::string("") : strtof(f[4].c_str(), nullptr) >= 0.1f ? disp::komma(f[4]) + " mm" : std::string(disp::wetter_text(f[1])));
}
lv_obj_t *sb[] = {@ws{}_b@}, *sz[] = {@ws{}_z@}, *sg[] = {@ws{}_g@};
auto st = disp::teile(id(w_stunden).state, '|');
for (int i = 0; i < 8; i++) {
  auto f = i < (int) st.size() ? disp::teile(st[i], ';') : std::vector<std::string>{};
  bool ok = f.size() >= 4;
  float mm = ok ? strtof(f[3].c_str(), nullptr) : 0;
  int h = 4 + (int) std::min(48.0f, mm * 20);   // Säule = Regen in 3 Stunden
  lv_obj_set_y(sb[i], 400 - h);
  lv_obj_set_height(sb[i], h);
  lv_obj_set_y(sg[i], 400 - h - 32 - 4);
  plakat::text(sz[i], ok ? str_sprintf("%d Uhr", atoi(f[0].c_str())) : std::string(""));
  plakat::text(sg[i], ok ? f[2] + "°" : std::string(""));
}
""")

# ----- Strom: riesige Zahl, ein Streifen über die ganze Breite: wer braucht gerade wie viel, darunter 24 Stunden
E = [txt(16, 14, '--', 'font_a190', 'e_gross', w=560, h=290), txt(540, 18, '', 'font_a30', 'e_solar', w=256), txt(540, 64, '--', 'font_a74', 'e_kosten', w=256), txt(542, 144, '', 'font_s', 'e_kosten_u', w=256),
     txt(542, 170, '', 'font_s', 'e_solar2', w=256), txt(16, 292, 'Die letzten 24 Stunden', 'font_s')]
for i in range(6):
    E.append(balken(0, 206, 10, 74, TINTE, f'eb{i}', "    text_color: " + GELB + "\n    widgets:\n" + ind(txt(10, 14, '', 'font_a22', f'eb{i}_n', w=100) + txt(10, 44, '', 'font_s', f'eb{i}_w', w=100), 6).rstrip('\n') + "\n"))
E.append("- canvas:\n    id: cv_strom\n    x: 0\n    y: 318\n    width: 800\n    height: 104\n")
seite('energie', E, r"""
float n = id(netz).state, s = std::isnan(id(solar).state) ? 0 : fabsf(id(solar).state);
plakat::text(id(e_gross), std::isnan(n) ? std::string("--") : str_sprintf("%.0f", fabsf(n)));
plakat::text(id(e_kosten), std::isnan(id(kosten_heute).state) ? std::string("--") : disp::zahl("%.2f €", id(kosten_heute).state));
plakat::text(id(e_kosten_u), std::isnan(id(kosten_gestern).state) ? std::string("heute") : disp::zahl("heute, gestern %.2f €", id(kosten_gestern).state));
plakat::text(id(e_solar), std::string(n < 0 ? "WATT GEHEN INS NETZ" : "WATT AUS DEM NETZ"));
plakat::text(id(e_solar2), disp::zahl("Balkon %.0f W, heute %.1f kWh", s, std::isnan(id(solar_heute).state) ? 0.0f : id(solar_heute).state));
// Streifen: die größten Geräte aller Phasen, Übriges am Ende
std::vector<disp::Geraet> g;
disp::Geraet rest{"Rest", 0, {0.0f}};
for (auto *q : {id(g_a), id(g_b), id(g_c)})
  for (auto &x : disp::geraete(q->state)) {
    if (x.werte.empty() || !(x.werte[0] >= 1)) continue;
    if (x.name == "Übriges") rest.werte[0] += x.werte[0];
    else g.push_back(x);
  }
std::sort(g.begin(), g.end(), [](const disp::Geraet &a, const disp::Geraet &b) { return a.werte[0] > b.werte[0]; });
while (g.size() > 5) { rest.werte[0] += g.back().werte[0]; g.pop_back(); }
if (rest.werte[0] >= 1) g.push_back(rest);
float summe = 0;
for (auto &x : g) summe += x.werte[0];
lv_obj_t *b[] = {@eb{}@}, *bn[] = {@eb{}_n@}, *bw[] = {@eb{}_w@};
static const uint32_t STUFE[] = {0x141414, 0x3A3000, 0x5C4A00, 0x141414, 0x3A3000, 0x5C4A00};
float pos = 0;
for (int i = 0; i < 6; i++) {
  bool da = i < (int) g.size() && summe > 0;
  plakat::zeigen(b[i], da);
  if (!da) continue;
  int x1 = lroundf(pos / summe * 800);
  pos += g[i].werte[0];
  int x2 = lroundf(pos / summe * 800), w = std::max(3, x2 - x1 - (i + 1 < (int) g.size() ? 3 : 0));
  lv_obj_set_x(b[i], x1);
  lv_obj_set_width(b[i], w);
  plakat::flaeche(b[i], STUFE[i]);
  plakat::zeigen(bn[i], w > 60);
  plakat::zeigen(bw[i], w > 60);
  lv_obj_set_width(bn[i], std::max(10, w - 14));
  lv_obj_set_width(bw[i], std::max(10, w - 14));
  plakat::text(bn[i], plakat::gross(g[i].name));
  plakat::text(bw[i], str_sprintf("%.0f W", g[i].werte[0]));
}
static std::string alt;
if (id(v_netz).state != alt) {
  alt = id(v_netz).state;
  plakat::strombalken(id(cv_strom), 800, 104, disp::liste(alt), plakat::GELB);
}
""")

# ----- Wärme: fünf Säulen von 5 bis 27 °C, daneben Klimaanlage und Warmwasser
E = []
for i, (r, name, _) in enumerate(RAEUME):
    x = 16 + i * 108
    E += [balken(x, 200, 100, 222, PAPIER if r != 'aussen' else TINTE, f'kb{i}'),
          txt(x + 8, 200, '--', 'font_l', f'kb{i}_t', farbe=TINTE if r != 'aussen' else PAPIER), txt(x + 8, 398, name, 'font_s', f'kb{i}_n', farbe=TINTE if r != 'aussen' else PAPIER, w=92)]
E += [taste(566, 8, 234, 200, geh('klimaanlage'), [txt(10, 12, 'KLIMA PERSON1', 'font_a22'), txt(10, 46, '--', 'font_a92', 'k_soll'), txt(10, 142, '', 'font_s', 'k_text', w=218), txt(10, 166, 'antippen zum Einstellen', 'font_s', w=218)]),
      balken(576, 212, 208, 4, PAPIER),
      txt(576, 232, 'WARMWASSER', 'font_a22'), txt(576, 266, '--', 'font_a92', 'k_wasser'), txt(576, 362, '', 'font_s', 'k_wp', w=218), txt(576, 388, '', 'font_s', 'k_wp2', w=218)]
seite('klima', E, r"""
lv_obj_t *b[] = {@kb{}@}, *bt[] = {@kb{}_t@};
float t[] = {""" + ', '.join(f'id(t_{r}).state' for r, _, _ in RAEUME) + r"""};
for (int i = 0; i < 5; i++) {
  float v = std::isnan(t[i]) ? 12 : t[i];
  int h = 100 + (int) (std::max(0.0f, std::min(22.0f, v - 5)) / 22 * 310);
  lv_obj_set_y(b[i], 424 - h);
  lv_obj_set_height(b[i], h);
  lv_obj_set_y(bt[i], 424 - h + 12 - 13);
  plakat::text(bt[i], std::isnan(t[i]) ? std::string("--") : disp::zahl("%.1f°", t[i]));
}
auto f = disp::teile(id(kl_daten).state, ';');
bool ok = f.size() >= 9 && f[8] == "1";
const std::string m = ok ? f[0] : std::string("");
const char *tut = m == "cool" ? "kühlt" : m == "heat" ? "heizt" : m == "auto" ? "Automatik" : m == "dry" ? "entfeuchtet" : m == "fan_only" ? "lüftet" : ok ? "aus" : "nicht erreichbar";
plakat::text(id(k_soll), !ok ? std::string("--") : f[1] + "°");
plakat::text(id(k_text), std::string(tut) + (ok && !f[2].empty() ? ", Raum " + disp::komma(f[2]) + "°" : std::string("")));
auto w = disp::teile(id(wp_daten).state, ';');
bool wok = w.size() >= 16 && w[15] == "1";
plakat::text(id(k_wasser), wok ? str_sprintf("%.0f°", strtof(w[8].c_str(), nullptr)) : std::string("--"));
plakat::text(id(k_wp), !wok ? std::string("Wärmepumpe meldet nichts") : w[10] == "1" ? std::string("macht Warmwasser") : w[1] == "1" ? "Wärmepumpe: " + w[2] + " W" : std::string("Wärmepumpe steht"));
plakat::text(id(k_wp2), wok ? "Vorlauf " + disp::komma(w[4]) + "°" : std::string(""));
""")

# ----- Klimaanlage Person1: Solltemperatur zum Hoch- und Runterdrücken, Modus und Lüfter als Wörter
MODI = (('cool', 'KÜHLEN'), ('heat', 'HEIZEN'), ('auto', 'AUTO'), ('dry', 'TROCKNEN'), ('fan_only', 'LÜFTEN'))
LUEFTER = (('quiet', 'LEISE'), ('low', 'NIEDRIG'), ('medium', 'MITTEL'), ('high', 'HOCH'), ('turbo', 'TURBO'), ('auto', 'AUTO'))
def grad(d): return lam(f"id(klima_soll) = std::max(16, std::min(30, id(klima_soll) + ({d})));\nplakat::text(id(ka_soll), str_sprintf(\"%d°\", id(klima_soll)));") + \
    ha('climate.set_temperature', entity_id=KLIMA_ENT, temperature="!lambda 'return str_sprintf(\"%d\", id(klima_soll));'")
E = [txt(16, 14, '--°', 'font_a290', 'ka_soll'),
     taste(16, 300, 170, 116, grad(-1), [balken(55, 51, 60, 14, ROT)], grund=PAPIER), taste(194, 300, 170, 116, grad(1), [balken(55, 51, 60, 14, ROT), balken(78, 28, 14, 60, ROT)], grund=PAPIER),
     txt(436, 16, 'KLIMA PERSON1', 'font_l'), txt(438, 66, '', 'font_s', 'ka_text', w=350),
     wort(436, 96, 170, 58, 'AN', 'font_a30', ha('script.turn_on', entity_id='script.klimaanlage_ein_aus'), 'ka_an', 'ka_an_l'),
     wort(614, 96, 176, 58, 'AUTOMATIK', 'font_a30', ha('input_boolean.toggle', entity_id='input_boolean.klima_person1_automatik'), 'ka_auto')]
for i, (m, t) in enumerate(MODI):
    E.append(wort(436 + i % 3 * 119, 168 + i // 3 * 54, 116, 50, t, 'font_a22', ha('climate.set_hvac_mode', entity_id=KLIMA_ENT, hvac_mode=m), f'km{i}'))
for i, (m, t) in enumerate(LUEFTER):
    E.append(wort(436 + i % 3 * 119, 316 + i // 3 * 52, 116, 48, t, 'font_a22', ha('climate.set_fan_mode', entity_id=KLIMA_ENT, fan_mode=m), f'kf{i}'))
E.append(txt(438, 288, 'Lüfter', 'font_s'))
seite('klimaanlage', E, r"""
auto f = disp::teile(id(kl_daten).state, ';');
bool ok = f.size() >= 9 && f[8] == "1";
std::string m = ok ? f[0] : std::string("");
static const char *MODI[] = {"cool", "heat", "auto", "dry", "fan_only"}, *FAN[] = {"quiet", "low", "medium", "high", "turbo", "auto"};
bool an = false;
lv_obj_t *mb[] = {@km5@}, *fb[] = {@kf6@};
auto waehle = [](lv_obj_t *o, bool a) {   // gewählt = Papier mit roter Schrift, sonst nur ein Hauch
  plakat::flaeche(o, plakat::PAPIER);
  lv_obj_set_style_bg_opa(o, a ? LV_OPA_COVER : 38, 0);
  plakat::schrift(o, a ? plakat::ROT : plakat::PAPIER);
};
for (int i = 0; i < 5; i++) { bool a = m == MODI[i]; an |= a; waehle(mb[i], a); }
for (int i = 0; i < 6; i++) waehle(fb[i], ok && f[3] == FAN[i]);
if (ok && atoi(f[1].c_str()) > 0 && lv_display_get_inactive_time(nullptr) > 1500) id(klima_soll) = atoi(f[1].c_str());
plakat::text(id(ka_soll), ok ? str_sprintf("%d°", id(klima_soll)) : std::string("--"));
plakat::text(id(ka_text), !ok ? std::string("nicht erreichbar") : (f[2].empty() ? std::string("") : "im Raum " + disp::komma(f[2]) + "°") + (f.size() >= 11 ? ", " + f[10] : std::string("")));
plakat::text(id(ka_an_l), an ? "AUSSCHALTEN" : "EINSCHALTEN");
waehle(id(ka_an), false);
waehle(id(ka_auto), f.size() >= 10 && f[9] == "1");
""")

# ----- Licht: jede Lampe ein Streifen von oben bis unten; wie voll er ist, so hell ist sie (ziehen oder antippen)
LAMPEN = [('wohn', 'WOHN-', 'ZIMMER'), ('ess', 'ESS-', 'ZIMMER'), ('p1', 'PERSON1', 'LICHT'), ('stern', '', 'STERN'), ('led', 'PERSON1', 'LED')]
HELL = "!lambda 'return str_sprintf(\"%.0f\", x);'"
ZIEHEN = {   # Aktion beim Loslassen (x = Prozent)
    'wohn': (ha('script.lampensignal_beenden', szene='aus'), ha('script.wohnzimmerlampe_helligkeit', prozent=HELL)),
    'ess': (ha('light.turn_off', entity_id='light.esszimmerlampe'), ha('light.turn_on', entity_id='light.esszimmerlampe', brightness_pct=HELL)),
    'p1': (ha('light.turn_off', entity_id='light.wohnzimmer'), ha('light.turn_on', entity_id='light.wohnzimmer', brightness_pct=HELL))}
E = []
for i, (k, name1, name2) in enumerate(LAMPEN):
    x = i * 134
    if k in ZIEHEN:
        null, voll = ZIEHEN[k]
        E.append(f"""- slider:
    id: l_{k}
    x: {x}
    y: 0
    width: 130
    height: 426
    min_value: 0
    max_value: 100
    value: 0
    radius: 0
    border_width: 0
    pad_all: 0
    bg_color: 0x2A2A2A
    bg_opa: COVER
    indicator:
      radius: 0
      bg_color: 0xFFD75E
      bg_opa: COVER
    knob:
      bg_opa: TRANSP
      border_width: 0
      shadow_width: 0
      pad_all: 0
    on_value:
      - lambda: 'plakat::text(id(l_{k}_t), x < 6 ? std::string("AUS") : str_sprintf("%d%%", (int) x));'
    on_release:
      - if:
          condition:
            lambda: return x < 6;
          then:
{ind(null.rstrip(chr(10)), 12)}
          else:
{ind(voll.rstrip(chr(10)), 12)}
      - lambda: id(licht_ruhe) = millis() | 1;
""")
    else:
        E.append(taste(x, 0, 130, 426, ha('script.weihnachtsstern_umschalten' if k == 'stern' else 'script.led_schreibtisch_umschalten') + lam("id(licht_ruhe) = millis() | 1;"), id=f'l_{k}', grund='0x2A2A2A'))
    E += [txt(x + 10, 16, '', 'font_l', f'l_{k}_t', extra="    clickable: false\n"), txt(x + 10, 346, name1, 'font_a30', f'l_{k}_n', extra="    clickable: false\n"), txt(x + 10, 382, name2, 'font_a30', f'l_{k}_m', extra="    clickable: false\n")]
E.append(taste(674, 0, 126, 426, ha('script.wohnbereich_alles_aus') + lam("id(licht_ruhe) = 0;"),
               [txt(10, 208, 'ALLES\\nAUS', 'font_l', extra="    text_line_space: -14\n"), txt(10, 16, 'Lampen,\\nStern und\\nMusik', 'font_s')], grund=ROT, farbe=PAPIER))
seite('licht', E, r"""
if (id(licht_ruhe) && millis() - id(licht_ruhe) < 3000) return;   // gerade verstellt: erst auf die Lampe warten
auto stand = [](const std::string &s, int nr) { auto f = disp::teile(s, ';'); return f.size() > 1 && f[0] == "on" ? std::max(1, atoi(f[1].c_str())) : f[0] == "on" ? 100 : f[0] == "off" ? 0 : -1; };
int p[] = {stand(id(li_daten).state, 1), stand(id(li_ez).state, 1), stand(id(li_person1).state, 1),
           disp::teile(id(li_stern).state, ';')[0] == "on" ? 100 : disp::teile(id(li_stern).state, ';')[0] == "off" ? 0 : -1, id(li_led).state == "on" ? 100 : id(li_led).state == "off" ? 0 : -1};
lv_obj_t *o[] = {id(l_wohn), id(l_ess), id(l_p1), id(l_stern), id(l_led)};
lv_obj_t *t[] = {id(l_wohn_t), id(l_ess_t), id(l_p1_t), id(l_stern_t), id(l_led_t)}, *n[] = {id(l_wohn_n), id(l_ess_n), id(l_p1_n), id(l_stern_n), id(l_led_n)}, *n2[] = {id(l_wohn_m), id(l_ess_m), id(l_p1_m), id(l_stern_m), id(l_led_m)};
static const uint32_t FARBE[] = {0xFFD75E, 0xFFD75E, 0xFFD75E, 0xFFE9A8, 0x4F7DFF};
for (int i = 0; i < 5; i++) {
  if (i < 3) { if (!lv_obj_has_state(o[i], LV_STATE_PRESSED)) lv_slider_set_value(o[i], std::max(0, p[i]), LV_ANIM_OFF); }
  else plakat::flaeche(o[i], p[i] > 0 ? FARBE[i] : 0x2A2A2A);
  if (i < 3 && lv_obj_has_state(o[i], LV_STATE_PRESSED)) continue;   // wird gerade gezogen
  plakat::text(t[i], p[i] < 0 ? std::string("WEG") : p[i] == 0 ? std::string("AUS") : i < 3 ? str_sprintf("%d%%", p[i]) : std::string("AN"));
  // Schrift dunkel, wo der Streifen leuchtet
  plakat::schrift(t[i], p[i] > 92 ? plakat::TINTE : p[i] < 0 ? 0x7A7A7A : plakat::PAPIER);
  plakat::schrift(n[i], p[i] >= 16 ? plakat::TINTE : plakat::PAPIER);
  plakat::schrift(n2[i], p[i] >= 8 ? plakat::TINTE : plakat::PAPIER);
}
""")

# ----- Essen
E = [txt(16, 18, 'HEUTE GIBT ES', 'font_a22'), txt(16, 58, '', 'font_a74', 'g_heute', w=486, h=330, wrap=True, extra="    text_line_space: -30\n"),
     wort(16, 366, 150, 52, 'TIMER', 'font_a30', geh('timer'), grund=PAPIER, farbe=GRUEN),
     wort(176, 366, 316, 52, 'LISTE ANS HANDY', 'font_a30', ha('script.essen_liste_senden', woche='"0"') + lam('lv_label_set_text(id(g_handy), "GESCHICKT");'), lid='g_handy', grund=PAPIER, farbe=GRUEN)]
for i in range(7):
    y = 24 + i * 56
    E += [txt(522, y, '', 'font_a22', f'g{i}_t', w=44), txt(570, y + 2, '', 'font_s', f'g{i}_n', w=224, h=44, wrap=True)]
seite('essen', E, r"""
bool plan = !id(e_heute).state.empty() && id(e_heute).state != "unknown" && id(e_heute).state != "unavailable";
plakat::passend(id(g_heute), plan ? plakat::gross(id(e_heute).state) : std::string("NOCH NICHTS GEPLANT"), 58, 486, 296, {{74, id(font_a74)->get_lv_font()}, {56, id(font_a56)->get_lv_font()}, {42, id(font_l)->get_lv_font()}});
lv_obj_t *t[] = {@g{}_t@}, *n[] = {@g{}_n@};
auto w = disp::teile(id(e_woche).state, '|');
bool vorbei = true;
for (int i = 0; i < 7; i++) {
  auto f = i < (int) w.size() ? disp::teile(w[i], ';') : std::vector<std::string>{};
  bool ok = f.size() >= 5, heute = ok && f[4] == "heute";
  if (heute) vorbei = false;
  plakat::text(t[i], ok ? plakat::gross(f[0].substr(0, 2)) : std::string(""));
  plakat::text(n[i], ok ? (f[1].empty() ? std::string("–") : f[1]) : std::string(""));
  for (auto *l : {t[i], n[i]}) { lv_obj_set_style_text_opa(l, vorbei ? 120 : LV_OPA_COVER, 0); plakat::schrift(l, heute ? plakat::GELB : plakat::PAPIER); }
}
""", oeffnen=lam('lv_label_set_text(id(g_handy), "LISTE ANS HANDY");'))

# ----- Musik: Titel als Plakat; läuft nichts, stehen dort die Playlists
E = [txt(16, 18, '', 'font_a22', 'mu_kopf', w=520), txt(16, 60, '', 'font_a74', 'mu_titel', w=520, h=230, wrap=True, extra="    text_line_space: -30\n"), txt(18, 262, '', 'font_m', 'mu_wer', w=510),
     "- image:\n    id: img_cover\n    x: 552\n    y: 16\n    hidden: true\n    src: cover\n"]
for i in range(8):
    E.append(taste(8 + i % 2 * 396, 48 + i // 2 * 62, 388, 60, ha('music_assistant.play_media', entity_id=SPIELER,
        media_id=f"!lambda 'auto p = disp::teile(id(m_playlists).state, (char) 124); return {i} < (int) p.size() ? disp::teile(p[{i}], (char) 59).back() : std::string(\"\");'", media_type='playlist', enqueue='replace'),
        [txt(8, 12, '', 'font_l', f'mu_p{i}_n', w=372)], f'mu_p{i}'))
E += [wort(8, 304, 176, 58, 'ZURÜCK', 'font_l', ha('media_player.media_previous_track', entity_id=SPIELER)),
      wort(192, 304, 168, 58, 'PAUSE', 'font_l', ha('media_player.media_play_pause', entity_id=SPIELER), lid='mu_pause', grund=TINTE, farbe=ROSA),
      wort(368, 304, 168, 58, 'WEITER', 'font_l', ha('media_player.media_next_track', entity_id=SPIELER)),
      f"""- slider:
    id: mu_laut
    x: 0
    y: 374
    width: 800
    height: 50
    min_value: 0
    max_value: 100
    value: 0
    radius: 0
    border_width: 0
    pad_all: 0
    bg_color: 0xE56BA4
    bg_opa: COVER
    indicator:
      radius: 0
      bg_color: {TINTE}
      bg_opa: COVER
    knob:
      bg_opa: TRANSP
      border_width: 0
      shadow_width: 0
      pad_all: 0
    on_value:
      - lambda: 'plakat::text(id(mu_laut_t), str_sprintf("LAUTSTÄRKE %d", (int) x));'
    on_release:
""" + ind(ha('media_player.volume_set', entity_id=SPIELER, volume_level="!lambda 'return str_sprintf(\"%.2f\", x / 100.0f);'").rstrip('\n'), 6) + "\n",
      txt(14, 388, '', 'font_a22', 'mu_laut_t', w=300, farbe=ROSA, extra="    clickable: false\n")]
seite('musik', E, r"""
const std::string &st = id(m_status).state;
bool aktiv = (st == "playing" || st == "paused" || st == "buffering") && !id(m_titel).state.empty();
plakat::text(id(mu_kopf), plakat::gross(st == "aus" ? std::string("Musik-Server ist aus") : id(m_name).state + (st == "playing" ? " spielt" : st == "paused" ? " macht Pause" : aktiv ? "" : " – Playlist antippen")));
plakat::passend(id(mu_titel), aktiv ? plakat::gross(id(m_titel).state) : std::string(""), 60, 520, 190, {{74, id(font_a74)->get_lv_font()}, {56, id(font_a56)->get_lv_font()}, {42, id(font_l)->get_lv_font()}});
plakat::text(id(mu_wer), aktiv ? id(m_kuenstler).state : std::string(""));
plakat::text(id(mu_pause), st == "playing" ? "PAUSE" : "SPIELEN");
lv_obj_t *p[] = {@mu_p{}@}, *pn[] = {@mu_p{}_n@};
auto l = id(m_playlists).state.empty() ? std::vector<std::string>{} : disp::teile(id(m_playlists).state, '|');
for (int i = 0; i < 8; i++) {
  bool da = !aktiv && st != "aus" && i < (int) l.size();
  plakat::zeigen(p[i], da);
  if (da) plakat::text(pn[i], plakat::gross(disp::teile(l[i], ';')[0]));
}
if (!aktiv) plakat::zeigen(id(img_cover), false);
if (!std::isnan(id(m_vol).state) && !lv_obj_has_state(id(mu_laut), LV_STATE_PRESSED)) lv_slider_set_value(id(mu_laut), (int) id(m_vol).state, LV_ANIM_OFF);
if (!lv_obj_has_state(id(mu_laut), LV_STATE_PRESSED)) plakat::text(id(mu_laut_t), std::isnan(id(m_vol).state) ? std::string("LAUTSTÄRKE") : str_sprintf("LAUTSTÄRKE %.0f", id(m_vol).state));
""")

# ----- Mehr: acht Wörter mit Zustand
MEHR = [('timer', 'TIMER'), ('zettel', 'ZETTEL'), ('spiel', 'VIER GEWINNT'), ('haus', 'DAS HAUS'), ('kalender', 'KALENDER'), ('hinweise', 'MITTEILUNGEN'), ('klimaanlage', 'KLIMA PERSON1'), ('einstellungen', 'OPTIONEN')]
E = []
for i, (ziel, name) in enumerate(MEHR):
    E.append(taste(8 + i % 2 * 396, 6 + i // 2 * 105, 388, 102, geh(ziel), [txt(10, 12, name, 'font_a56'), txt(12, 72, '', 'font_s', f'me{i}', w=366)]))
seite('mehr', E, r"""
bool laeuft = id(ti_zustand).state == "active";
long rest = laeuft ? (long) (plakat::iso(id(ti_ende).state) - id(ha_time).now().timestamp) : 0;
plakat::text(id(me0), rest > 0 ? str_sprintf("noch %ld Minuten", (rest + 59) / 60) : std::string("für die Küche"));
plakat::text(id(me1), plakat::zettel().b != nullptr && plakat::zettel().b->n ? "da steht etwas" : "leer, einfach draufkritzeln");
auto &v = plakat::vier();
plakat::text(id(me2), v.zuege && !v.sieger ? std::string("angefangenes Spiel") : v.punkte[1] + v.punkte[2] ? str_sprintf("Rot %d : %d Gelb", v.punkte[1], v.punkte[2]) : std::string("gegen das Haus oder zu zweit"));
int da = 0;
for (auto &p : disp::teile(id(h_personen).state, '|')) { auto f = disp::teile(p, ';'); if (f.size() > 1 && f[1] == "home") da++; }
plakat::text(id(me3), da ? str_sprintf("erzählt, was los ist; %d zuhause", da) : std::string("erzählt, was los ist"));
auto t = disp::teile(id(k_muell).state, '|');
plakat::text(id(me4), t.size() >= 2 ? t[0] + " " + t[1] : std::string(""));
int n = id(h_hinweise).state.empty() ? 0 : disp::teile(id(h_hinweise).state, '|').size();
plakat::text(id(me5), n ? str_sprintf("%d offen", n) : std::string("nichts offen"));
auto k = disp::teile(id(kl_daten).state, ';');
plakat::text(id(me6), k.size() < 9 || k[8] != "1" ? std::string("nicht erreichbar") : k[0] == "off" ? "aus, Raum " + disp::komma(k[2]) + "°" : "an, " + k[1] + "°");
plakat::text(id(me7), "Bildschirm, Werbeblocker, Design");
""")

# ----- Küchen-Timer: Ring drehen oder Zeit antippen; läuft in Home Assistant (kuechentimer.yaml)
START = ha('script.kuechentimer_start', minuten="!lambda 'return to_string(id(timer_min));'")
def stelle(m): return lam(f"id(timer_min) = {m};\nid(timer_ruhe) = millis() | 1;") + START
E = [f"""- arc:
    id: ti_ring
    x: 16
    y: 12
    width: 404
    height: 404
    adjustable: true
    min_value: 0
    max_value: 60
    value: 10
    rotation: 270
    start_angle: 0
    end_angle: 360
    arc_width: 54
    arc_color: 0xFF9E57
    arc_rounded: false
    indicator:
      arc_width: 54
      arc_color: {TINTE}
      arc_rounded: false
    knob:
      bg_color: {PAPIER}
      pad_all: -6
    on_value:
      - lambda: |-
          if (id(ti_zustand).state == "active") return;
          id(timer_min) = std::max(1, (int) lv_arc_get_value(id(ti_ring)));
          plakat::text(id(ti_zeit), str_sprintf("%d:00", id(timer_min)));
""", txt(88, 172, '10:00', 'font_a92', 'ti_zeit', w=260, align='CENTER'), txt(118, 270, '', 'font_s', 'ti_text', w=200, align='CENTER'),
     txt(452, 18, 'KÜCHEN-TIMER', 'font_l')]
for i, (name, m) in enumerate((('TEE', 3), ('EIER', 7), ('NUDELN', 10), ('PIZZA', 15), ('REIS', 20), ('OFEN', 45))):
    E.append(taste(452 + i % 3 * 114, 76 + i // 3 * 98, 108, 92, stelle(m), [txt(10, 12, name, 'font_a22'), txt(10, 46, str(m), 'font_l')], grund=TINTE, farbe=ORANGE))
E += [wort(452, 280, 336, 64, 'EINE MINUTE MEHR', 'font_a30', lam("id(timer_min) = id(ti_zustand).state == \"active\" ? std::max(1, (int) ((plakat::iso(id(ti_ende).state) - id(ha_time).now().timestamp) / 60) + 1) : std::min(180, id(timer_min) + 1);\nid(timer_ruhe) = millis() | 1;")
           + "- if:\n    condition:\n      lambda: return id(ti_zustand).state == \"active\";\n    then:\n" + ind(START.rstrip('\n'), 6) + "\n", grund=PAPIER, farbe=TINTE),
      wort(452, 352, 336, 64, 'START', 'font_l', "- if:\n    condition:\n      lambda: return id(ti_zustand).state == \"active\";\n    then:\n" + ind(ha('script.kuechentimer_stopp').rstrip('\n'), 6) + "\n    else:\n" + ind(START.rstrip('\n'), 6) + "\n",
           'ti_start', 'ti_start_l', grund=ROT, farbe=PAPIER)]
seite('timer', E, r"""
bool laeuft = id(ti_zustand).state == "active";
long rest = laeuft ? (long) (plakat::iso(id(ti_ende).state) - id(ha_time).now().timestamp) : 0;
plakat::text(id(ti_start_l), laeuft ? "STOPP" : "START");
if (laeuft && rest > 0) {
  plakat::text(id(ti_zeit), rest >= 3600 ? str_sprintf("%ld:%02ld:%02ld", rest / 3600, rest / 60 % 60, rest % 60) : str_sprintf("%ld:%02ld", rest / 60, rest % 60));
  auto e = ESPTime::from_epoch_local(plakat::iso(id(ti_ende).state));
  plakat::text(id(ti_text), str_sprintf("fertig um %02d:%02d Uhr", e.hour, e.minute));
  lv_arc_set_value(id(ti_ring), std::min<long>(60, (rest + 30) / 60));
} else if (!lv_obj_has_state(id(ti_ring), LV_STATE_PRESSED)) {
  plakat::text(id(ti_zeit), str_sprintf("%d:00", id(timer_min)));
  plakat::text(id(ti_text), "Ring drehen");
  lv_arc_set_value(id(ti_ring), std::min(60, id(timer_min)));
}
""")

# ----- Zettel
STIFTE = [TINTE, ROT, BLAU, '0x0E8A50', '0xFF6FB0']
E = ["- canvas:\n    id: cv_zettel\n    x: 0\n    y: 0\n    width: 704\n    height: 426\n"]
for i, f in enumerate(STIFTE):
    E.append(f"- button:\n    id: st{i}\n    x: 724\n    y: {8 + i * 50}\n    width: 58\n    height: 42\n    radius: 21\n    shadow_width: 0\n    bg_color: {f}\n    bg_opa: COVER\n    border_color: {PAPIER}\n    border_width: 0\n    on_click:\n" + ind(lam(f"plakat::zettel().stift = {i};\nid(neu) = true;").rstrip('\n'), 6) + "\n")
E += [wort(708, 260, 90, 50, 'GUMMI', 'font_a22', lam("plakat::zettel().stift = plakat::RADIERER;\nid(neu) = true;"), 'st_gummi'),
      wort(708, 314, 90, 50, 'ZURÜCK', 'font_a22', lam("plakat::z_zurueck();")),
      wort(704, 368, 96, 54, 'ALLES WEG', 'font_a22', lam("plakat::z_leeren();"), grund=ROT, farbe=PAPIER)]
seite('zettel', E, r"""
lv_obj_t *s[] = {@st5@};
int an = plakat::zettel().stift;
for (int i = 0; i < 5; i++) {   // gewählter Stift: breit bis an den Rand
  lv_obj_set_x(s[i], i == an ? 706 : 730);
  lv_obj_set_width(s[i], i == an ? 90 : 46);
}
lv_obj_set_style_bg_opa(id(st_gummi), an == plakat::RADIERER ? 90 : 0, 0);
""")

# ----- Vier gewinnt
E = [f"- obj:\n    id: brett\n    x: 8\n    y: 8\n    width: 478\n    height: 412\n    bg_opa: TRANSP\n    border_width: 0\n    pad_all: 0\n    radius: 0\n    scrollbar_mode: \"off\"\n    scrollable: false\n",
     txt(508, 20, 'VIER\\nGEWINNT', 'font_a56', extra="    text_line_space: -22\n"), txt(510, 158, '', 'font_a30', 'v_dran', w=284), txt(510, 198, '', 'font_s', 'v_text', w=284),
     txt(510, 232, '', 'font_a56', 'v_punkte', w=284),
     wort(510, 312, 282, 50, '', 'font_a22', lam("auto &v = plakat::vier();\nv.haus = !v.haus;\nmemset(v.punkte, 0, sizeof(v.punkte));\nv.sieger = 0;\nplakat::v_neu();"), lid='v_gegner', grund=TINTE, farbe=PAPIER),
     wort(510, 370, 282, 50, 'NEUES SPIEL', 'font_a22', lam("plakat::v_neu();"), grund=ROT, farbe=PAPIER)]
seite('spiel', E, r"""
auto &v = plakat::vier();
v.neu = false;
plakat::text(id(v_dran), v.sieger == 3 ? "UNENTSCHIEDEN" : v.sieger ? (v.sieger == 1 ? "ROT GEWINNT" : v.haus ? "DAS HAUS GEWINNT" : "GELB GEWINNT") : v.dran == 1 ? "ROT IST DRAN" : v.haus ? "DAS HAUS ÜBERLEGT" : "GELB IST DRAN");
plakat::schrift(id(v_dran), v.sieger == 1 || (!v.sieger && v.dran == 1) ? plakat::ROT : plakat::TINTE);
plakat::text(id(v_text), v.sieger ? "Brett antippen für ein neues Spiel" : "Spalte antippen");
plakat::text(id(v_punkte), str_sprintf("%d : %d", v.punkte[1], v.punkte[2]));
plakat::text(id(v_gegner), v.haus ? "GEGEN DAS HAUS" : "ZU ZWEIT");
""")

# ----- Mitteilungen: alle mit WEG
E = [txt(16, 18, 'MITTEILUNGEN', 'font_l', 'hi_kopf'),
     wort(500, 8, 144, 54, 'ALLE WEG', 'font_a22', ha('script.hinweise_alle_weg'), grund=TINTE, farbe=ORANGE), wort(652, 8, 140, 54, 'ZURÜCKHOLEN', 'font_a22', ha('script.hinweise_zurueck'), grund=TINTE, farbe=ORANGE)]
for i in range(6):
    y = 74 + i * 58
    E += [balken(16, y, 776, 3, TINTE, f'hl{i}'), txt(18, y + 18, '', 'font_m', f'hi{i}', w=690),
          wort(724, y + 5, 68, 50, 'WEG', 'font_a22', lam(f"id(weg_text) = id(weg_liste)[{i}];") + "- script.execute: hinweis_weg\n", f'hx{i}')]
E.append(txt(18, 120, 'Alles in Ordnung. Nichts zu tun.', 'font_m', 'hi_leer'))
seite('hinweise', E, r"""
auto h = id(h_hinweise).state.empty() ? std::vector<std::string>{} : disp::teile(id(h_hinweise).state, '|');
id(weg_liste).assign(8, "");
for (size_t i = 0; i < h.size() && i < 8; i++) id(weg_liste)[i] = h[i];
lv_obj_t *t[] = {@hi{}@}, *x[] = {@hx{}@}, *l[] = {@hl{}@};
for (int i = 0; i < 6; i++) {
  bool da = i < (int) h.size();
  plakat::zeigen(t[i], da);
  plakat::zeigen(l[i], da);
  plakat::zeigen(x[i], da && h[i].rfind("RAUCH", 0) != 0);
  if (da) plakat::text(t[i], h[i]);
}
plakat::zeigen(id(hi_leer), h.empty());
plakat::text(id(hi_kopf), h.size() > 6 ? str_sprintf("MITTEILUNGEN (%d)", (int) h.size()) : std::string("MITTEILUNGEN"));
""".replace('{}', '{}'))

# ----- Kalender: die nächsten sieben Termine
E = []
for i in range(7):
    y = 12 + i * 59
    E += [txt(16, y + 8, '', 'font_a30', f'ka{i}_d', w=210), txt(236, y + 14, '', 'font_m', f'ka{i}_t', w=552)]
    if i: E.append(balken(16, y - 6, 768, 3, TINTE, f'ka{i}_l'))
seite('kalender', E, r"""
auto k = id(k_liste).state.empty() ? std::vector<std::string>{} : disp::teile(id(k_liste).state, '|');
lv_obj_t *d[] = {@ka{}_d@}, *t[] = {@ka{}_t@}, *l[] = {id(ka1_l), id(ka2_l), id(ka3_l), id(ka4_l), id(ka5_l), id(ka6_l)};
for (int i = 0; i < 7; i++) {
  auto f = i < (int) k.size() ? disp::teile(k[i], ';') : std::vector<std::string>{};
  bool ok = f.size() >= 4;
  if (i) plakat::zeigen(l[i - 1], ok);
  std::string wann = ok ? f[0] : std::string("");
  size_t p = wann.find(" – ");
  if (p != std::string::npos) wann = "bis " + wann.substr(p + 5);
  plakat::text(d[i], plakat::gross(wann));
  plakat::schrift(d[i], ok && (f[0].rfind("Heute", 0) == 0 || f[0] == "Morgen") ? plakat::ROT : plakat::TINTE);
  plakat::text(t[i], ok ? f[2] + (f[1].empty() ? std::string("") : ", " + f[1] + " Uhr") : std::string(""));
}
""")

# ----- Das Haus erzählt: aus allen Werten ganze Sätze
E = [txt(16, 18, 'DAS HAUS ERZÄHLT', 'font_l'), txt(16, 78, '', 'font_m', 'ha_text', w=768, h=344, wrap=True, extra="    text_line_space: 9\n")]
seite('haus', E, r"""
std::string s;
auto satz = [&](const std::string &x) { if (!x.empty()) s += (s.empty() ? "" : " ") + x; };
std::vector<std::string> da;
for (auto &p : disp::teile(id(h_personen).state, '|')) { auto f = disp::teile(p, ';'); if (f.size() > 1 && f[1] == "home") da.push_back(f[0]); }
std::string wer;
for (size_t i = 0; i < da.size(); i++) wer += (i == 0 ? "" : i + 1 == da.size() ? " und " : ", ") + da[i];
satz(da.empty() ? std::string("Gerade ist niemand zuhause.") : wer + (da.size() == 1 ? " ist zuhause." : " sind zuhause."));
float wz = id(t_wohnzimmer).state, au = id(t_aussen).state;
if (!std::isnan(wz) && !std::isnan(au)) satz(disp::zahl("Im Wohnzimmer sind es %.1f Grad, draußen %.1f.", wz, au));
std::pair<const char *, float> r[] = {{"bei Person1", id(t_person1).state}, {"im Schlafzimmer", id(t_eltern).state}, {"im Bad", id(t_bad).state}, {"im Wohnzimmer", wz}};
int kalt = -1, warm = -1;
for (int i = 0; i < 4; i++) { if (std::isnan(r[i].second)) continue; if (kalt < 0 || r[i].second < r[kalt].second) kalt = i; if (warm < 0 || r[i].second > r[warm].second) warm = i; }
if (kalt >= 0 && kalt != warm) satz(disp::zahl("Am wärmsten ist es %s, am kühlsten %s (%.1f).", r[warm].first, r[kalt].first, r[kalt].second));
float n = id(netz).state, so = std::isnan(id(solar).state) ? 0 : fabsf(id(solar).state);
if (!std::isnan(n)) {
  std::string g; float gw = 0;
  for (auto *q : {id(g_a), id(g_b), id(g_c)}) for (auto &x : disp::geraete(q->state)) if (!x.werte.empty() && x.name != "Übriges" && x.werte[0] > gw) { gw = x.werte[0]; g = x.name; }
  satz(n < 0 ? str_sprintf("Der Balkon macht mehr Strom, als wir brauchen: %.0f W gehen ins Netz.", -n) : str_sprintf("Wir brauchen gerade %.0f W", n + so) + (gw >= 30 ? str_sprintf(", am meisten: %s mit %.0f W.", g.c_str(), gw) : std::string(".")));
  if (!std::isnan(id(kosten_heute).state)) satz(disp::zahl("Der Strom hat heute %.2f € gekostet.", id(kosten_heute).state));
}
auto w = disp::teile(id(wp_daten).state, ';');
if (w.size() >= 16 && w[15] == "1") satz(str_sprintf("Das Warmwasser hat %.0f Grad.", strtof(w[8].c_str(), nullptr)));
auto wa = disp::teile(id(h_steckdose).state, ';');
if (wa.size() > 2) satz(wa[2] == "fertig" ? "Die Wäsche ist fertig!" : wa[2] == "läuft" ? "Die Waschmaschine läuft." : "Die Waschmaschine hat frei.");
auto sr = disp::teile(id(sr_daten).state, ';');
if (sr.size() > 2) satz(sr[0] == "reinigt" ? std::string("Der Saugroboter ist unterwegs.") : "Der Saugroboter steht an der Station, Akku " + sr[2] + " %.");
auto mu = disp::teile(id(k_muell).state, '|');
if (mu.size() >= 2) { size_t p = mu[1].find(" · "); satz(mu[0] + " kommt " + (p == std::string::npos ? mu[1] : mu[1].substr(p + 4)) + "."); }
auto ge = disp::teile(id(k_geb).state, '|');
if (ge.size() >= 2) { size_t p = ge[1].find(" · "); satz(ge[0] + (p == std::string::npos ? " am " + ge[1] : " " + ge[1].substr(p + 4)) + "."); }
auto sp = disp::teile(id(sp_haupt).state, ';');
if (sp.size() >= 2 && !sp[0].empty()) satz("Diesel kostet in Tankstelle 1 " + sp[0] + " €.");
auto se = disp::teile(id(h_server).state, ';');
if (se.size() >= 3) satz("Beim Homeserver sind " + se[2] + " % der Festplatte belegt.");
plakat::text(id(ha_text), s);
""")

# ----- Optionen (muss die letzte Seite sein: die gemeinsame Design-Auswahl hängt ihre Taste an)
OPT = [('NACHTMODUS', 'von 22 bis 6 Uhr Bildschirm aus', "- switch.toggle: nachtmodus\n"), ('ABENDS DUNKLER', 'von 20 bis 7 Uhr, Antippen macht hell', "- switch.toggle: abdunkeln\n"),
       ('WERBEBLOCKER', 'aus heißt: 30 Minuten Pause', "- if:\n    condition:\n      lambda: return id(werbung).state == \"on\";\n    then:\n" + ind(ha('script.werbeblocker_pausieren', minuten="'30'").rstrip('\n'), 6) + "\n    else:\n" + ind(ha('switch.turn_on', entity_id='switch.adguard_home_schutz').rstrip('\n'), 6) + "\n"),
       ('MUSIK-SERVER', 'aus spart Speicher auf dem Homeserver', ha('switch.toggle', entity_id='switch.music_assistant'))]
E = []
for i, (name, sub, klick) in enumerate(OPT):
    E.append(taste(8, 6 + i * 84, 500, 82, klick, [txt(10, 12, name, 'font_l'), txt(12, 58, sub, 'font_s', farbe='0x9A948A'),
        f"- label:\n    id: op{i}\n    align: TOP_RIGHT\n    x: -14\n    y: 0\n    text_font: font_l\n    text: \"AN\"\n"]))
E += [wort(548, 12, 244, 64, 'BILDSCHIRM AUS', 'font_a30', "- switch.turn_off: backlight", grund='0x2E2E2E', farbe=PAPIER),
      txt(18, 366, '...', 'font_s', 'lbl_info', w=500, h=50, wrap=True, farbe='0x9A948A')]
seite('einstellungen', E, r"""
bool an[] = {id(nachtmodus).state, id(abdunkeln).state, id(werbung).state == "on", id(ma_an).state == "on"};
lv_obj_t *o[] = {@op4@};
for (int i = 0; i < 4; i++) { plakat::text(o[i], an[i] ? "AN" : "AUS"); plakat::schrift(o[i], an[i] ? plakat::GELB : 0x6A665F); }
""")

# ---------- Skripte
import re
def fuellen(c):
    """@wd{}_t@ -> id(wd0_t), … (so viele, wie es gibt); @km5@ -> id(km0) … id(km4)"""
    alles = ''.join(''.join(e) for e, _ in seiten.values())
    def f(m):
        if '{}' in m[1]:
            n = 0
            while re.search(rf'\bid: {m[1].format(n)}\n', alles): n += 1
            assert n, m[1]
            return ids(m[1], n)
        k = re.fullmatch(r'([a-z_]+)(\d)', m[1])
        return ids(k[1] + '{}', int(k[2]))
    return re.sub(r'@([a-z_{}0-9]+)@', f, c.replace('@NAV@', ids('nav{}', 8)))
P("\nscript:\n  # sichtbare Seite auffrischen\n  - id: zeigen\n    then:\n      - lambda: |-\n          switch (id(seite)) {\n"
  + ''.join(f"            case {NR[s]}: id(zeigen_{s}).execute(); break;\n" for s in SEITEN if SKRIPT[s].strip()) + "          }\n")
for s in SEITEN:
    if SKRIPT[s].strip(): P(f"  - id: zeigen_{s}\n    then:\n      - lambda: |-\n" + ind(fuellen(SKRIPT[s]).strip('\n'), 10) + "\n")
P("  # Mitteilung wegdrücken (Home Assistant merkt es sich für alle Displays und Dashboards)\n  - id: hinweis_weg\n    then:\n"
  + ind(ha('script.hinweis_weg', text='!lambda return id(weg_text);').rstrip('\n'), 6) + "\n")
P(''.join(T))

# ---------- LVGL
P(f"""
lvgl:
  displays: [main_display]
  touchscreens: [touch]
  color_depth: 16
  bg_color: {TINTE}
  default_font: font_s
  theme:
    button:
      bg_color: 0x2E2E2E
      radius: 0
      border_width: 0
      shadow_width: 0
      text_color: {PAPIER}
  # Wörter unten, Meldefenster, Schleier: liegen über allen Seiten
  top_layer:
    widgets:
""")
for i, (s, name) in enumerate(WORTE):
    P(ind(taste(i * 100, 428, 100, 52, geh(s), [f"- label:\n    align: CENTER\n    y: 0\n    text_font: font_a22\n    text: \"{name}\"\n",
        balken(0, 0, 100, 5, TINTE)], f'nav{i}', farbe=TINTE).rstrip('\n'), 6) + '\n')
P(ind(f"""- obj:
    id: box_meldung
    hidden: true
    x: 0
    y: 70
    width: 800
    height: 300
    radius: 0
    pad_all: 0
    border_width: 0
    bg_color: {ROT}
    bg_opa: COVER
    text_color: {PAPIER}
    scrollbar_mode: "off"
    on_click:
      - lambda: plakat::zeigen(id(box_meldung), false);
    widgets:
""" + ind(txt(28, 30, '', 'font_a74', 'lbl_meld_titel', w=744) + txt(30, 128, '', 'font_m', 'lbl_meld_text', w=740, h=110, wrap=True) + txt(30, 262, 'Antippen zum Schließen', 'font_s'), 6).rstrip('\n'), 6) + '\n')
P(ind("""- obj:
    id: schleier
    hidden: true
    clickable: false
    x: 0
    y: 0
    width: 800
    height: 480
    radius: 0
    border_width: 0
    bg_color: 0x000000
    bg_opa: 55%
    scrollbar_mode: "off"
""".rstrip('\n'), 6) + '\n')
P("  pages:\n")
folge = [s for s, _ in WORTE]
LOS = '        - lambda: lv_indev_wait_release(lv_indev_active());\n'   # nach dem Wischen keine Taste mehr auslösen
for s, (grund, farbe) in SEITEN.items():
    elemente, oeffnen = seiten[s]
    aktiv = folge.index(s) if s in folge else 7
    wisch = ''
    if s in folge:
        k = folge.index(s)
        if k < 7: wisch += f"      on_swipe_left:\n{LOS}        - lvgl.page.show: {folge[k + 1]}\n"
        if k: wisch += f"      on_swipe_right:\n{LOS}        - lvgl.page.show: {folge[k - 1]}\n"
    elif s not in ('zettel', 'timer', 'spiel'): wisch = f"      on_swipe_right:\n{LOS}        - lvgl.page.show: mehr\n"
    P(f"    - id: {s}\n      scrollbar_mode: \"off\"\n      scrollable: false\n      bg_color: {grund}\n      bg_opa: COVER\n      text_color: {farbe}\n{wisch}      on_load:\n        - lambda: |-\n"
      f"            id(seite) = {NR[s]};\n            plakat::nav({{{ids('nav{}', 8)}}}, {aktiv}, {'id(nav_farbe)' if s == 'home' else farbe});\n"
      + (ind(oeffnen.rstrip('\n'), 8) + '\n' if oeffnen else '') + "        - script.execute: zeigen\n      widgets:\n" + ind(''.join(elemente).replace('@FARBE@', farbe).rstrip('\n'), 8) + '\n')

yaml = ''.join(aus)
yaml = yaml.replace("\nswitch:\n  # Hintergrund", f"""  - id: nav_farbe     # Schriftfarbe der Seite "Heute" (wechselt nachts)
    type: uint32_t
    initial_value: "{TINTE}"
  - id: licht_ruhe    # millis() beim letzten Verstellen einer Lampe
    type: uint32_t
    initial_value: "0"
  - id: timer_ruhe
    type: uint32_t
    initial_value: "0"
  - id: weg_text      # Mitteilung, die weggedrückt werden soll
    type: std::string
  - id: weg_liste     # Mitteilungen auf dem Bildschirm, Reihenfolge wie die Tasten WEG
    type: std::vector<std::string>

switch:
  # Hintergrund""", 1)
open(sys.argv[1], 'w').write(yaml)
