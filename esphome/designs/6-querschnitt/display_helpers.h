// Hilfsfunktionen fuer das Wohnzimmer-Display: Verlaufsgraphen auf LVGL-Canvas zeichnen,
// Listen aus Home Assistant zerlegen, Wetterzustand -> Symbol/Text.
#pragma once
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <string>
#include <initializer_list>
#include <vector>
#include "lvgl.h"
#include "esphome/core/hal.h"
#include "esphome/core/helpers.h"
#include "esphome/core/application.h"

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

// Taste einfärben; auf hellen Farben (Gelb, Orange, Grün) wird die Schrift dunkel, sonst ist sie schlecht lesbar
inline void taste(lv_obj_t *b, uint32_t farbe) {
  static const uint32_t DUNKEL = 0x0C111D, HELL = 0xEEF2F8;
  lv_obj_set_style_bg_color(b, lv_color_hex(farbe), 0);
  int helligkeit = (((farbe >> 16) & 255) * 30 + ((farbe >> 8) & 255) * 59 + (farbe & 255) * 11) / 100;
  for (uint32_t i = 0; i < lv_obj_get_child_count(b); i++) {
    lv_obj_t *t = lv_obj_get_child(b, i);
    if (helligkeit > 140) lv_obj_set_style_text_color(t, lv_color_hex(DUNKEL), 0);
    else if (lv_color_eq(lv_obj_get_style_text_color(t, LV_PART_MAIN), lv_color_hex(DUNKEL)))
      lv_obj_set_style_text_color(t, lv_color_hex(HELL), 0);
  }
}

// Kachel mit Zustand (Kinder: Symbol, Name, Zustand): an = volle Farbe mit passender Schrift, aus = graue Karte
inline void kachel(lv_obj_t *b, bool an, uint32_t farbe) {
  uint32_t f = an ? farbe : 0x182031;
  bool hell = (((f >> 16) & 255) * 30 + ((f >> 8) & 255) * 59 + (f & 255) * 11) / 100 > 140;
  lv_obj_set_style_bg_color(b, lv_color_hex(f), 0);
  for (uint32_t i = 0; i < lv_obj_get_child_count(b); i++)
    lv_obj_set_style_text_color(lv_obj_get_child(b, i), lv_color_hex(hell ? 0x0C111D : an || i == 1 ? 0xEEF2F8 : 0x9AA5BC), 0);
}

// Leiste links: auf der Startseite ausgeblendet, sonst aktiver Bereich bernsteinfarben
inline void leiste(std::initializer_list<lv_obj_t *> tasten, int aktiv) {
  int k = 0;
  for (lv_obj_t *b : tasten) {
    bool an = k++ == aktiv;
    if (aktiv == 0) lv_obj_add_flag(b, LV_OBJ_FLAG_HIDDEN);
    else lv_obj_remove_flag(b, LV_OBJ_FLAG_HIDDEN);
    lv_obj_set_state(b, LV_STATE_CHECKED, an);
    lv_obj_set_style_bg_color(b, lv_color_hex(0x222B3E), LV_STATE_CHECKED);
    lv_obj_set_style_text_color(lv_obj_get_child(b, 0), lv_color_hex(an ? 0xFFB547 : 0x9AA5BC), 0);
  }
}

struct Spanne {
  float lo = NAN, hi = NAN;
  bool ok() const { return !std::isnan(lo); }
};

