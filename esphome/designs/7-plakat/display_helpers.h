// Hilfen für das Display-Design "Plakat" (generator.py im selben Ordner).
// Oben kleine Helfer zum Lesen der Werte aus Home Assistant, darunter alles, was es nur in diesem Design gibt.
#pragma once
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <initializer_list>
#include <string>
#include <utility>
#include <vector>
#include "lvgl.h"
#include "esphome/core/application.h"
#include "esphome/core/hal.h"
#include "esphome/core/helpers.h"
#include "esphome/core/preferences.h"
#include "esphome/core/time.h"

namespace disp {

using esphome::millis;
using esphome::str_sprintf;

// "19.5,19.6,,19.8" -> {19.5, 19.6, NAN, 19.8}  (leer = kein Wert)
inline std::vector<float> liste(const std::string &s) {
  std::vector<float> v;
  if (s.empty() || s == "unknown" || s == "unavailable") return v;
  size_t i = s[0] == '[' ? 1 : 0;  // HA schickt Listen als "[21.8, 21.9]"; ohne das wäre der erste Wert 0
  while (true) {
    size_t j = s.find(',', i);
    std::string t = s.substr(i, j == std::string::npos ? std::string::npos : j - i);
    v.push_back(t.empty() ? NAN : strtof(t.c_str(), nullptr));
    if (j == std::string::npos) break;
    i = j + 1;
  }
  return v;
}

inline std::vector<std::string> teile(const std::string &s, char sep) {
  std::vector<std::string> v;
  size_t i = 0;
  while (true) {
    size_t j = s.find(sep, i);
    v.push_back(s.substr(i, j == std::string::npos ? std::string::npos : j - i));
    if (j == std::string::npos) break;
    i = j + 1;
  }
  return v;
}

// "31.6;4.1" -> "31,6;4,1" (Punkt zwischen zwei Ziffern)
inline std::string komma(std::string s) {
  for (size_t i = 1; i + 1 < s.size(); i++)
    if (s[i] == '.' && isdigit((unsigned char) s[i - 1]) && isdigit((unsigned char) s[i + 1])) s[i] = ',';
  return s;
}

// Zahl mit Dezimalkomma: zahl("%.1f kWh", x) -> "5,6 kWh" (nur für die Anzeige, nie für Werte an Home Assistant)
template<typename... A> inline std::string zahl(const char *format, A... a) {
  char b[128];
  snprintf(b, sizeof(b), format, a...);
  return komma(b);
}


// LVGL arbeitet offene Zeichenbefehle einer Ebene mit quadratischem Aufwand ab (jeder neue Befehl
// wird gegen alle offenen geprueft). Ein 744-px-Graph hat ~850 Befehle -> mehrere Sekunden; kommen
// viele Updates gleichzeitig (volle Stunde, HA-Neustart), schlug der Task-Watchdog (5 s) zu und das
// Display startete neu. Deshalb: nach je 32 Befehlen zeichnen lassen und den Watchdog fuettern.
inline lv_obj_t *&akt_canvas() { static lv_obj_t *c = nullptr; return c; }
inline int &offene_befehle() { static int n = 0; return n; }
inline void ebene_start(lv_obj_t *cv, lv_layer_t *L) {
  akt_canvas() = cv;
  offene_befehle() = 0;
  lv_canvas_init_layer(cv, L);
}
inline void ebene_ende(lv_obj_t *cv, lv_layer_t *L) {
  lv_canvas_finish_layer(cv, L);
  akt_canvas() = nullptr;
  esphome::App.feed_wdt();
}
inline void paket(lv_layer_t *L) {
  if (akt_canvas() == nullptr || ++offene_befehle() < 32) return;
  offene_befehle() = 0;
  lv_canvas_finish_layer(akt_canvas(), L);
  lv_canvas_init_layer(akt_canvas(), L);
  esphome::App.feed_wdt();
}

// Geraete einer Phase: "Name;Farbe hex;1,2,3|Name;…" (homeassistant/config/phasen.yaml)
struct Geraet {
  std::string name;
  uint32_t farbe;
  std::vector<float> werte;
};
inline std::vector<Geraet> geraete(const std::string &s) {
  std::vector<Geraet> g;
  for (auto &t : teile(s, '|')) {
    auto f = teile(t, ';');
    if (f.size() == 3) g.push_back({f[0], (uint32_t) strtoul(f[1].c_str(), nullptr, 16), liste(f[2])});
  }
  return g;
}

inline const char *wetter_text(const std::string &c) {
  if (c == "sunny") return "Sonnig";
  if (c == "clear-night") return "Klar";
  if (c == "partlycloudy") return "Teils bewölkt";
  if (c == "cloudy") return "Bewölkt";
  if (c == "fog") return "Nebel";
  if (c == "hail") return "Hagel";
  if (c == "lightning" || c == "lightning-rainy") return "Gewitter";
  if (c == "pouring") return "Starkregen";
  if (c == "rainy") return "Regen";
  if (c == "snowy") return "Schnee";
  if (c == "snowy-rainy") return "Schneeregen";
  if (c == "windy" || c == "windy-variant") return "Windig";
  if (c == "exceptional") return "Unwetter";
  return "--";
}

// Diashow: Reihenfolge gemischt, jedes Foto einmal pro Runde; merkt sich den Verlauf fuer "zurueck".
// richtung 1 = naechstes, -1 = vorheriges Foto. Gibt den Index ins Fotoverzeichnis zurueck (-1 = keins).


// Rauchalarm: wo = "aus" oder Ort(e) aus sensor.display_rauchalarm
inline bool rauch_aktiv(const std::string &wo) {
  return !wo.empty() && wo != "aus" && wo != "unknown" && wo != "unavailable";
}

// Roter Vollbild-Alarm auf der System-Ebene (liegt ueber allem, auch ueber Diashow und Navigation).
// Antippen blendet ihn aus; ein neuer Alarm zeigt ihn wieder.
inline void rauchalarm(const std::string &wo, const lv_font_t *gross, const lv_font_t *klein) {
  static lv_obj_t *box = nullptr, *ort = nullptr;
  bool an = rauch_aktiv(wo);
  if (box == nullptr) {
    if (!an) return;
    box = lv_obj_create(lv_layer_sys());
    lv_obj_remove_style_all(box);
    lv_obj_set_size(box, LV_PCT(100), LV_PCT(100));
    lv_obj_set_style_bg_color(box, lv_color_hex(0xC62828), 0);
    lv_obj_set_style_bg_opa(box, LV_OPA_COVER, 0);
    lv_obj_add_flag(box, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(box, [](lv_event_t *e) {
      lv_obj_add_flag((lv_obj_t *) lv_event_get_current_target(e), LV_OBJ_FLAG_HIDDEN);
    }, LV_EVENT_CLICKED, nullptr);
    lv_obj_t *t = lv_label_create(box);
    lv_obj_set_style_text_font(t, gross, 0);
    lv_obj_set_style_text_color(t, lv_color_white(), 0);
    lv_label_set_text(t, "RAUCHALARM");
    lv_obj_align(t, LV_ALIGN_CENTER, 0, -60);
    ort = lv_label_create(box);
    lv_obj_set_style_text_font(ort, gross, 0);
    lv_obj_set_style_text_color(ort, lv_color_white(), 0);
    lv_obj_set_width(ort, 760);
    lv_obj_set_style_text_align(ort, LV_TEXT_ALIGN_CENTER, 0);
    lv_label_set_long_mode(ort, LV_LABEL_LONG_WRAP);
    lv_obj_align(ort, LV_ALIGN_CENTER, 0, 20);
    lv_obj_t *h = lv_label_create(box);
    lv_obj_set_style_text_font(h, klein, 0);
    lv_obj_set_style_text_color(h, lv_color_hex(0xFFCDD2), 0);
    lv_label_set_text(h, "Antippen zum Ausblenden");
    lv_obj_align(h, LV_ALIGN_BOTTOM_MID, 0, -30);
  }
  if (an) {
    lv_label_set_text(ort, ("Rauchmelder " + wo).c_str());
    lv_obj_remove_flag(box, LV_OBJ_FLAG_HIDDEN);
  } else {
    lv_obj_add_flag(box, LV_OBJ_FLAG_HIDDEN);
  }
}

}  // namespace disp

// ==================================================================================================
// Design "Plakat": eigene Funktionen – Tagesuhr, Zettel zum Draufkritzeln, Vier gewinnt
// ==================================================================================================
namespace plakat {

constexpr uint32_t TINTE = 0x141414, PAPIER = 0xF4ECDD, ROT = 0xE5341F, BLAU = 0x1F4FE0, GELB = 0xFFC800;

inline void text(lv_obj_t *l, const std::string &s) {
  if (s != lv_label_get_text(l)) lv_label_set_text(l, s.c_str());
}
inline void zeigen(lv_obj_t *o, bool an) {
  if (an != lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN)) return;
  if (an) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN);
  else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN);
}
inline void schrift(lv_obj_t *o, uint32_t c) { lv_obj_set_style_text_color(o, lv_color_hex(c), 0); }
inline void flaeche(lv_obj_t *o, uint32_t c) { lv_obj_set_style_bg_color(o, lv_color_hex(c), 0); }

