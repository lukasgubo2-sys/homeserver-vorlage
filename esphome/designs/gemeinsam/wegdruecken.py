"""Baut in jedes Design das Wegdrücken von Hinweisen ein: ein X an jeder Zeile der Seite "hinweise" und die Taste
"Alle weg" neben "Haus" (ist alles weggedrückt, heißt sie "Zurückholen").

Was weg ist, merkt sich Home Assistant (homeassistant/config/hinweise.yaml), darum gilt es auch für die Dashboards und
nach einem Neustart. Design mit eigener Hinweis-Seite: einfach kein Skript "hinweise_liste" verwenden und selbst
script.hinweis_weg (text) aufrufen, dann lässt dieser Baustein das Design in Ruhe."""
import re
from auswahl import ersetzen


def wegdruecken(t):
    if '\n  - id: hinweise_liste\n' not in t: return t
    t = ersetzen(t, '\nglobals:\n', '\nglobals:\n  - id: hinw_texte   # Texte der gezeigten Zeilen (Wegdrücken)\n    type: std::vector<std::string>\n')
    t = ersetzen(t, '\ntext_sensor:\n', '''
text_sensor:
  - platform: homeassistant
    id: h_weg
    entity_id: sensor.hinweise_weggedrueckt
    on_value:
      - script.execute: hinweise_liste
''')
    t = ersetzen(t, '\nscript:\n', '''
script:
  # Hinweis wegdrücken (eingebaut von designs/gemeinsam/wegdruecken.py); nr -1 = Taste "Alle weg" / "Zurückholen"
  - id: hinweis_weg
    parameters:
      nr: int
    then:
      - if:
          condition:
            lambda: return nr >= 0 && nr < (int) id(hinw_texte).size();
          then:
            - homeassistant.action:
                action: script.hinweis_weg
                data:
                  text: !lambda return id(hinw_texte)[nr];
      - if:
          condition:
            lambda: return nr < 0 && !id(hinw_texte).empty();
          then:
            - homeassistant.action:
                action: script.hinweise_alle_weg
      - if:
          condition:
            lambda: return nr < 0 && id(hinw_texte).empty();
          then:
            - homeassistant.action:
                action: script.hinweise_zurueck
''')
    # Zeilen: X rechts. roh = Text, an dem Home Assistant den Hinweis wiedererkennt ("" = nicht wegdrückbar)
    a = t.index('\n  - id: hinweise_liste\n')
    e = re.search(r'\n  - id: ', t[a + 5:]); e = a + 5 + e.start() if e else len(t)
    s = t[a:e]
    s = ersetzen(s, '          int anzahl = 0;\n', '          int anzahl = 0;\n          std::string roh;\n          id(hinw_texte).clear();\n')
    s = ersetzen(s, '            anzahl++;\n          };\n', '''            if (!roh.empty()) {
              lv_obj_set_style_pad_right(r, 76, 0);
              lv_obj_t *x = lv_obj_create(r);
              lv_obj_remove_style_all(x);
              lv_obj_add_flag(x, LV_OBJ_FLAG_IGNORE_LAYOUT);
              lv_obj_add_flag(x, LV_OBJ_FLAG_CLICKABLE);
              lv_obj_remove_flag(x, LV_OBJ_FLAG_SCROLLABLE);
              lv_obj_set_size(x, 52, 52);
              lv_obj_set_ext_click_area(x, 10);
              lv_obj_align(x, LV_ALIGN_RIGHT_MID, 64, 0);
              lv_obj_set_style_radius(x, 26, 0);
              lv_obj_set_style_bg_color(x, lv_obj_get_style_text_color(t, LV_PART_MAIN), 0);
              lv_obj_set_style_bg_opa(x, 28, 0);
              lv_obj_set_style_bg_opa(x, 90, LV_STATE_PRESSED);
              lv_obj_t *xi = lv_label_create(x);
              lv_label_set_text(xi, "\\U000F0156");
              lv_obj_set_style_text_font(xi, fi, 0);
              lv_obj_set_style_text_color(xi, lv_obj_get_style_text_color(t, LV_PART_MAIN), 0);
              lv_obj_center(xi);
              lv_obj_add_event_cb(x, [](lv_event_t *e) {
                lv_obj_add_flag(lv_obj_get_parent((lv_obj_t *) lv_event_get_current_target(e)), LV_OBJ_FLAG_HIDDEN);   // sofort weg, Home Assistant bestätigt gleich
                id(hinweis_weg)->execute((int) (intptr_t) lv_event_get_user_data(e));
              }, LV_EVENT_CLICKED, (void *) (intptr_t) id(hinw_texte).size());
              id(hinw_texte).push_back(roh);
            }
            anzahl++;
          };
''')
    s = ersetzen(s, '              if (f.size() < 4) continue;\n', '              if (f.size() < 4) continue;\n              roh = "Warnung";\n')
    s = ersetzen(s, '              if (h.empty()) continue;\n', '              if (h.empty()) continue;\n              roh = h.rfind("RAUCH", 0) == 0 ? std::string() : h;\n')
    s = ersetzen(s, '          if (!anzahl) zeile(', '''          roh.clear();
          int weg = atoi(id(h_weg).state.c_str());
          lv_label_set_text(id(lbl_alle_weg), id(hinw_texte).empty() ? "Zurückholen" : "Alle weg");
          lv_obj_set_flag(id(btn_alle_weg), LV_OBJ_FLAG_HIDDEN, id(hinw_texte).empty() && !weg);
          if (!anzahl) zeile(''')
    t = t[:a] + s + t[e:]
    # Taste links neben "Haus", sieht genauso aus
    a = t.index('\n    - id: hinweise\n')
    b = t.index('\n        - button:\n', a)
    e = t.index('\n        - ', b + 5)
    haus = t[b:e]
    x, w = (int(re.search(rf'\n            {k}: (\d+)', haus)[1]) for k in ('x', 'width'))
    neu = haus.replace('- button:\n', '- button:\n            id: btn_alle_weg\n', 1).replace(f'\n            x: {x}\n', f'\n            x: {x - max(w, 170) - 10}\n', 1).replace(f'\n            width: {w}\n', f'\n            width: {max(w, 170)}\n', 1)
    neu = ersetzen(neu, '- lvgl.page.show: haus', '- script.execute:\n                  id: hinweis_weg\n                  nr: -1')
    neu = ersetzen(neu, '"\\U000F02DC"', '"\\U000F0156"')
    neu = ersetzen(neu, '                  text: "Haus"', '                  id: lbl_alle_weg\n                  text: "Alle weg"')
    return t[:e] + neu + t[e:]