inline Spanne min_max(const std::vector<float> &v) {
  Spanne s;
  for (float x : v) {
    if (std::isnan(x)) continue;
    if (std::isnan(s.lo) || x < s.lo) s.lo = x;
    if (std::isnan(s.hi) || x > s.hi) s.hi = x;
  }
  return s;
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

inline void linie(lv_layer_t *L, float x1, float y1, float x2, float y2, uint32_t farbe, int breite,
                  lv_opa_t opa = LV_OPA_COVER, int strich = 0) {
  lv_draw_line_dsc_t d;
  lv_draw_line_dsc_init(&d);
  d.color = lv_color_hex(farbe);
  d.width = breite;
  d.opa = opa;
  d.round_start = d.round_end = breite > 1;
  d.dash_width = strich;
  d.dash_gap = strich;
  d.p1.x = x1; d.p1.y = y1; d.p2.x = x2; d.p2.y = y2;
  lv_draw_line(L, &d);
  paket(L);
}

inline void raster(lv_layer_t *L, int W, int H, int teile_y) {
  for (int k = 1; k < teile_y; k++) {
    int y = H * k / teile_y;
    linie(L, 0, y, W - 1, y, 0x2C3650, 1, LV_OPA_COVER, 4);
  }
}

// Verlauf als Linie mit zarter Flaeche darunter, rechtsbuendig (letzter Wert = rechter Rand).
// n = Anzahl Werte fuer die volle Breite, min_spanne = kleinste y-Spanne (sonst wirkt Rauschen riesig).
// ab_null = y-Achse beginnt bei 0 (fuer Leistungen), sonst automatisch um min..max.
inline Spanne zeichne_linie(lv_obj_t *cv, int W, int H, const std::vector<float> &alle, int n, uint32_t farbe,
                            uint32_t bg, float min_spanne, int raster_y, bool ab_null = false) {
  std::vector<float> v(alle.size() > (size_t) n ? alle.end() - n : alle.begin(), alle.end());
  lv_canvas_fill_bg(cv, lv_color_hex(bg), LV_OPA_COVER);
  Spanne s = min_max(v);
  lv_layer_t L;
  ebene_start(cv, &L);
  if (raster_y > 1) raster(&L, W, H, raster_y);
  if (s.ok()) {
    float lo = s.lo, hi = s.hi;
    if (ab_null) {
      lo = 0;
      hi = fmaxf(hi, min_spanne) * 1.1f;
    } else {
      if (hi - lo < min_spanne) {
        float m = (hi + lo) / 2;
        lo = m - min_spanne / 2;
        hi = m + min_spanne / 2;
      }
      float pad = (hi - lo) * 0.12f;
      lo -= pad;
      hi += pad;
    }
    int off = n - (int) v.size();
    auto X = [&](int k) { return (float) (k + off) * (W - 1) / (n - 1); };
    auto Y = [&](float w) { return (H - 1) - (w - lo) / (hi - lo) * (H - 3) - 1; };
    for (size_t k = 0; k + 1 < v.size(); k++) {
      if (std::isnan(v[k]) || std::isnan(v[k + 1])) continue;
      float xa = X(k), xb = X(k + 1), ya = Y(v[k]), yb = Y(v[k + 1]);
      for (int x = (int) ceilf(xa); x < (int) ceilf(xb); x++) {  // Flaeche spaltenweise
        float y = ya + (yb - ya) * (x - xa) / (xb - xa);
        linie(&L, x, y, x, H - 1, farbe, 1, LV_OPA_20);
      }
    }
    for (size_t k = 0; k + 1 < v.size(); k++) {
      if (std::isnan(v[k]) || std::isnan(v[k + 1])) continue;
      linie(&L, X(k), Y(v[k]), X(k + 1), Y(v[k + 1]), farbe, 3);
    }
    if (!v.empty() && !std::isnan(v.back())) {  // Punkt am aktuellen Wert
      lv_draw_arc_dsc_t a;
      lv_draw_arc_dsc_init(&a);
      a.color = lv_color_hex(farbe);
      a.center.x = (int32_t) X(v.size() - 1);
      a.center.y = (int32_t) Y(v.back());
      a.radius = 4;
      a.width = 4;
      a.start_angle = 0;
      a.end_angle = 360;
      lv_draw_arc(&L, &a);
      paket(&L);
    }
  }
  ebene_ende(cv, &L);
  return s;
}

// die letzten n Werte einer Liste
inline std::vector<float> letzte(const std::vector<float> &v, int n) {
  return std::vector<float>(v.size() > (size_t) n ? v.end() - n : v.begin(), v.end());
}

// Leistungswerte (W, je Wert ein Zeitabschnitt von h Stunden) -> Energie in kWh, getrennt nach
// positiv (Bezug) und negativ (Einspeisung)
struct Energie {
  float bezug = 0, einsp = 0;
  bool ok = false;
};
inline Energie energie(const std::vector<float> &v, float h) {
  Energie e;
  for (float x : v) {
    if (std::isnan(x)) continue;
    e.ok = true;
    if (x > 0) e.bezug += x * h / 1000.0f;
    else e.einsp -= x * h / 1000.0f;
  }
  return e;
}

// je k Werte zu ihrem Mittel zusammenfassen (vom neuesten aus), fehlende zählen nicht
inline std::vector<float> gruppiere(const std::vector<float> &v, int k) {
  std::vector<float> g;
  for (int e = v.size(); e > 0; e -= k) {
    float s = 0;
    int n = 0;
    for (int i = std::max(0, e - k); i < e; i++)
      if (!std::isnan(v[i])) { s += v[i]; n++; }
    g.push_back(n ? s / n : NAN);
  }
  std::reverse(g.begin(), g.end());
  return g;
}

// Netzleistung als Balken: positiv (Bezug) nach oben, negativ (Einspeisung) nach unten.
inline Spanne zeichne_balken(lv_obj_t *cv, int W, int H, const std::vector<float> &alle, int n, uint32_t c_pos,
                             uint32_t c_neg, uint32_t bg) {
  std::vector<float> v(alle.size() > (size_t) n ? alle.end() - n : alle.begin(), alle.end());
  lv_canvas_fill_bg(cv, lv_color_hex(bg), LV_OPA_COVER);
  Spanne echt = min_max(v);
  v = gruppiere(v, 2);
  n /= 2;
  Spanne s = min_max(v);
  lv_layer_t L;
  ebene_start(cv, &L);
  raster(&L, W, H, 4);
  float hi = s.ok() ? fmaxf(s.hi, 300.0f) : 1000.0f;
  float lo = s.ok() ? fminf(s.lo, 0.0f) : 0.0f;
  hi += (hi - lo) * 0.06f;
  auto Y = [&](float w) { return (int) ((H - 1) - (w - lo) / (hi - lo) * (H - 1)); };
  int y0 = Y(0);
  int off = n - (int) v.size();
  lv_draw_rect_dsc_t r;
  lv_draw_rect_dsc_init(&r);
  r.radius = W / n > 6 ? 3 : 1;
  int luecke = W / n > 6 ? 3 : 2;   // schmales Bild: schmale Lücken
  for (size_t k = 0; k < v.size(); k++) {
    if (std::isnan(v[k])) continue;
    int x1 = (int) ((k + off) * W / n), x2 = (int) ((k + off + 1) * W / n) - luecke;
    if (x2 < x1) x2 = x1;
    int y = Y(v[k]);
    lv_area_t a;
    a.x1 = x1; a.x2 = x2;
    a.y1 = y < y0 ? y : y0;
    a.y2 = y < y0 ? y0 : y;
    if (a.y2 - a.y1 < 1) a.y1 = a.y2 - 1;
    r.bg_color = lv_color_hex(k + 1 == v.size() ? 0xEEF2F8 : v[k] >= 0 ? c_pos : c_neg);
    lv_draw_rect(&L, &r, &a);
    paket(&L);
  }
  linie(&L, 0, y0, W - 1, y0, 0x4A5672, 1);
  ebene_ende(cv, &L);
  return echt;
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

// Waagrechter Balken: Anteil jedes Geraets am Verbrauch jetzt (erster Wert je Geraet)
inline void zeichne_anteile(lv_obj_t *cv, int W, int H, const std::vector<Geraet> &g, uint32_t bg) {
  lv_canvas_fill_bg(cv, lv_color_hex(bg), LV_OPA_COVER);
  float summe = 0;
  for (auto &x : g)
    if (!x.werte.empty() && x.werte[0] > 0) summe += x.werte[0];
  lv_layer_t L;
  ebene_start(cv, &L);
  lv_draw_rect_dsc_t r;
  lv_draw_rect_dsc_init(&r);
  r.radius = H / 3;
  if (summe <= 0) {
    lv_area_t a = {0, 0, W - 1, H - 1};
    r.bg_color = lv_color_hex(0x2C3650);
    lv_draw_rect(&L, &r, &a);
  }
  float pos = 0;
  for (auto &x : g) {
    if (summe <= 0 || x.werte.empty() || !(x.werte[0] > 0)) continue;
    int x1 = (int) (pos / summe * W);
    pos += x.werte[0];
    int x2 = (int) (pos / summe * W) - 4;
    if (x2 < x1 + 1) x2 = x1 + 1;
    lv_area_t a = {x1, 0, x2, H - 1};
    r.bg_color = lv_color_hex(x.farbe);
    lv_draw_rect(&L, &r, &a);
    paket(&L);
  }
  ebene_ende(cv, &L);
}

// Verlauf als gestapelte Balken (erstes Geraet unten), rechtsbuendig; negative Werte (Einspeisung) nach unten.
// Spanne = kleinste/groesste Summe der positiven Werte (Verbrauch)
inline Spanne zeichne_stapel(lv_obj_t *cv, int W, int H, const std::vector<Geraet> &alle, int n, uint32_t bg) {
  std::vector<Geraet> g;
  for (auto &x : alle) g.push_back({x.name, x.farbe, gruppiere(letzte(x.werte, n), 2)});
  n /= 2;
  lv_canvas_fill_bg(cv, lv_color_hex(bg), LV_OPA_COVER);
  auto wert = [&](const Geraet &x, int k) {  // k = 0..n-1, n-1 = neuester Wert
    int i = k - (n - (int) x.werte.size());
    return i < 0 ? NAN : x.werte[i];
  };
  std::vector<float> sum(n, NAN);
  float tief = 0;  // groesste Einspeisung (negativ)
  for (int k = 0; k < n; k++) {
    float neg = 0;
    for (auto &x : g) {
      float v = wert(x, k);
      if (std::isnan(v)) continue;
      if (v < 0) neg += v;
      else sum[k] = (std::isnan(sum[k]) ? 0 : sum[k]) + v;
    }
    tief = fminf(tief, neg);
  }
  Spanne s = min_max(sum);
  lv_layer_t L;
  ebene_start(cv, &L);
  raster(&L, W, H, 4);
  float hi = (s.ok() ? fmaxf(s.hi, 300.0f) : 1000.0f) * 1.06f;
  // Bereich unter der Nulllinie: massstabsgetreu, aber mindestens 10 Pixel, sonst sieht man kleine Einspeisung nicht
  float lo = tief < 0 ? fminf(tief * 1.06f, -hi * 10.0f / (H - 11)) : 0;
  auto Y = [&](float w) { return (int) ((H - 1) - (w - lo) / (hi - lo) * (H - 1)); };
  int y0 = Y(0);
  lv_draw_rect_dsc_t r;
  lv_draw_rect_dsc_init(&r);
  for (int k = 0; k < n; k++) {
    int x1 = k * W / n, x2 = (k + 1) * W / n - 3;
    if (x2 < x1) x2 = x1;
    float pos = 0, neg = 0;
    for (auto &x : g) {
      float v = wert(x, k);
      if (std::isnan(v) || v == 0) continue;
      int o, u;  // obere und untere Kante
      if (v > 0) {
        u = Y(pos);
        pos += v;
        o = Y(pos);
      } else {
        o = Y(neg) + 1;
        neg += v;
        u = Y(neg) + 1;
      }
      if (o >= u) continue;
      lv_area_t a = {x1, o, x2, u - 1};
      r.bg_color = lv_color_hex(x.farbe);
      lv_draw_rect(&L, &r, &a);
      paket(&L);
    }
  }
  linie(&L, 0, y0, W - 1, y0, 0x4A5672, 1);
  ebene_ende(cv, &L);
  return s;
}

// Tagesbalken (aeltester Tag links): je Balken bis zu zwei Textzeilen darueber (oben1 hell, oben2 grau)
// und eine darunter (unten, leer = keine). NAN = kein Wert (kein Balken). min_hi = kleinste Skala.
// slot: jede Grafik eigener Textspeicher, weil LVGL die Texte erst spaeter zeichnet.
inline void zeichne_tage(lv_obj_t *cv, int W, int H, const lv_font_t *font, const std::vector<float> &v,
                         const std::vector<std::string> &oben1, const std::vector<std::string> &oben2,
                         const std::vector<std::string> &unten, uint32_t farbe, uint32_t bg, float min_hi, int slot) {
  static std::vector<std::string> speicher[4][3];
  if (slot < 0 || slot > 3) return;
  speicher[slot][0] = oben1;
  speicher[slot][1] = oben2;
  speicher[slot][2] = unten;
  auto &o1 = speicher[slot][0], &o2 = speicher[slot][1], &un = speicher[slot][2];
  lv_canvas_fill_bg(cv, lv_color_hex(bg), LV_OPA_COVER);
  int n = v.size();
  if (n == 0) return;
  int zeilen_oben = (o1.empty() ? 0 : 1) + (o2.empty() ? 0 : 1);
  int top = zeilen_oben * 20 + 2, bottom = un.empty() ? H - 1 : H - 24;
  Spanne s = min_max(v);
  float hi = s.ok() ? fmaxf(s.hi, min_hi) : min_hi;
  lv_layer_t L;
  ebene_start(cv, &L);
  lv_draw_rect_dsc_t r;
  lv_draw_rect_dsc_init(&r);
  r.radius = 5;
  r.bg_color = lv_color_hex(farbe);
  for (int k = 0; k < n; k++) {
    int x1 = k * W / n, x2 = (k + 1) * W / n - 1;
    int gap = (x2 - x1) / 6 + 1;
    int y = bottom;
    if (!std::isnan(v[k]) && v[k] > 0) {
      y = bottom - (int) (v[k] / hi * (bottom - top));
      if (y > bottom - 2) y = bottom - 2;
      lv_area_t a = {x1 + gap, y, x2 - gap, bottom};
      lv_draw_rect(&L, &r, &a);
      paket(&L);
    }
    auto text = [&](const std::string &t, int ty, uint32_t c) {
      if (t.empty()) return;
      lv_draw_label_dsc_t d;
      lv_draw_label_dsc_init(&d);
      d.font = font;
      d.align = LV_TEXT_ALIGN_CENTER;
      d.color = lv_color_hex(c);
      d.text = t.c_str();
      lv_area_t ta = {x1 - 6, ty, x2 + 6, ty + 20};
      lv_draw_label(&L, &d, &ta);
      paket(&L);
    };
    int ty = y - zeilen_oben * 20 - 1;
    if (k < (int) o1.size()) text(o1[k], ty, 0xEEF2F8);
    if (k < (int) o2.size()) text(o2[k], ty + (o1.empty() ? 0 : 20), 0x9AA5BC);
    if (k < (int) un.size()) text(un[k], bottom + 3, k == n - 1 ? 0xEEF2F8 : 0x9AA5BC);
  }
  linie(&L, 0, bottom, W - 1, bottom, 0x4A5672, 1);
  ebene_ende(cv, &L);
}

// Kompressor der Waermepumpe: je Abschnitt ein Balken mit dem Anteil "an" (0..100 %, feste Skala)
// und oben eine Marke fuer jeden Abschnitt mit Kompressorstart (starts > 0).
inline void zeichne_kompressor(lv_obj_t *cv, int W, int H, const std::vector<float> &anteil_alle,
                               const std::vector<float> &starts_alle, int n, uint32_t farbe, uint32_t c_start,
                               uint32_t bg) {
  auto anteil = letzte(anteil_alle, n), starts = letzte(starts_alle, n);
  lv_canvas_fill_bg(cv, lv_color_hex(bg), LV_OPA_COVER);
  lv_layer_t L;
  ebene_start(cv, &L);
  const int top = 7;  // Platz fuer die Start-Marken
  linie(&L, 0, top, W - 1, top, 0x2C3650, 1, LV_OPA_COVER, 4);  // 100 %
  lv_draw_rect_dsc_t r;
  lv_draw_rect_dsc_init(&r);
  r.radius = 1;
  int off = n - (int) anteil.size();
  for (size_t k = 0; k < anteil.size(); k++) {
    float a = anteil[k];
    if (std::isnan(a) || a <= 0) continue;
    lv_area_t ar;
    ar.x1 = (int) ((k + off) * W / n);
    ar.x2 = (int) ((k + off + 1) * W / n) - 1;
    ar.y2 = H - 1;
    ar.y1 = H - 1 - (int) (fminf(a, 100.0f) / 100.0f * (H - 1 - top));
    if (ar.y2 - ar.y1 < 1) ar.y1 = ar.y2 - 1;
    r.bg_color = lv_color_hex(farbe);
    lv_draw_rect(&L, &r, &ar);
    paket(&L);
  }
  off = n - (int) starts.size();
  r.radius = 2;
  r.bg_color = lv_color_hex(c_start);
  for (size_t k = 0; k < starts.size(); k++) {
    if (std::isnan(starts[k]) || starts[k] < 1) continue;
    int xm = (int) ((k + off + 0.5f) * W / n);
    lv_area_t ar;
    ar.x1 = xm - 2; ar.x2 = xm + 2;
    ar.y1 = 0; ar.y2 = top - 2;
    lv_draw_rect(&L, &r, &ar);
    paket(&L);
  }
  ebene_ende(cv, &L);
}

// Summe ohne fehlende Werte
inline float summe(const std::vector<float> &v) {
  float s = 0;
  for (float x : v)
    if (!std::isnan(x)) s += x;
  return s;
}

inline const char *wetter_icon(const std::string &c) {
  if (c == "sunny") return "\U000F0599";
  if (c == "clear-night") return "\U000F0594";
  if (c == "partlycloudy") return "\U000F0595";
  if (c == "cloudy") return "\U000F0590";
  if (c == "fog") return "\U000F0591";
  if (c == "hail") return "\U000F0592";
  if (c == "lightning") return "\U000F0593";
  if (c == "lightning-rainy") return "\U000F067E";
  if (c == "pouring") return "\U000F0596";
  if (c == "rainy") return "\U000F0597";
  if (c == "snowy") return "\U000F0598";
  if (c == "snowy-rainy") return "\U000F067F";
  if (c == "windy") return "\U000F059D";
  if (c == "windy-variant") return "\U000F059E";
  return "\U000F05D6";
}

// ---------- Musik

// Sekunden mit Nachkommastellen: Uhrzeit von Home Assistant (nur ganze Sekunden) + millis() seit
// dem letzten Sekundenwechsel -> fuer Fortschrittsbalken und Songtext genau genug.
inline double jetzt_s(time_t ts) {
  static time_t letzte = 0;
  static uint32_t ms = 0;
  if (ts != letzte) {
    letzte = ts;
    ms = millis();
  }
  return (double) letzte + (millis() - ms) / 1000.0;
}

// Position im Titel in Sekunden: beim Abspielen aus dem Startzeitpunkt (Text, Unix-Sekunden),
// sonst die zuletzt gemeldete Position.
inline double musik_position(const std::string &status, const std::string &start, float pos, time_t ts) {
  if (status == "playing" && !start.empty() && ts > 0) {
    double s = strtod(start.c_str(), nullptr);
    if (s > 0) return jetzt_s(ts) - s;
  }
  return std::isnan(pos) ? 0.0 : pos;
}

inline std::string mmss(double s) {
  if (s < 0 || std::isnan(s)) s = 0;
  int x = (int) s;
  return str_sprintf("%d:%02d", x / 60, x % 60);
}

// Listen aus Home Assistant, die Tasten brauchen (Lautsprecher, Playlists)
inline std::vector<std::string> &spieler_ids() { static std::vector<std::string> v; return v; }
inline std::vector<std::string> &playlist_uris() { static std::vector<std::string> v; return v; }
inline std::vector<std::string> &playlist_namen() { static std::vector<std::string> v; return v; }
inline std::vector<std::string> &radio_uris() { static std::vector<std::string> v; return v; }

// Songtext: "[mm:ss.xx] Zeile" (synchron) oder reiner Text
struct LyrZeile {
  int ms;
  std::string text;
};
inline std::vector<LyrZeile> &songtext() { static std::vector<LyrZeile> v; return v; }

inline void songtext_laden(const std::string &s) {
  auto &v = songtext();
  v.clear();
  for (auto &zeile : teile(s, '\n')) {
    int mm, ss, cs = 0, n = 0;
    if (zeile.size() > 6 && zeile[0] == '[' && sscanf(zeile.c_str(), "[%d:%d.%d]%n", &mm, &ss, &cs, &n) >= 2 && n > 0) {
      std::string t = zeile.substr(n);
      while (!t.empty() && t[0] == ' ') t.erase(0, 1);
      while (!t.empty() && (t.back() == '\r' || t.back() == ' ')) t.pop_back();
      // Hundertstel oder Tausendstel
      int bruch = cs < 100 ? cs * 10 : cs;
      v.push_back({(mm * 60 + ss) * 1000 + bruch, t.empty() ? std::string("…") : t});
    }
  }
}

// Index der aktuellen Zeile (-1 = vor der ersten Zeile)
inline int songtext_index(double pos_s) {
  auto &v = songtext();
  int ms = (int) (pos_s * 1000) + 250;  // minimal vorauseilen, wirkt natuerlicher
  int i = -1;
  for (size_t k = 0; k < v.size() && v[k].ms <= ms; k++) i = k;
  return i;
}

inline const char *songtext_zeile(int i) {
  auto &v = songtext();
  return (i >= 0 && i < (int) v.size()) ? v[i].text.c_str() : "";
}

// ---------- Kalender (Kategorien: m Muell, g Geburtstag, s Sport, f Formel 1, r MotoGP,
// b Fußball, h Feiertag, k Familie)

inline uint32_t kat_farbe(char k) {
  switch (k) {
    case 'm': return 0xC9A58F;
    case 'g': return 0xF06292;
    case 's': return 0x74B3FF;
    case 'f': return 0xE0E0E0;
    case 'r': return 0xFFA04D;
    case 'b': return 0xFF6B6B;
    case 'h': return 0xFFD54F;
    default: return 0x81C784;
  }
}

inline const char *kat_icon(char k) {
  switch (k) {
    case 'm': return "\U000F0A7A";  // Muelltonne
    case 'g': return "\U000F00EB";  // Kuchen
    case 's': return "\U000F0538";  // Pokal
    case 'f': return "\U000F023C";  // Zielflagge
    case 'r': return "\U000F037C";  // Motorrad
    case 'b': return "\U000F04B8";  // Fussball
    case 'h': return "\U000F1056";  // Party
    default: return "\U000F00ED";   // Kalender
  }
}

// Monatsansicht: 7 Spalten (Mo-So), Tageszahl, heute als Kreis, darunter je Termin-Kategorie ein Punkt.
// monat = "Jahr;Monat;Wochentag des 1. (0 = Mo);Tage im Monat;heute", tage = "kats,kats,..." je Tag.
inline void zeichne_monat(lv_obj_t *cv, int W, int H, const lv_font_t *font, const std::string &monat,
                          const std::string &tage, uint32_t bg) {
  static char zahl[31][3];
  lv_canvas_fill_bg(cv, lv_color_hex(bg), LV_OPA_COVER);
  auto m = teile(monat, ';');
  if (m.size() < 5) return;
  int wd1 = atoi(m[2].c_str()), n = atoi(m[3].c_str()), heute = atoi(m[4].c_str());
  auto kats = teile(tage, ',');
  int cw = W / 7, ch = H / 6;
  lv_layer_t L;
  ebene_start(cv, &L);
  for (int d = 1; d <= n && d <= 31; d++) {
    int zelle = wd1 + d - 1, sx = (zelle % 7) * cw, sy = (zelle / 7) * ch;
    if (d == heute) {
      lv_draw_rect_dsc_t r;
      lv_draw_rect_dsc_init(&r);
      r.bg_color = lv_color_hex(0xFFB547);
      r.radius = LV_RADIUS_CIRCLE;
      lv_area_t a = {sx + cw / 2 - 17, sy, sx + cw / 2 + 16, sy + 33};
      lv_draw_rect(&L, &r, &a);
      paket(&L);
    }
    snprintf(zahl[d - 1], sizeof(zahl[0]), "%d", d);
    lv_draw_label_dsc_t t;
    lv_draw_label_dsc_init(&t);
    t.font = font;
    t.align = LV_TEXT_ALIGN_CENTER;
    t.text = zahl[d - 1];
    bool wochenende = zelle % 7 >= 5;
    t.color = lv_color_hex(d == heute ? 0x0C111D : d < heute ? 0x76819A : wochenende ? 0xB57BFF : 0xEEF2F8);
    lv_area_t ta = {sx, sy + 6, sx + cw - 1, sy + 30};
    lv_draw_label(&L, &t, &ta);
    paket(&L);
    std::string k = d - 1 < (int) kats.size() ? kats[d - 1] : "";
    int anzahl = k.size() > 3 ? 3 : k.size();
    for (int i = 0; i < anzahl; i++) {
      lv_draw_rect_dsc_t p;
      lv_draw_rect_dsc_init(&p);
      p.bg_color = lv_color_hex(kat_farbe(k[i]));
      p.bg_opa = d < heute ? LV_OPA_40 : LV_OPA_COVER;
      p.radius = LV_RADIUS_CIRCLE;
      int px = sx + cw / 2 - (anzahl * 9 - 3) / 2 + i * 9;
      lv_area_t a = {px, sy + 38, px + 5, sy + 43};
      lv_draw_rect(&L, &p, &a);
      paket(&L);
    }
  }
  ebene_ende(cv, &L);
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
inline int dia_index(int n, int richtung) {
  static std::vector<int> folge;   // bisher gezeigte + geplante Fotos
  static int pos = -1, anzahl = -1;
  if (n <= 0) return -1;
  if (n != anzahl) { folge.clear(); pos = -1; anzahl = n; }   // Fotos geaendert -> neu mischen
  if (richtung < 0) {
    if (pos > 0) pos--;
    return pos >= 0 ? folge[pos] : 0;
  }
  if (pos + 1 >= (int) folge.size()) {
    // neue Runde mischen; nicht mit dem gerade gezeigten Foto beginnen
    std::vector<int> runde(n);
    for (int i = 0; i < n; i++) runde[i] = i;
    for (int i = n - 1; i > 0; i--) std::swap(runde[i], runde[random_uint32() % (i + 1)]);
    if (n > 1 && !folge.empty() && runde[0] == folge.back()) std::swap(runde[0], runde[1]);
    folge.insert(folge.end(), runde.begin(), runde.end());
    // Verlauf begrenzen (Speicher): hoechstens 2 Runden bzw. 400 Eintraege behalten
    size_t grenze = std::max<size_t>(2 * n, 400);
    if (folge.size() > grenze) {
      size_t weg = folge.size() - grenze;
      folge.erase(folge.begin(), folge.begin() + weg);
      pos -= (int) weg;
      if (pos < -1) pos = -1;
    }
  }
  return folge[++pos];
}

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
// Haus-Querschnitt und Energiefluss
//
// Auf Grundlage von zwei fremden Projekten (beide MIT-Lizenz, Copyright (c) 2026 Tristan Teufel, Wortlaut in LIZENZ-fremd.txt):
//   https://github.com/firsttris/esphome-house-panel        Haus im Querschnitt: Farben, Zeichenhilfen c_*, Raumfarbe nach
//                                                           Temperatur (tint), Solarmodule, Treppe, Tür, Energie-Punkte
//   https://github.com/firsttris/esphome-energy-dashboard   Energiefluss: Kreise mit gebogenen Leitungen
// Angepasst: Maßstab 1:1 für 800x480, eigene Räume, Sonnenstand, Regen/Schnee, Möbel, Zeichnen in Häppchen
// (der ESP32-S3 ist deutlich langsamer als der ESP32-P4 der Vorlage), Energie-Punkte ohne Bilder.
// ==================================================================================================
namespace quer {

constexpr uint32_t WALL = 0x1A2131, ROOF = 0x262E40, ROOF_LINE = 0x3A4560, MAST = 0x56627C;
constexpr int BILD_W = 544, BILD_H = 480, BODEN = 338;   // Bild und Höhe des Erdbodens

inline lv_color_t C(uint32_t c) { return lv_color_hex(c); }
inline uint32_t mix(uint32_t von, uint32_t nach, float k) {
  k = std::max(0.0f, std::min(1.0f, k));
  uint32_t e = 0;
  for (int v = 16; v >= 0; v -= 8) {
    float a = (von >> v) & 255, b = (nach >> v) & 255;
    e |= (uint32_t) lroundf(a + (b - a) * k) << v;
  }
  return e;
}

// ---------- Zeichenhilfen (nach esphome-house-panel); disp::paket: nach je 32 Befehlen zeichnen lassen
inline void c_rect(lv_layer_t *l, int32_t x, int32_t y, int32_t w, int32_t h, uint32_t col, lv_opa_t opa = LV_OPA_COVER,
                   int32_t radius = 0, uint32_t border = 0, int32_t bw = 0) {
  if (w <= 0 || h <= 0) return;
  lv_draw_rect_dsc_t d;
  lv_draw_rect_dsc_init(&d);
  d.bg_color = C(col);
  d.bg_opa = opa;
  d.radius = radius;
  if (bw > 0) {
    d.border_color = C(border);
    d.border_width = bw;
    d.border_opa = LV_OPA_COVER;
  }
  lv_area_t a = {x, y, x + w - 1, y + h - 1};
  lv_draw_rect(l, &d, &a);
  disp::paket(l);
}

// Verlauf von oben nach unten, zeilenweise (LVGL-Verläufe brauchen in der ESPHome-Einstellung zusätzlichen Speicher)
inline void c_vgrad(lv_layer_t *l, int32_t x, int32_t y, int32_t w, int32_t h, uint32_t top, uint32_t bottom) {
  for (int i = 0; i < h; i += 2) c_rect(l, x, y + i, w, std::min<int32_t>(2, h - i), mix(top, bottom, (float) i / h));
}

inline void c_circle(lv_layer_t *l, float cx, float cy, float r, uint32_t col, lv_opa_t opa = LV_OPA_COVER) {
  int32_t R = std::max<int32_t>(1, lroundf(r));
  c_rect(l, lroundf(cx) - R, lroundf(cy) - R, 2 * R, 2 * R, col, opa, LV_RADIUS_CIRCLE);
}

inline void c_line(lv_layer_t *l, float x1, float y1, float x2, float y2, uint32_t col, float w, lv_opa_t opa = LV_OPA_COVER) {
  disp::linie(l, x1, y1, x2, y2, col, std::max<int>(1, lroundf(w)), opa);
}

inline void c_tri(lv_layer_t *l, float x0, float y0, float x1, float y1, float x2, float y2, uint32_t col, lv_opa_t opa = LV_OPA_COVER) {
  lv_draw_triangle_dsc_t d;
  lv_draw_triangle_dsc_init(&d);
  d.p[0].x = x0; d.p[0].y = y0;
  d.p[1].x = x1; d.p[1].y = y1;
  d.p[2].x = x2; d.p[2].y = y2;
  d.color = C(col);
  d.opa = opa;
  lv_draw_triangle(l, &d);
  disp::paket(l);
}

struct Pt { float x, y; };

inline void c_polyline(lv_layer_t *l, const std::vector<Pt> &p, uint32_t col, float w) {
  for (size_t i = 1; i < p.size(); i++) c_line(l, p[i - 1].x, p[i - 1].y, p[i].x, p[i].y, col, w);
}

// Rechteck in einem gedrehten Rahmen (Dachfläche) als Viereck
inline std::vector<Pt> rot_rect(float tx, float ty, float deg, float x, float y, float w, float h) {
  float a = deg * (float) M_PI / 180.0f, c = cosf(a), s = sinf(a);
  auto r = [&](float px, float py) { return Pt{tx + px * c - py * s, ty + px * s + py * c}; };
  return {r(x, y), r(x + w, y), r(x + w, y + h), r(x, y + h)};
}
inline void c_quad(lv_layer_t *l, const std::vector<Pt> &q, uint32_t col) {
  c_tri(l, q[0].x, q[0].y, q[1].x, q[1].y, q[2].x, q[2].y, col);
  c_tri(l, q[0].x, q[0].y, q[2].x, q[2].y, q[3].x, q[3].y, col);
}
inline void draw_panels(lv_layer_t *l, float tx, float ty, float deg, int rows, int cols, float x0) {
  for (int row = 0; row < rows; row++)
    for (int i = 0; i < cols; i++) {
      auto q = rot_rect(tx, ty, deg, x0 + i * 22, -rows * 11 + row * 11 - 2, 20, 10);
      c_quad(l, q, 0x16233F);
      c_polyline(l, {q[0], q[1], q[2], q[3], q[0]}, 0x3D5A8C, 1);
    }
}

// Raumfarbe nach Temperatur: 17 °C blau … 24 °C warm (Formel aus esphome-house-panel)
inline uint32_t tint(float t) {
  if (std::isnan(t)) t = 20;
  float k = std::max(0.0f, std::min(1.0f, (t - 17) / 7));
  int r = lroundf(30 + (92 - 30) * k), g = 52, b = lroundf(86 + (36 - 86) * k);
  return (r << 16) | (g << 8) | b;
}

// ---------- Das Haus. Lage und Größe der Räume stehen im Generator (Tabelle RAEUME)
enum Art : uint8_t { DACH, RAUM2, BAD, RAUM3, RAUM4, WOHNEN, ESSEN, KUECHE, FLUR, STROM, HEIZUNG, WAESCHE, ZAHL };
struct Raum { int x, y, w, h; };
struct Zustand {
  float temp[ZAHL];          // NAN = kein Fühler: neutrale Farbe
  uint32_t licht[ZAHL];      // 0 = aus, sonst Lichtfarbe
  float sonne = NAN;         // Sonnenhöhe in Grad
  bool vormittag = true;     // Sonne steht im Osten
  std::string wetter;
  float wasser = NAN;        // Warmwasser in °C
  bool pumpe = false;        // Wärmepumpe läuft
  bool wascht = false, server = true, stern = false, klima = false;
  bool gleich(const Zustand &o) const {
    for (int i = 0; i < ZAHL; i++)
      if (tint(temp[i]) != tint(o.temp[i]) || licht[i] != o.licht[i]) return false;
    return sonne == o.sonne && vormittag == o.vormittag && wetter == o.wetter && wasser == o.wasser && pumpe == o.pumpe &&
           wascht == o.wascht && server == o.server && stern == o.stern && klima == o.klima;
  }
};

inline void fenster(lv_layer_t *l, int x, int y, int w, int h, uint32_t licht, float tag) {
  uint32_t c = licht ? mix(licht, 0xFFFFFF, 0.25f) : mix(0x0E1730, 0x8FBEE6, tag);
  c_rect(l, x - 2, y - 2, w + 4, h + 4, 0x56627C, LV_OPA_COVER, 3);
  c_rect(l, x, y, w, h, c, LV_OPA_COVER, 1);
  c_rect(l, x + w / 2 - 1, y, 2, h, 0x56627C);
}

inline void moebel(lv_layer_t *l, Art a, const Raum &r, const Zustand &z) {
  const uint32_t M1 = 0x4A5672, M2 = 0x66738F, SCHWARZ = 0x0B1020, HOLZ = 0x7A5232;
  int x = r.x, u = r.y + r.h - 2, w = r.w;   // u = Fußboden
  switch (a) {
    case RAUM2: case RAUM3: {   // Bett mit Kissen
      int bw = a == RAUM2 ? 62 : 50, bx = x + 8;
      c_rect(l, bx, u - 24, 4, 24, HOLZ, LV_OPA_COVER, 1);
      c_rect(l, bx + 4, u - 12, bw, 9, a == RAUM2 ? 0x8C6FA8 : 0x4F86B8, LV_OPA_COVER, 3);
      c_rect(l, bx + 5, u - 17, 14, 7, 0xDCE3EE, LV_OPA_COVER, 3);
      c_rect(l, bx + 4, u - 4, bw, 3, HOLZ);
      break;
    }
    case BAD:   // Wanne und Hahn
      c_rect(l, x + 8, u - 16, 50, 13, 0xDCE3EE, LV_OPA_COVER, 5);
      c_rect(l, x + 5, u - 18, 56, 4, 0xF4F6FA, LV_OPA_COVER, 2);
      c_rect(l, x + 54, u - 28, 3, 11, M2);
      c_rect(l, x + 48, u - 28, 9, 3, M2);
      break;
    case RAUM4:   // Homeserver (Leuchten grün) und Router mit Antennen
      c_rect(l, x + 8, u - 14, 46, 3, HOLZ);
      c_rect(l, x + 10, u - 12, 3, 12, HOLZ); c_rect(l, x + 49, u - 12, 3, 12, HOLZ);
      c_rect(l, x + 13, u - 27, 26, 13, SCHWARZ, LV_OPA_COVER, 2, M2, 1);
      for (int i = 0; i < 3; i++) c_rect(l, x + 17 + i * 7, u - 21, 3, 3, z.server ? (i == 2 ? 0x5CC8FF : 0x4ADE80) : 0xFF4D4D);
      c_rect(l, x + 62, u - 9, 30, 8, 0xDCE3EE, LV_OPA_COVER, 2);
      c_line(l, x + 67, u - 10, x + 64, u - 22, 0xDCE3EE, 2); c_line(l, x + 87, u - 10, x + 90, u - 22, 0xDCE3EE, 2);
      break;
    case WOHNEN:   // Sofa und Fernseher
      c_rect(l, x + 8, u - 24, 56, 15, 0x5E6E9A, LV_OPA_COVER, 5);
      c_rect(l, x + 4, u - 14, 64, 12, 0x6F80AE, LV_OPA_COVER, 5);
      c_rect(l, x + w - 54, u - 30, 44, 24, SCHWARZ, LV_OPA_COVER, 2, M2, 1);
      c_rect(l, x + w - 52, u - 6, 40, 5, HOLZ, LV_OPA_COVER, 1);
      break;
    case ESSEN:   // Tisch, Stühle und dieses Display an der Wand
      c_rect(l, x + 24, u - 17, 48, 4, HOLZ, LV_OPA_COVER, 1);
      c_rect(l, x + 30, u - 14, 3, 13, HOLZ); c_rect(l, x + 63, u - 14, 3, 13, HOLZ);
      c_rect(l, x + 12, u - 25, 3, 24, M2); c_rect(l, x + 12, u - 12, 11, 3, M2);
      c_rect(l, x + 82, u - 25, 3, 24, M2); c_rect(l, x + 74, u - 12, 11, 3, M2);
      c_rect(l, x + 10, u - 48, 22, 14, 0x5CC8FF, LV_OPA_COVER, 2, SCHWARZ, 2);
      break;
    case KUECHE:   // Zeile mit Herd und Topf
      c_rect(l, x + 5, u - 21, w - 14, 20, M1, LV_OPA_COVER, 2);
      c_rect(l, x + 3, u - 23, w - 10, 3, 0xDCE3EE);
      c_rect(l, x + 10, u - 16, 22, 13, SCHWARZ, LV_OPA_COVER, 2, M2, 1);
      c_rect(l, x + 13, u - 31, 16, 8, 0xB8C2D4, LV_OPA_COVER, 2);
      c_rect(l, x + 38, u - 16, 1, 13, M2); c_rect(l, x + 52, u - 16, 1, 13, M2);
      break;
    case FLUR: {   // Treppe (nach esphome-house-panel) und Haustür rechts
      std::vector<Pt> st;
      for (int k = 0; k <= 4; k++) {
        float xa = x + 5 + k * 8, y = u - 2 - k * 9;
        st.push_back({xa, y});
        st.push_back({xa + 8, y});
      }
      c_polyline(l, st, 0x8390AB, 2);
      c_rect(l, x + w - 24, u - 46, 20, 45, 0x5A3B22, LV_OPA_COVER, 2, 0x7A5232, 1);
      c_circle(l, x + w - 20, u - 22, 2, 0xC9A46A);
      break;
    }
    case STROM:   // Zählerschrank und Wechselrichter
      c_rect(l, x + 10, u - 46, 32, 40, 0xC3CCDB, LV_OPA_COVER, 3);
      for (int i = 0; i < 6; i++) c_rect(l, x + 14 + (i % 3) * 9, u - 40 + (i / 3) * 14, 6, 9, 0x3A4560, LV_OPA_COVER, 1);
      c_rect(l, x + w - 38, u - 40, 28, 24, 0xE9EDF3, LV_OPA_COVER, 3);
      c_rect(l, x + w - 33, u - 35, 18, 7, 0x4ADE80, LV_OPA_COVER, 1);
      break;
    case HEIZUNG: {   // Warmwasserspeicher: unten kalt, oben so warm wie das Wasser
      float k = std::isnan(z.wasser) ? 0.4f : (z.wasser - 30) / 25;
      int sx = x + w - 48, hh = 66;
      c_rect(l, sx - 3, u - hh - 5, 40, hh + 4, 0xDCE3EE, LV_OPA_COVER, 10);
      c_vgrad(l, sx, u - hh, 34, hh - 4, mix(0x3F7FE0, 0xFF6A3D, k), mix(0x2C5FB8, 0xC9552F, k * 0.6f));
      c_line(l, sx - 4, u - 54, sx - 22, u - 54, 0xFF7A45, 2); c_line(l, sx - 4, u - 14, sx - 22, u - 14, 0x5CA8FF, 2);
      c_rect(l, sx - 40, u - 60, 19, 54, 0xE9EDF3, LV_OPA_COVER, 3);
      c_rect(l, sx - 36, u - 54, 11, 7, z.pumpe ? 0xFF9A55 : 0x3A4560, LV_OPA_COVER, 1);
      break;
    }
    case WAESCHE:   // Waschmaschine und Gefriertruhe
      c_rect(l, x + 10, u - 36, 34, 35, 0xE9EDF3, LV_OPA_COVER, 3);
      c_circle(l, x + 27, u - 16, 11, 0x56627C);
      c_circle(l, x + 27, u - 16, 9, z.wascht ? 0x5CC8FF : 0x1B2433);
      c_rect(l, x + 14, u - 33, 10, 3, z.wascht ? 0x4ADE80 : 0x9AA6BA);
      c_rect(l, x + 56, u - 24, 56, 23, 0xDCE3EE, LV_OPA_COVER, 3);
      c_rect(l, x + 54, u - 27, 60, 5, 0xB8C2D4, LV_OPA_COVER, 2);
      break;
    default: break;
  }
}

inline void malen(lv_obj_t *cv, const Raum *R, const Zustand &z) {
  lv_layer_t L;
  disp::ebene_start(cv, &L);
  lv_layer_t *l = &L;
  auto hat = [&](const char *w) { return z.wetter.find(w) != std::string::npos; };
  bool regen = hat("rain") || hat("pouring") || hat("hail"), schnee = hat("snow"), wolkig = hat("cloudy") || hat("fog") || hat("lightning") || regen || schnee;
  bool dicht = wolkig && !hat("partly");
  float hoehe = std::isnan(z.sonne) ? 10 : z.sonne, tag = std::max(0.0f, std::min(1.0f, (hoehe + 7) / 13));
  float rot = dicht ? 0 : expf(-(hoehe / 5) * (hoehe / 5)) * 0.6f;   // Morgen- und Abendrot

  // Himmel, Sonne/Mond, Sterne, Wolken
  uint32_t oben = mix(0x05080F, dicht ? 0x33445C : 0x1D3D66, tag), unten = mix(0x121B30, dicht ? 0x5B6E88 : 0x3B6C9A, tag);
  c_vgrad(l, 0, 0, BILD_W, BODEN, oben, mix(unten, 0xD0703C, rot));
  float sx = z.vormittag ? 30 : 512, sy = std::max(26.0f, 128 - hoehe * 2.2f);
  if (tag < 0.5f) {
    const int st[][2] = {{96, 22}, {150, 48}, {180, 14}, {380, 20}, {430, 52}, {466, 18}, {520, 96}, {14, 150}, {36, 200}, {530, 150}, {404, 88}, {60, 60}};
    if (!dicht) for (auto &s : st) c_rect(l, s[0], s[1], 2, 2, 0xFFFFFF, 210);
    if (!dicht) { c_circle(l, 500, 40, 15, 0xE6ECF7); c_circle(l, 507, 35, 13, mix(oben, unten, 0.12f)); }
  } else if (!dicht) {
    for (int i = 5; i >= 1; i--) c_circle(l, sx, sy, 16 + i * 5, 0xFFE38A, 20);
    c_circle(l, sx, sy, 16, 0xFFE38A);
  }
  if (wolkig) {
    const float cl[][3] = {{486, 62, 1}, {70, 30, 0.9f}, {150, 74, 0.7f}, {404, 26, 0.8f}, {30, 112, 0.8f}, {520, 124, 0.7f}};
    const float b[][3] = {{0, 0, 22}, {20, -8, 16}, {-20, -4, 14}, {36, 2, 12}};
    int n = dicht ? 6 : 2;
    for (int i = 0; i < n; i++)
      for (auto &q : b)
        c_circle(l, cl[i][0] + q[0] * cl[i][2], cl[i][1] + q[1] * cl[i][2], q[2] * cl[i][2], dicht ? 0x8D9DB5 : 0xB9C9DE, tag < 0.5f ? 45 : 140);
  }
  uint32_t zufall = 7;
  auto wuerfel = [&](int n) { zufall = zufall * 1103515245u + 12345u; return (int) ((zufall >> 16) % n); };
  if (regen) for (int i = 0; i < 70; i++) { int x = wuerfel(BILD_W), y = wuerfel(BODEN - 14); c_line(l, x, y, x - 3, y + 11, 0x9CC8F2, 1, 150); }
  if (schnee) for (int i = 0; i < 90; i++) { int x = wuerfel(BILD_W), y = wuerfel(BODEN - 6); c_rect(l, x, y, 3, 3, 0xFFFFFF, 210, 2); }
  if (hat("lightning")) c_polyline(l, {{496, 84}, {484, 108}, {496, 106}, {482, 134}}, 0xFFD54F, 3);

  // Erde und Wiese
  c_vgrad(l, 0, BODEN, BILD_W, BILD_H - BODEN, 0x2A2017, 0x0E0B08);
  for (int i = 0; i < 26; i++) c_rect(l, wuerfel(BILD_W), BODEN + 14 + wuerfel(126), 5, 3, 0x3A2E22, LV_OPA_COVER, 2);
  c_rect(l, 0, BODEN - 3, BILD_W, 6, schnee ? 0xE4ECF6 : mix(0x1C2F1A, 0x3E6B38, tag), LV_OPA_COVER, 2);

  // Strommast
  c_line(l, 24, 196, 24, BODEN - 2, 0x4B556B, 4);
  c_line(l, 10, 206, 38, 206, 0x4B556B, 3);
  for (int x : {12, 36}) c_circle(l, x, 202, 2, 0x9AA6BA);
  c_polyline(l, {{12, 202}, {5, 204}, {0, 205}}, MAST, 1);
  // Baum zwischen Mast und Haus
  c_rect(l, 44, 306, 4, 30, 0x5A3B22);
  for (auto &q : std::initializer_list<Raum>{{46, 298, 11, 0}, {40, 308, 8, 0}, {52, 308, 8, 0}}) c_circle(l, q.x, q.y, q.w, mix(0x16301F, 0x2F6B3E, tag));
  if (schnee) c_circle(l, 46, 291, 7, 0xE4ECF6);

  // Wände, Dach, Solarmodule
  c_rect(l, 60, 150, 424, 290, WALL);
  c_tri(l, 42, 152, 272, 16, 502, 152, ROOF);
  c_polyline(l, {{42, 152}, {272, 16}, {502, 152}}, schnee ? 0xE4ECF6 : ROOF_LINE, 3);
  c_rect(l, 372, 44, 18, 40, 0x4A3A36);   // Kamin
  c_rect(l, 369, 41, 24, 5, schnee ? 0xE4ECF6 : 0x5E4A45);
  draw_panels(l, 42, 152, -30.6f, 2, 10, 20);

  // Balkon rechts mit dem Balkonkraftwerk
  c_rect(l, 484, 238, 48, 5, ROOF_LINE);
  c_line(l, 530, 212, 530, 238, MAST, 2); c_line(l, 484, 212, 531, 212, MAST, 2);
  for (int i = 0; i < 2; i++) c_rect(l, 488 + i * 21, 215, 19, 21, 0x16233F, LV_OPA_COVER, 1, 0x5A82C8, 1);

  // Wärmepumpe im Garten
  c_rect(l, 494, 298, 42, 36, 0xDCE3EE, LV_OPA_COVER, 4);
  c_circle(l, 510, 316, 13, 0x3A4560);
  c_circle(l, 510, 316, 11, z.pumpe ? 0xFF9A55 : 0x1B2433);
  for (int i = 0; i < 3; i++) { float w = i * 2.094f + 0.5f; c_line(l, 510, 316, 510 + 9 * cosf(w), 316 + 9 * sinf(w), 0xDCE3EE, 3); }
  for (int i = 0; i < 4; i++) c_rect(l, 526, 305 + i * 6, 7, 2, 0x9AA6BA);
  if (z.pumpe) for (int i = 0; i < 3; i++) c_polyline(l, {{502.0f + i * 10, 292}, {499.0f + i * 10, 287}, {505.0f + i * 10, 282}, {502.0f + i * 10, 277}}, 0xFF9A55, 2);

  // Räume (Farbe nach Temperatur, warmes Licht, wenn eine Lampe an ist)
  for (int i = 0; i < ZAHL; i++) {
    const Raum &r = R[i];
    uint32_t farbe = i >= STROM ? 0x2A2F3B : std::isnan(z.temp[i]) ? 0x2B3040 : tint(z.temp[i]);
    if (z.licht[i]) farbe = mix(farbe, z.licht[i], 0.24f);
    if (i == DACH) {
      c_tri(l, r.x, r.y + r.h, r.x + r.w / 2, r.y, r.x + r.w, r.y + r.h, farbe);
      int u = r.y + r.h - 2;
      c_rect(l, 150, u - 18, 44, 11, 0x6F80AE, LV_OPA_COVER, 4); c_rect(l, 146, u - 10, 52, 9, 0x5E6E9A, LV_OPA_COVER, 4);   // Couch
      c_rect(l, 352, u - 16, 54, 3, 0x7A5232); c_rect(l, 356, u - 14, 3, 13, 0x7A5232); c_rect(l, 399, u - 14, 3, 13, 0x7A5232);   // Schreibtisch
      c_rect(l, 362, u - 33, 26, 15, z.licht[DACH] ? 0x5CC8FF : 0x0B1020, LV_OPA_COVER, 2, 0x66738F, 1);
      c_rect(l, 178, 104, 30, 9, 0xE9EDF3, LV_OPA_COVER, 3);   // Klimaanlage
      if (z.klima) for (int k = 0; k < 3; k++) c_line(l, 184 + k * 9, 116, 181 + k * 9, 123, 0x5CC8FF, 2);
      continue;
    }
    c_rect(l, r.x + 1, r.y + 1, r.w - 2, r.h - 2, farbe, LV_OPA_COVER, 4);
    if (z.licht[i]) {   // Deckenlampe mit Lichtkegel
      int m = r.x + r.w - 17;   // rechts oben, damit sie den Raumnamen nicht verdeckt
      c_tri(l, m, r.y + 8, r.x + 8, r.y + r.h - 3, r.x + r.w - 4, r.y + r.h - 3, z.licht[i], 34);
      c_rect(l, m - 1, r.y + 1, 2, 5, 0x9AA6BA);
      c_circle(l, m, r.y + 8, 4, mix(z.licht[i], 0xFFFFFF, 0.5f));
    }
    if (i < STROM && i != FLUR) fenster(l, r.x + r.w - (r.w < 90 ? 18 : 25), r.y + 32, r.w < 90 ? 12 : 18, 24, z.licht[i], tag);
    moebel(l, (Art) i, r, z);
  }
  if (z.stern) {   // Weihnachtsstern: Zacken auf dem Dachfirst
    c_circle(l, 272, 12, 11, 0xFFD54F, 60);
    for (int k = 0; k < 4; k++) { float w = k * (float) M_PI / 4; float q = k % 2 ? 6 : 10; c_line(l, 272 - q * cosf(w), 12 - q * sinf(w), 272 + q * cosf(w), 12 + q * sinf(w), 0xFFE27A, 2); }
  }
  disp::ebene_ende(cv, &L);
}

// ---------- Energie-Punkte auf Leitungen (nach esphome-house-panel: make_flow, flow_set, flows_step, dot_draw_cb)
constexpr int32_t GLOW_R = 6;    // Halbmesser des Scheins
constexpr float TAIL_GAP = 7;    // Schweif so weit hinter dem Kopf

struct Comet {
  lv_point_t head{}, tail{};
  bool has_tail = false;
};
struct Flow {
  std::vector<lv_point_precise_t> pts;
  std::vector<Comet> dots;
  float len = 0, pos = 0, speed = 0;
  int dir = 1;
  uint32_t color = 0;
};
struct Buehne {   // eine Seite mit Leitungen
  lv_obj_t *ebene = nullptr;
  std::vector<Flow> flows;
};
inline Buehne &start() { static Buehne b; return b; }     // Startseite: Leitungen am Haus
inline Buehne &energie() { static Buehne b; return b; }   // Seite Energie

// Bogen durch vier Punkte (Bezier), nach esphome-energy-dashboard
inline std::vector<Pt> bogen(Pt a, Pt b, Pt c, Pt d, int n = 20) {
  std::vector<Pt> p;
  for (int i = 0; i <= n; i++) {
    float t = (float) i / n, u = 1 - t;
    p.push_back({u * u * u * a.x + 3 * u * u * t * b.x + 3 * u * t * t * c.x + t * t * t * d.x,
                 u * u * u * a.y + 3 * u * u * t * b.y + 3 * u * t * t * c.y + t * t * t * d.y});
  }
  return p;
}

inline void make_flow(Buehne &b, const std::vector<Pt> &pts, uint32_t color) {
  b.flows.emplace_back();
  Flow &f = b.flows.back();
  f.color = color;
  for (auto &p : pts) f.pts.push_back({(lv_value_precise_t) lroundf(p.x), (lv_value_precise_t) lroundf(p.y)});
  for (size_t i = 1; i < f.pts.size(); i++) f.len += hypotf(f.pts[i].x - f.pts[i - 1].x, f.pts[i].y - f.pts[i - 1].y);
  f.dots.resize(std::min(4, std::max(1, (int) lroundf(f.len / 75))));
}

inline lv_point_t flow_point(const Flow &f, float d) {
  for (size_t k = 1; k < f.pts.size(); k++) {
    float seg = hypotf(f.pts[k].x - f.pts[k - 1].x, f.pts[k].y - f.pts[k - 1].y);
    if (d <= seg || k == f.pts.size() - 1) {
      float t = seg > 0 ? std::max(0.0f, std::min(1.0f, d / seg)) : 0;
      return {(int32_t) lroundf(f.pts[k - 1].x + (f.pts[k].x - f.pts[k - 1].x) * t), (int32_t) lroundf(f.pts[k - 1].y + (f.pts[k].y - f.pts[k - 1].y) * t)};
    }
    d -= seg;
  }
  return {(int32_t) f.pts[0].x, (int32_t) f.pts[0].y};
}

// Kopf und Schweif (alt und neu) zusammen als eine Fläche neu zeichnen lassen
inline void invalidate_comet(lv_obj_t *ebene, const Comet &o, const Comet &n) {
  int32_t x1 = std::min(o.head.x, n.head.x), y1 = std::min(o.head.y, n.head.y);
  int32_t x2 = std::max(o.head.x, n.head.x), y2 = std::max(o.head.y, n.head.y);
  for (const Comet *c : {&o, &n})
    if (c->has_tail) {
      x1 = std::min(x1, c->tail.x); y1 = std::min(y1, c->tail.y);
      x2 = std::max(x2, c->tail.x); y2 = std::max(y2, c->tail.y);
    }
  // springt der Punkt vom Ende zum Anfang, sind es zwei weit entfernte Flächen
  lv_area_t a;
  lv_obj_get_coords(ebene, &a);
  if (x2 - x1 > 40 || y2 - y1 > 40) {
    for (const Comet *c : {&o, &n}) {
      lv_area_t d = {a.x1 + c->head.x - 16, a.y1 + c->head.y - 16, a.x1 + c->head.x + 16, a.y1 + c->head.y + 16};
      lv_obj_invalidate_area(ebene, &d);
    }
    return;
  }
  lv_area_t d = {a.x1 + x1 - GLOW_R - 1, a.y1 + y1 - GLOW_R - 1, a.x1 + x2 + GLOW_R + 1, a.y1 + y2 + GLOW_R + 1};
  lv_obj_invalidate_area(ebene, &d);
}

// Leistung setzen: unter 15 W ruht die Leitung, darüber je mehr desto schneller; dir -1 = rückwärts
inline void flow_set(Buehne &b, size_t nr, float watt, int dir = 1, uint32_t color = 0) {
  if (nr >= b.flows.size() || b.ebene == nullptr) return;
  Flow &f = b.flows[nr];
  float speed = std::isnan(watt) || std::fabs(watt) < 15 ? 0 : 26 + std::min(std::fabs(watt) / 1000.0f, 5.0f) * 16;
  bool neu = (f.speed > 0) != (speed > 0) || (color && color != f.color);
  f.speed = speed;
  f.dir = dir;
  if (color) f.color = color;
  if (neu) lv_obj_invalidate(b.ebene);
}

inline void flows_step(Buehne &b, float dt) {
  for (auto &f : b.flows) {
    if (f.speed == 0) continue;
    float v = std::min(f.speed, f.len / 1.5f);   // kurze Leitungen nicht durchrasen
    f.pos = fmodf(f.pos + f.dir * v * dt + f.len, f.len);
    for (size_t i = 0; i < f.dots.size(); i++) {
      float d = fmodf(f.pos + i * f.len / f.dots.size(), f.len);
      Comet n;
      n.head = flow_point(f, d);
      float t = d - f.dir * TAIL_GAP;
      n.has_tail = t >= 0 && t <= f.len;
      if (n.has_tail) n.tail = flow_point(f, t);
      Comet &o = f.dots[i];
      if (n.head.x != o.head.x || n.head.y != o.head.y || n.has_tail != o.has_tail) {
        invalidate_comet(b.ebene, o, n);
        o = n;
      }
    }
  }
}

inline void dot_draw_cb(lv_event_t *e) {
  auto *b = (Buehne *) lv_event_get_user_data(e);
  lv_layer_t *layer = lv_event_get_layer(e);
  lv_area_t a;
  lv_obj_get_coords(b->ebene, &a);
  const lv_area_t &clip = layer->_clip_area;
  lv_draw_rect_dsc_t t;
  lv_draw_rect_dsc_init(&t);
  t.radius = LV_RADIUS_CIRCLE;
  auto kreis = [&](const lv_point_t &p, int r, uint32_t farbe, lv_opa_t opa) {
    lv_area_t k = {a.x1 + p.x - r, a.y1 + p.y - r, a.x1 + p.x + r, a.y1 + p.y + r};
    if (k.x2 < clip.x1 || k.x1 > clip.x2 || k.y2 < clip.y1 || k.y1 > clip.y2) return;
    t.bg_color = C(farbe);
    t.bg_opa = opa;
    lv_draw_rect(layer, &t, &k);
  };
  // Leitungen: farbig, solange Strom fließt, sonst grau (nur die Stücke im gerade neu gezeichneten Ausschnitt)
  lv_draw_line_dsc_t s;
  lv_draw_line_dsc_init(&s);
  s.width = 3;
  s.round_start = s.round_end = 1;
  for (auto &f : b->flows) {
    s.color = C(f.speed > 0 ? mix(f.color, 0x182031, 0.45f) : 0x3A4560);
    for (size_t i = 1; i < f.pts.size(); i++) {
      s.p1.x = a.x1 + f.pts[i - 1].x; s.p1.y = a.y1 + f.pts[i - 1].y;
      s.p2.x = a.x1 + f.pts[i].x; s.p2.y = a.y1 + f.pts[i].y;
      if (std::max(s.p1.x, s.p2.x) + 3 < clip.x1 || std::min(s.p1.x, s.p2.x) - 3 > clip.x2 || std::max(s.p1.y, s.p2.y) + 3 < clip.y1 || std::min(s.p1.y, s.p2.y) - 3 > clip.y2) continue;
      lv_draw_line(layer, &s);
    }
  }
  for (auto &f : b->flows) {
    if (f.speed == 0) continue;
    for (auto &c : f.dots) {
      if (c.has_tail) kreis(c.tail, 2, f.color, 150);
      kreis(c.head, GLOW_R, f.color, 70);
      kreis(c.head, 3, mix(f.color, 0xFFFFFF, 0.55f), LV_OPA_COVER);
    }
  }
}

// Ebene für Leitungen und Punkte anlegen (einmal beim Start, nachdem alle make_flow-Aufrufe da sind)
inline void buehne_bauen(Buehne &b, lv_obj_t *eltern, int w, int h, lv_obj_t *unter = nullptr) {
  b.ebene = lv_obj_create(eltern);
  lv_obj_remove_style_all(b.ebene);
  lv_obj_set_pos(b.ebene, 0, 0);
  lv_obj_set_size(b.ebene, w, h);
  lv_obj_remove_flag(b.ebene, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_remove_flag(b.ebene, LV_OBJ_FLAG_SCROLLABLE);
  lv_obj_add_event_cb(b.ebene, dot_draw_cb, LV_EVENT_DRAW_MAIN, &b);
  if (unter != nullptr) lv_obj_move_to_index(b.ebene, lv_obj_get_index(unter) + 1);
}

// 8 Bilder je Sekunde, nur auf der gerade sichtbaren Seite
inline void punkte_starten() {
  lv_timer_create([](lv_timer_t *) {
    static uint32_t last = lv_tick_get();
    uint32_t now = lv_tick_get();
    float dt = std::min(lv_tick_diff(now, last) / 1000.0f, 0.2f);
    last = now;
    for (Buehne *b : {&start(), &energie()})
      if (b->ebene != nullptr && lv_obj_get_screen(b->ebene) == lv_screen_active()) flows_step(*b, dt);
  }, 125, nullptr);
}

}  // namespace quer