// GROSSBUCHSTABEN mit Umlauten (ß wird SS)
inline std::string gross(const std::string &s) {
  std::string r;
  for (size_t i = 0; i < s.size(); i++) {
    unsigned char c = s[i], n = i + 1 < s.size() ? s[i + 1] : 0;
    if (c == 0xC3 && n == 0x9F) { r += "SS"; i++; }
    else if (c == 0xC3 && n >= 0xA0 && n <= 0xBE && n != 0xB7) { r += (char) c; r += (char) (n - 0x20); i++; }
    else r += c < 128 ? (char) toupper(c) : (char) c;
  }
  return r;
}

// "2026-12-25T07:03:12.5+00:00" -> Sekunden seit 1970 (0 = nicht lesbar)
inline time_t iso(const std::string &s) {
  int y, m, d, h, mi, se;
  if (sscanf(s.c_str(), "%d-%d-%d%*c%d:%d:%d", &y, &m, &d, &h, &mi, &se) != 6) return 0;
  int yy = m <= 2 ? y - 1 : y, era = yy / 400, yoe = yy - era * 400, doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  long tage = era * 146097L + yoe * 365 + yoe / 4 - yoe / 100 + doy - 719468L;
  long zone = 0;
  size_t p = s.find_first_of("+-", 19);
  if (p != std::string::npos && s.size() >= p + 6) zone = (atoi(s.substr(p + 1, 2).c_str()) * 60 + atoi(s.substr(p + 4, 2).c_str())) * 60L * (s[p] == '-' ? -1 : 1);
  return (time_t) tage * 86400 + h * 3600 + mi * 60 + se - zone;
}
// Uhrzeit als Kommazahl (13,5 = 13:30 Uhr), NAN = unbekannt
inline float stunde(time_t t) {
  if (t == 0) return NAN;
  auto l = esphome::ESPTime::from_epoch_local(t);
  return l.hour + l.minute / 60.0f;
}

