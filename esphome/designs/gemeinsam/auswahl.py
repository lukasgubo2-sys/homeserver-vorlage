"""Baut in jedes Design dieselbe Design-Auswahl ein (Taste in Optionen + Fenster).

So bleibt der Rückweg immer offen: Auch in einem alten Design kann man am Display wieder wechseln. Die Liste der Designs
kommt aus Home Assistant (input_select.display_design); alte Designs zeigen neue deshalb von selbst an.
Voraussetzung im Design: Seite "einstellungen" als letzte Seite, top_layer vor pages, Schriften font_s/font_m/font_l."""
from pathlib import Path

MAX = 8   # Tasten im Fenster (2 Spalten x 4)


def ind(s, n): return '\n'.join(' ' * n + z if z.strip() else z for z in s.split('\n'))


def ersetzen(t, alt, neu):
    if t.count(alt) != 1: raise SystemExit(f'Design-Auswahl passt nicht: {alt!r} kommt {t.count(alt)}x vor (erwartet 1x)')
    return t.replace(alt, neu)


def einbauen(t, titel, info):
    f, (x, y, b, h) = info['farben'], info['taste']
    tasten = ''.join(f'''
        - button:
            id: btn_design_{i}
            hidden: true
            x: {24 + 296 * (i % 2)}
            y: {80 + 62 * (i // 2)}
            width: 284
            height: 52
            radius: 14
            border_width: 0
            bg_color: {f['taste']}
            on_click:
              - lambda: id(design_nr) = {i};
              - script.execute: design_waehlen
            widgets:
              - label:
                  id: lbl_design_{i}
                  align: CENTER
                  text_font: font_m
                  text_color: {f['text']}
                  text: ""''' for i in range(MAX))
    fenster = f'''
- obj:
    id: box_design
    hidden: true
    x: 92
    y: 52
    width: 628
    height: 376
    radius: 20
    pad_all: 0
    bg_color: {f['fenster']}
    bg_opa: COVER
    border_width: 3
    border_color: {f['akzent']}
    scrollbar_mode: "off"
    scrollable: false
    widgets:
        - label:
            x: 24
            y: 16
            text_font: font_l
            text_color: {f['text']}
            text: "Design wählen"
        - label:
            id: lbl_design_info
            x: 24
            y: 336
            width: 430
            text_font: font_s
            text_color: {f['blass']}
            text: ""
        - button:
            id: btn_design_zu
            x: 484
            y: 16
            width: 120
            height: 48
            radius: 14
            border_width: 0
            bg_color: {f['taste']}
            on_click:
              - lambda: lv_obj_add_flag(id(box_design), LV_OBJ_FLAG_HIDDEN);
            widgets:
              - label:
                  align: CENTER
                  text_font: font_s
                  text_color: {f['text']}
                  text: "Schließen"''' + tasten + '\n'
    # Fenster ganz oben auf die feste Ebene, aber unter den Schleier (Abends abdunkeln), falls es den gibt
    a, e = t.index('\n  top_layer:'), t.index('\n  pages:')
    s = t.find('\n      - obj:\n          id: schleier\n', a, e)
    s = e if s < 0 else s
    t = t[:s] + ind(fenster.rstrip('\n'), 6) + t[s:]
    # Taste ans Ende der letzten Seite (Optionen)
    if t.rfind('\n    - id: ') != t.index('\n    - id: einstellungen'): raise SystemExit('"einstellungen" muss die letzte Seite sein')
    t = t.rstrip('\n') + '\n' + ind(f'''- button:
    x: {x}
    y: {y}
    width: {b}
    height: {h}
    on_click:
      - script.execute: design_zeigen
    widgets:
      - label:
          align: CENTER
          text_font: font_m
          text: "Design: {titel}"
''', 8)
    t = ersetzen(t, '\nglobals:\n', '\nglobals:\n  - id: design_nr\n    type: int\n    initial_value: "0"\n')
    t = ersetzen(t, '\ntext_sensor:\n', f'''
text_sensor:
  - platform: template
    id: design_name
    name: Design
    icon: mdi:palette
    entity_category: diagnostic
    update_interval: 60s
    lambda: return {{"{titel}"}};
  - platform: homeassistant
    id: design_liste
    entity_id: input_select.display_design
    attribute: options
''')
    t = ersetzen(t, '\nscript:\n', f'''
script:
  # Design-Auswahl (eingebaut von designs/gemeinsam/auswahl.py)
  - id: design_zeigen
    then:
      - lambda: |-
          // "['Klassisch', 'Farbig']" -> einzelne Namen
          std::string l = id(design_liste).state, n; int i = 0; bool drin = false;
          lv_obj_t *b[] = {{{', '.join(f'id(btn_design_{i})' for i in range(MAX))}}};
          lv_obj_t *s[] = {{{', '.join(f'id(lbl_design_{i})' for i in range(MAX))}}};
          for (auto *o : b) lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
          for (char c : l) {{
            if (c != '\\'' && c != '"') {{ if (drin) n += c; continue; }}
            drin = !drin;
            if (drin || i >= {MAX}) {{ n.clear(); continue; }}
            bool aktiv = n == "{titel}";
            lv_label_set_text(s[i], n.c_str());
            lv_obj_set_style_bg_color(b[i], lv_color_hex(aktiv ? {f['akzent']} : {f['taste']}), 0);
            lv_obj_set_style_text_color(s[i], lv_color_hex(aktiv ? {f['auf_akzent']} : {f['text']}), 0);
            lv_obj_remove_flag(b[i++], LV_OBJ_FLAG_HIDDEN);
          }}
          lv_label_set_text(id(lbl_design_info), i ? "Antippen stellt um, dauert etwa 40 Sekunden." : "Home Assistant liefert gerade keine Liste.");
          lv_obj_remove_flag(id(box_design), LV_OBJ_FLAG_HIDDEN);
  - id: design_waehlen
    mode: single
    then:
      - lambda: |-
          lv_obj_t *s[] = {{{', '.join(f'id(lbl_design_{i})' for i in range(MAX))}}};
          id(design_wunsch) = lv_label_get_text(s[id(design_nr)]);
          if (id(design_wunsch) == "{titel}") {{ lv_obj_add_flag(id(box_design), LV_OBJ_FLAG_HIDDEN); id(design_waehlen).stop(); return; }}
          lv_label_set_text(id(lbl_design_info), (id(design_wunsch) + " wird aufgespielt, bitte kurz warten ...").c_str());
      - homeassistant.action:
          action: input_select.select_option
          data:
            entity_id: input_select.display_design
            option: !lambda return id(design_wunsch);
      # Klappt es, startet das Display vorher neu; sonst nach 5 min Bescheid geben
      - delay: 300s
      - lambda: lv_label_set_text(id(lbl_design_info), "Hat nicht geklappt. Das alte Design bleibt.");
''')
    return ersetzen(t, '\nglobals:\n', '\nglobals:\n  - id: design_wunsch\n    type: std::string\n')
