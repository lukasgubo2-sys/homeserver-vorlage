"""Macht aus der Display-YAML eine Variante, die als Programm auf dem Server läuft (ESPHome "host" + SDL).
Alles, was es nur auf dem echten Gerät gibt (ESP32, WLAN, OTA, Touch-Chip), fliegt raus; Seiten und Skripte bleiben gleich.
Zusätzlich bekommt jede Seite eine API-Aktion "seite_<name>", damit fotos.py sie öffnen kann."""
import re
t=open('/arbeit/quelle/wohnzimmer-display.yaml').read()
pages=re.findall(r'^    - id: (\w+)\n      scrollbar_mode',t,re.M)
def cut(t,start,end):
    a=t.index('\n'+start+':')+1; b=t.index('\n'+end+':',a)+1
    return t[:a]+t[b:]
t=cut(t,'esp32','logger')
a=t.index('\nota:')+1;b=t.index('\nhttp_request:')
t=t[:a]+t[b+1:]
t=re.sub(r'  hardware_uart:.*\n','',t)
t=t.replace('  encryption:\n    key: !secret api_key\n','',1)
t=cut(t,'i2c','display')
a=t.index('\ndisplay:')+1;b=t.index('\nglobals:')+1
t=t[:a]+'''display:
  - platform: sdl
    id: main_display
    update_interval: never
    auto_clear_enabled: false
    dimensions: {width: 800, height: 480}
touchscreen:
  - platform: sdl
    id: touch
'''+t[b:]
t=re.sub(r'  - platform: gpio\n    id: backlight(.*?)    pin:\n      ch422g: ch422g_hub\n      number: 2\n',r'  - platform: template\n    optimistic: true\n    id: backlight\1',t,flags=re.S)
t=re.sub(r'          for \(auto &a : id\(wlan\).*\n','          ip = "__DISPLAY_IP__";\n',t)
t=re.sub(r'  - platform: wifi_signal\n','  - platform: template\n    lambda: "return -58;"\n',t)
a=t.index('  - platform: debug\n');m=re.compile(r'\n  - platform|\n  #').search(t,a+5)
t=t[:a]+t[m.start()+1:]
t=t.replace('esphome:\n  name:','host:\nesphome:\n  name:',1).replace('  name: wohnzimmer-display','  name: simulator',1)
act='\n'.join(f'    - action: seite_{p}\n      then:\n        - lvgl.page.show: {p}' for p in pages)
EXTRA='''
    - action: fenster_tag
      then:
        - lambda: id(essen_tag) = 2;
        - script.execute: essen_tag_zeigen
    - action: fenster_reste
      then:
        - lambda: id(essen_tag) = 2;
        - script.execute: essen_reste_zeigen
    - action: fenster_wuerfeln
      then:
        - lambda: |-
            lv_label_set_text(id(e_wpop_text), "Diese Woche neu würfeln?");
            lv_obj_remove_flag(id(e_wpop), LV_OBJ_FLAG_HIDDEN);
    - action: fenster_design
      then:
        - script.execute: design_zeigen
    - action: design_antippen
      then:
        - lambda: id(design_nr) = 0;
        - script.execute: design_waehlen
    - action: fenster_meldung
      then:
        - lambda: |-
            lv_label_set_text(id(lbl_meld_titel), "Probe-Meldung");
            lv_label_set_text(id(lbl_meld_text), "So sieht eine Nachricht aus Home Assistant auf dem Display aus.");
            lv_obj_remove_flag(id(box_meldung), LV_OBJ_FLAG_HIDDEN);
    - action: leiste_fotos
      then:
        - script.execute:
            id: dia_leiste_zeigen
            an: true'''
# Fenster und Leisten gibt es nicht in jedem Design: nur Aktionen einbauen, deren IDs in der YAML vorkommen
for x in re.split(r'\n(?=    - action: )',EXTRA.strip('\n')):
    gebraucht=re.findall(r'id\((\w+)\)|script\.execute: (\w+)|^ +id: (\w+)',x,re.M)
    if all(re.search(rf'^\s*(- )?id: {a or b or c}\b',t,re.M) for a,b,c in gebraucht): act+='\n'+x
t=t.replace('  actions:\n','  actions:\n'+act+'\n',1)
t=t.replace('  - platform: debug\n    reset_reason:\n      name: Neustart-Grund\n','')
t=t.replace('lv_display_get_inactive_time(nullptr) > 20000','false')   # abends ohne dunklen Schleier fotografieren
t=t.replace('lv_display_get_inactive_time(nullptr) > 8000','false')   # Fotos-Leiste stehen lassen
t=t.replace('  watchdog_timeout: 20s','').replace('host:\nesphome:\n','host:\nesphome:\n  compile_process_limit: 5\n',1)
open('/arbeit/sim.yaml','w').write(t);open('/arbeit/seiten.txt','w').write(' '.join(pages))
print(len(pages), 'Seiten')