// Überschrift über mehrere Zeilen: nimmt die größte Schrift, in die jedes Wort und der ganze Text passt.
// oben = Oberkante der Großbuchstaben; die Zeilen stehen enger als von der Schrift vorgesehen (Plakat-Satz)
inline void passend(lv_obj_t *l, const std::string &s, int oben, int w, int h, std::initializer_list<std::pair<int, const lv_font_t *>> schriften) {
  if (s == lv_label_get_text(l)) return;
  for (auto &f : schriften) {
    int enger = -f.first * 4 / 10;
    lv_point_t p;
    int breit = 0;
    for (auto &wort : disp::teile(s, ' ')) {
      lv_text_get_size(&p, wort.c_str(), f.second, 0, enger, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
      breit = std::max<int>(breit, p.x);
    }
    lv_text_get_size(&p, s.c_str(), f.second, 0, enger, w, LV_TEXT_FLAG_NONE);
    bool letzte = &f == schriften.end() - 1;
    if (!letzte && (breit > w || p.y - f.first * 45 / 100 > h)) continue;
    lv_obj_set_style_text_font(l, f.second, 0);
    lv_obj_set_style_text_line_space(l, enger, 0);
    lv_obj_set_y(l, oben - f.first * 31 / 100);
    lv_obj_set_height(l, h + f.first * 45 / 100);
    break;
  }
  lv_label_set_text(l, s.c_str());
}

// Wörter der unteren Zeile: aktives Wort kräftig, die anderen blasser
inline void nav(std::initializer_list<lv_obj_t *> worte, int aktiv, uint32_t farbe) {
  int k = 0;
  for (lv_obj_t *b : worte) {
    lv_obj_t *l = lv_obj_get_child(b, 0), *strich = lv_obj_get_child(b, 1);
    schrift(l, farbe);
    lv_obj_set_style_text_opa(l, k == aktiv ? LV_OPA_COVER : 140, 0);
    flaeche(strich, farbe);
    zeigen(strich, k == aktiv);
    k++;
  }
}

// ---------- Tagesuhr: ein Ring = 24 Stunden, Mittag oben, Mitternacht unten
struct Tag {
  std::vector<float> strom;                     // letzte 24 h in 10-min-Schritten, neuester Wert zuletzt
  std::vector<std::pair<float, float>> regen;   // Stunde, mm (je 3 h)
  std::vector<float> termine;                   // Uhrzeiten von heute
  float auf = NAN, unter = NAN, jetzt = NAN, timer = NAN;
  bool nacht = false;
};
inline void tagesuhr(lv_obj_t *cv, int B, const lv_font_t *f, const Tag &t) {
  const uint32_t grund = t.nacht ? TINTE : PAPIER, tinte = t.nacht ? PAPIER : TINTE;
  const float M = B / 2.0f;
  auto winkel = [](float h) { return 270.0f + (h - 12) * 15; };
  auto punkt = [&](float h, float r, float &x, float &y) { float w = winkel(h) * (float) M_PI / 180; x = M + r * cosf(w); y = M + r * sinf(w); };
  lv_canvas_fill_bg(cv, lv_color_hex(grund), LV_OPA_COVER);
  lv_layer_t L;
  disp::ebene_start(cv, &L);
  auto bogen = [&](float von, float bis, float r, float breite, uint32_t farbe) {
    lv_draw_arc_dsc_t d;
    lv_draw_arc_dsc_init(&d);
    d.center.x = (int32_t) M; d.center.y = (int32_t) M;
    d.radius = (uint16_t) r; d.width = (int32_t) breite;
    d.color = lv_color_hex(farbe);
    if (bis - von >= 24) { d.start_angle = 0; d.end_angle = 360; }
    else { d.start_angle = fmodf(winkel(von) + 720, 360); d.end_angle = fmodf(winkel(bis) + 720, 360); }
    lv_draw_arc(&L, &d);
    disp::paket(&L);
  };
  auto strich = [&](float h, float r1, float r2, uint32_t farbe, int breite) {
    float x1, y1, x2, y2;
    punkt(h, r1, x1, y1); punkt(h, r2, x2, y2);
    lv_draw_line_dsc_t d;
    lv_draw_line_dsc_init(&d);
    d.color = lv_color_hex(farbe); d.width = breite;
    d.p1.x = x1; d.p1.y = y1; d.p2.x = x2; d.p2.y = y2;
    lv_draw_line(&L, &d);
    disp::paket(&L);
  };
  // Nacht dunkel, Tag gelb
  const float R = M - 4;
  bogen(0, 24, R, 26, t.nacht ? 0x3C3A36 : TINTE);
  if (!std::isnan(t.auf) && !std::isnan(t.unter)) bogen(t.auf, t.unter, R, 26, GELB);
  for (int h = 0; h < 24; h++) if (h % 6) strich(h, R - 27, R + 1, grund, 3);
  // Zahlen 0/6/12/18 im Ring
  static const char *zahl[] = {"0", "6", "12", "18"};
  for (int i = 0; i < 4; i++) {
    float x, y;
    punkt(i * 6, R - 13, x, y);
    lv_draw_rect_dsc_t r;
    lv_draw_rect_dsc_init(&r);
    r.bg_color = lv_color_hex(grund);
    lv_area_t a = {(int32_t) x - 18, (int32_t) y - 15, (int32_t) x + 17, (int32_t) y + 15};
    lv_draw_rect(&L, &r, &a);
    lv_draw_label_dsc_t d;
    lv_draw_label_dsc_init(&d);
    d.font = f; d.color = lv_color_hex(tinte); d.align = LV_TEXT_ALIGN_CENTER; d.text = zahl[i];
    int32_t hoch = lv_font_get_line_height(f);
    lv_area_t b = {(int32_t) x - 24, (int32_t) y - hoch / 2, (int32_t) x + 23, (int32_t) y + hoch / 2 + 2};
    lv_draw_label(&L, &d, &b);
    disp::paket(&L);
  }
  // Stromverbrauch der letzten 24 Stunden: je 20 Minuten ein Strich, an der Uhrzeit, zu der er war
  if (!std::isnan(t.jetzt) && !t.strom.empty()) {
    float max = 800;
    for (float w : t.strom) if (!std::isnan(w)) max = std::max(max, fabsf(w));
    int n = std::min<int>(144, t.strom.size());
    for (int i = 0; i + 1 < n; i += 2) {
      float a = t.strom[t.strom.size() - n + i], b = t.strom[t.strom.size() - n + i + 1];
      if (std::isnan(a)) a = b;
      if (std::isnan(b)) b = a;
      if (std::isnan(a)) continue;
      float w = (a + b) / 2, h = t.jetzt - (n - i - 1) / 6.0f;
      strich(h, R - 78, R - 78 + 4 + 40 * fabsf(w) / max, w < 0 ? 0x12A05C : tinte, 5);
    }
  }
  // Regen der nächsten Stunden innen, je dicker desto mehr
  for (auto &r : t.regen) if (r.second > 0.05f) bogen(r.first, r.first + 2.9f, R - 83, 3 + std::min(6.0f, r.second * 3), t.nacht ? 0x6C92FF : BLAU);
  // Termine mit Uhrzeit als rote Punkte, laufender Küchen-Timer als roter Bogen, Zeiger
  if (!std::isnan(t.timer) && !std::isnan(t.jetzt)) bogen(t.jetzt, t.timer, R - 30, 12, ROT);
  for (float h : t.termine) {
    float x, y;
    punkt(h, R - 13, x, y);
    lv_draw_rect_dsc_t r;
    lv_draw_rect_dsc_init(&r);
    r.radius = LV_RADIUS_CIRCLE; r.bg_color = lv_color_hex(ROT); r.border_color = lv_color_hex(grund); r.border_width = 3;
    lv_area_t a = {(int32_t) x - 12, (int32_t) y - 12, (int32_t) x + 12, (int32_t) y + 12};
    lv_draw_rect(&L, &r, &a);
    disp::paket(&L);
  }
  if (!std::isnan(t.jetzt)) strich(t.jetzt, R - 86, R + 4, ROT, 7);
  disp::ebene_ende(cv, &L);
}

// Netzleistung der letzten 24 Stunden als Balken bis an den unteren Rand; Einspeisung grün, der neueste Balken rot
inline void strombalken(lv_obj_t *cv, int W, int H, const std::vector<float> &v, uint32_t grund) {
  lv_canvas_fill_bg(cv, lv_color_hex(grund), LV_OPA_COVER);
  lv_layer_t L;
  disp::ebene_start(cv, &L);
  float max = 500;
  for (float w : v) if (!std::isnan(w)) max = std::max(max, fabsf(w));
  const int n = 72, ab = (int) v.size() - n * 2;   // je Balken 20 Minuten
  for (int i = 0; i < n; i++) {
    float s = 0; int k = 0;
    for (int j = ab + i * 2; j < ab + i * 2 + 2; j++) if (j >= 0 && j < (int) v.size() && !std::isnan(v[j])) { s += v[j]; k++; }
    if (!k) continue;
    s /= k;
    lv_draw_rect_dsc_t r;
    lv_draw_rect_dsc_init(&r);
    r.bg_color = lv_color_hex(i == n - 1 ? ROT : s < 0 ? 0x0B7A48 : TINTE);
    lv_area_t a = {i * W / n, H - std::max(3, (int) (fabsf(s) / max * H)), (i + 1) * W / n - 4, H - 1};
    lv_draw_rect(&L, &r, &a);
    disp::paket(&L);
  }
  disp::ebene_ende(cv, &L);
}

// ---------- Zettel: mit dem Finger schreiben. Die Striche werden als Punkte gemerkt und überstehen einen Neustart
constexpr uint32_t ZETTEL_GRUND = 0xFFF0A3;
inline const uint32_t *stifte() { static const uint32_t S[] = {0x141414, 0xE5341F, 0x1F4FE0, 0x0E8A50, 0xFF6FB0, ZETTEL_GRUND}; return S; }
constexpr int RADIERER = 5, PUNKTE = 2600;

struct Blatt {   // je Punkt 3 Byte: x (10 Bit), y (9), Stift (3), Strichanfang (1)
  uint16_t n;
  uint16_t frei;
  uint8_t p[PUNKTE * 3];
};
struct Zettel {
  lv_obj_t *cv = nullptr;
  Blatt *b = nullptr;
  int stift = 0, lx = -1, ly = -1;
  int vorher = 0;           // so viele Punkte waren da, bevor alles weggewischt wurde (ZURÜCK holt sie wieder)
  uint32_t geaendert = 0;   // millis() der letzten Änderung, 0 = gespeichert
  esphome::ESPPreferenceObject speicher;
};
inline Zettel &zettel() { static Zettel z; return z; }

// Strich mit weichem Rand direkt ins Bild; danach nur dieses Stück neu zeigen
inline void z_strich(int x1, int y1, int x2, int y2, int stift, bool zeigen_) {
  auto &z = zettel();
  lv_draw_buf_t *bild = lv_canvas_get_draw_buf(z.cv);
  const int W = bild->header.w, H = bild->header.h;
  const float r = stift == RADIERER ? 17 : 3.2f;
  const uint32_t c = stifte()[stift];
  const int cr = (c >> 16) & 255, cg = (c >> 8) & 255, cb = c & 255;
  int ax = std::max<int>(0, std::min(x1, x2) - r - 2), ay = std::max<int>(0, std::min(y1, y2) - r - 2);
  int bx = std::min<int>(W - 1, std::max(x1, x2) + r + 2), by = std::min<int>(H - 1, std::max(y1, y2) + r + 2);
  float dx = x2 - x1, dy = y2 - y1, l2 = dx * dx + dy * dy;
  for (int y = ay; y <= by; y++) {
    auto *zeile = (uint16_t *) (bild->data + y * bild->header.stride);
    for (int x = ax; x <= bx; x++) {
      float t = l2 > 0 ? std::max(0.0f, std::min(1.0f, ((x - x1) * dx + (y - y1) * dy) / l2)) : 0;
      float ex = x - (x1 + t * dx), ey = y - (y1 + t * dy), d2 = ex * ex + ey * ey;
      if (d2 > (r + 0.5f) * (r + 0.5f)) continue;
      float a = std::min(1.0f, r + 0.5f - sqrtf(d2));
      uint16_t v = zeile[x];
      int pr = (v >> 11) << 3, pg = ((v >> 5) & 63) << 2, pb = (v & 31) << 3;
      pr += (cr - pr) * a; pg += (cg - pg) * a; pb += (cb - pb) * a;
      zeile[x] = ((pr & 0xF8) << 8) | ((pg & 0xFC) << 3) | (pb >> 3);
    }
  }
  if (zeigen_) {
    lv_area_t o;
    lv_obj_get_coords(z.cv, &o);
    lv_area_t a = {o.x1 + ax, o.y1 + ay, o.x1 + bx, o.y1 + by};
    lv_obj_invalidate_area(z.cv, &a);
  }
}
inline void z_malen() {   // ganzes Blatt aus den gemerkten Punkten
  auto &z = zettel();
  lv_canvas_fill_bg(z.cv, lv_color_hex(ZETTEL_GRUND), LV_OPA_COVER);
  int lx = 0, ly = 0;
  for (int i = 0; i < z.b->n; i++) {
    const uint8_t *q = z.b->p + i * 3;
    uint32_t v = q[0] | (q[1] << 8) | (q[2] << 16);
    int x = v & 1023, y = (v >> 10) & 511, s = (v >> 19) & 7;
    bool anfang = (v >> 22) & 1;
    if (s > RADIERER) s = 0;
    z_strich(anfang ? x : lx, anfang ? y : ly, x, y, s, false);
    lx = x; ly = y;
    if (i % 100 == 99) esphome::App.feed_wdt();
  }
  lv_obj_invalidate(z.cv);
}
inline bool z_punkt(int x, int y, bool anfang) {
  auto &z = zettel();
  if (z.b->n >= PUNKTE) return false;   // Blatt voll
  if (z.b->n == 0) z.vorher = 0;
  uint32_t v = (x & 1023) | ((y & 511) << 10) | (z.stift << 19) | ((uint32_t) anfang << 22);
  uint8_t *q = z.b->p + z.b->n++ * 3;
  q[0] = v; q[1] = v >> 8; q[2] = v >> 16;
  z.geaendert = esphome::millis() | 1;
  return true;
}
inline void z_ereignis(lv_event_t *e) {
  auto &z = zettel();
  auto code = lv_event_get_code(e);
  if (code == LV_EVENT_RELEASED || code == LV_EVENT_PRESS_LOST) { z.lx = -1; return; }
  lv_point_t p;
  lv_indev_get_point(lv_indev_active(), &p);
  lv_area_t o;
  lv_obj_get_coords(z.cv, &o);
  int x = std::max<int>(0, std::min<int>(p.x - o.x1, lv_area_get_width(&o) - 1)), y = std::max<int>(0, std::min<int>(p.y - o.y1, lv_area_get_height(&o) - 1));
  bool anfang = code == LV_EVENT_PRESSED || z.lx < 0;
  if (!anfang && abs(x - z.lx) + abs(y - z.ly) < 4) return;
  if (!z_punkt(x, y, anfang)) return;
  z_strich(anfang ? x : z.lx, anfang ? y : z.ly, x, y, z.stift, true);
  z.lx = x; z.ly = y;
}
inline void z_start(lv_obj_t *cv) {
  auto &z = zettel();
  z.cv = cv;
  esphome::RAMAllocator<Blatt> platz;
  z.b = platz.allocate(1);
  z.speicher = esphome::global_preferences->make_preference<Blatt>(0x5A455454, true);
  if (!z.speicher.load(z.b) || z.b->n > PUNKTE) z.b->n = 0;
  lv_obj_add_flag(cv, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_remove_flag(cv, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_remove_flag(cv, LV_OBJ_FLAG_GESTURE_BUBBLE);
  for (auto c : {LV_EVENT_PRESSED, LV_EVENT_PRESSING, LV_EVENT_RELEASED, LV_EVENT_PRESS_LOST}) lv_obj_add_event_cb(cv, z_ereignis, c, nullptr);
  z_malen();
}
inline void z_zurueck() {   // letzten Strich wegnehmen; auf leerem Blatt: "Alles weg" rückgängig machen
  auto &z = zettel();
  if (z.b->n == 0) { z.b->n = z.vorher; z.vorher = 0; z.geaendert = esphome::millis() | 1; z_malen(); return; }
  while (z.b->n > 0) {
    z.b->n--;
    if ((z.b->p[z.b->n * 3 + 2] >> 6) & 1) break;
  }
  z.geaendert = esphome::millis() | 1;
  z_malen();
}
inline void z_leeren() {
  auto &z = zettel();
  if (z.b->n) z.vorher = z.b->n;
  z.b->n = 0;
  z.geaendert = esphome::millis() | 1;
  z_malen();
}
inline void z_sichern(bool sofort) {
  auto &z = zettel();
  if (z.geaendert == 0 || (!sofort && esphome::millis() - z.geaendert < 4000)) return;
  z.speicher.save(z.b);
  z.geaendert = 0;
}

// ---------- Vier gewinnt: zu zweit oder gegen das Haus
constexpr int ZELLE = 66, RAND = 8;
struct Vier {
  uint8_t f[7][6] = {};      // Spalte, Zeile von unten; 0 = leer, 1 = Rot, 2 = Gelb
  int dran = 1, sieger = 0, zuege = 0;   // sieger 3 = unentschieden
  int punkte[3] = {};
  bool haus = true;          // Gelb spielt das Haus
  int fall_s = -1, fall_z = 0, fall_y = 0;   // fallender Stein
  uint32_t haus_ab = 0;      // ab wann das Haus zieht (0 = nicht)
  bool reihe[7][6] = {};     // die vier Steine des Siegers
  lv_obj_t *o = nullptr;
  bool neu = true;           // Beschriftung rechts auffrischen
};
inline Vier &vier() { static Vier v; return v; }

inline int v_frei(const uint8_t f[7][6], int s) { for (int z = 0; z < 6; z++) if (!f[s][z]) return z; return -1; }
inline bool v_vier(const uint8_t f[7][6], int s, int z, int wer, bool (*reihe)[6] = nullptr) {
  static const int R[4][2] = {{1, 0}, {0, 1}, {1, 1}, {1, -1}};
  for (auto &r : R) {
    int a = 0, b = 0;
    while (s + (a + 1) * r[0] < 7 && z + (a + 1) * r[1] < 6 && z + (a + 1) * r[1] >= 0 && f[s + (a + 1) * r[0]][z + (a + 1) * r[1]] == wer) a++;
    while (s - (b + 1) * r[0] >= 0 && z - (b + 1) * r[1] < 6 && z - (b + 1) * r[1] >= 0 && f[s - (b + 1) * r[0]][z - (b + 1) * r[1]] == wer) b++;
    if (a + b >= 3) {
      if (reihe) for (int i = -b; i <= a; i++) reihe[s + i * r[0]][z + i * r[1]] = true;
      return true;
    }
  }
  return false;
}
// Suche einige Züge voraus; Ergebnis aus Sicht von wer (je früher der Sieg, desto höher)
inline int v_suche(uint8_t f[7][6], int wer, int tiefe, int alpha, int beta) {
  static const int FOLGE[] = {3, 2, 4, 1, 5, 0, 6};
  bool geht = false;
  for (int s : FOLGE) {
    int z = v_frei(f, s);
    if (z < 0) continue;
    geht = true;
    if (v_vier(f, s, z, wer)) return 100 + tiefe;
  }
  if (!geht || tiefe == 0) return 0;
  for (int s : FOLGE) {
    int z = v_frei(f, s);
    if (z < 0) continue;
    f[s][z] = wer;
    int w = -v_suche(f, 3 - wer, tiefe - 1, -beta, -alpha);
    f[s][z] = 0;
    if (w > alpha) alpha = w;
    if (alpha >= beta) break;
  }
  return alpha;
}
inline int v_zug_haus() {
  auto &v = vier();
  uint8_t f[7][6];
  memcpy(f, v.f, sizeof(f));
  int best = -1, wert = -1000;
  for (int s = 0; s < 7; s++) {
    int z = v_frei(f, s);
    if (z < 0) continue;
    int w;
    if (v_vier(f, s, z, 2)) w = 500;
    else { f[s][z] = 2; w = -v_suche(f, 1, 5, -1000, 1000); f[s][z] = 0; }
    w = w * 10 + 3 - abs(s - 3) + (int) (esphome::random_uint32() % 3);   // Mitte bevorzugen, etwas Zufall
    if (w > wert) { wert = w; best = s; }
  }
  return best;
}
inline void v_setzen(int s) {
  auto &v = vier();
  if (v.sieger || v.fall_s >= 0 || s < 0 || s > 6) return;
  int z = v_frei(v.f, s);
  if (z < 0) return;
  v.fall_s = s; v.fall_z = z; v.fall_y = -1;
  lv_anim_t a;
  lv_anim_init(&a);
  lv_anim_set_var(&a, &v);
  lv_anim_set_values(&a, 0, (6 - z) * ZELLE);
  lv_anim_set_duration(&a, 120 + (6 - z) * 45);
  lv_anim_set_path_cb(&a, lv_anim_path_ease_in);
  lv_anim_set_exec_cb(&a, [](void *p, int32_t y) {
    auto *v = (Vier *) p;
    v->fall_y = y;
    lv_area_t o;
    lv_obj_get_coords(v->o, &o);
    lv_area_t a = {o.x1 + RAND + v->fall_s * ZELLE, o.y1, o.x1 + RAND + (v->fall_s + 1) * ZELLE, o.y2};
    lv_obj_invalidate_area(v->o, &a);
  });
  lv_anim_set_completed_cb(&a, [](lv_anim_t *an) {
    auto &v = vier();
    int s = v.fall_s, z = v.fall_z;
    v.f[s][z] = v.dran;
    v.fall_s = -1;
    v.zuege++;
    if (v_vier(v.f, s, z, v.dran, v.reihe)) { v.sieger = v.dran; v.punkte[v.dran]++; }
    else if (v.zuege == 42) v.sieger = 3;
    else {
      v.dran = 3 - v.dran;
      if (v.haus && v.dran == 2) v.haus_ab = (esphome::millis() + 450) | 1;
    }
    v.neu = true;
    lv_obj_invalidate(v.o);
  });
  lv_anim_start(&a);
}
inline void v_neu() {
  auto &v = vier();
  if (v.fall_s >= 0) return;
  memset(v.f, 0, sizeof(v.f));
  memset(v.reihe, 0, sizeof(v.reihe));
  // der Verlierer fängt an
  v.dran = v.sieger == 1 ? 2 : 1;
  v.sieger = v.zuege = 0;
  v.haus_ab = v.haus && v.dran == 2 ? (esphome::millis() + 600) | 1 : 0;
  v.neu = true;
  lv_obj_invalidate(v.o);
}
inline void v_malen(lv_event_t *e) {
  auto &v = vier();
  lv_layer_t *L = lv_event_get_layer(e);
  lv_area_t o;
  lv_obj_get_coords(v.o, &o);
  lv_draw_rect_dsc_t r;
  lv_draw_rect_dsc_init(&r);
  r.bg_color = lv_color_hex(BLAU);
  r.radius = 22;
  lv_draw_rect(L, &r, &o);
  const lv_area_t &sicht = L->_clip_area;
  auto stein = [&](int s, int y, uint32_t farbe, bool ring) {
    int x = o.x1 + RAND + s * ZELLE + 5;
    lv_area_t a = {x, y, x + ZELLE - 11, y + ZELLE - 11};
    if (a.x2 < sicht.x1 || a.x1 > sicht.x2 || a.y2 < sicht.y1 || a.y1 > sicht.y2) return;
    lv_draw_rect_dsc_t c;
    lv_draw_rect_dsc_init(&c);
    c.radius = LV_RADIUS_CIRCLE;
    c.bg_color = lv_color_hex(farbe);
    if (ring) { c.border_width = 7; c.border_color = lv_color_hex(0xFFFFFF); }
    lv_draw_rect(L, &c, &a);
  };
  const uint32_t F[] = {PAPIER, ROT, GELB};
  for (int s = 0; s < 7; s++)
    for (int z = 0; z < 6; z++) stein(s, o.y1 + RAND + (5 - z) * ZELLE + 5, F[v.f[s][z]], v.reihe[s][z]);
  if (v.fall_s >= 0 && v.fall_y >= 0) stein(v.fall_s, o.y1 + RAND + 5 + v.fall_y - ZELLE, F[v.dran], false);
}
inline void v_start(lv_obj_t *o) {
  auto &v = vier();
  v.o = o;
  lv_obj_remove_flag(o, LV_OBJ_FLAG_GESTURE_BUBBLE);
  lv_obj_add_event_cb(o, v_malen, LV_EVENT_DRAW_MAIN, nullptr);
  lv_obj_add_event_cb(o, [](lv_event_t *e) {
    auto &v = vier();
    if (v.sieger) { v_neu(); return; }
    if (v.haus && v.dran == 2) return;
    lv_point_t p;
    lv_indev_get_point(lv_indev_active(), &p);
    lv_area_t o;
    lv_obj_get_coords(v.o, &o);
    v_setzen((p.x - o.x1 - RAND) / ZELLE);
  }, LV_EVENT_PRESSED, nullptr);
}

}  // namespace plakat
