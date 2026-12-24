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

// ---------- Himmel: Hintergrund aller Seiten, folgt Sonnenstand und Wetter
// Kein Vollbild (768 KB wären zu viel): Verlauf als 80 px breiter Streifen, der sich wiederholt (Startseite und
// Unterseiten je einer), dazu auf der Startseite ein Bild mit Sonne/Mond, Wolken, Hügeln und Haus (800 x 230).
// Alles wird gerastert (Bayer 8x8), sonst zeigt das Display mit seinen 65.000 Farben sichtbare Stufen.
struct Rgb { float r, g, b; };
inline Rgb rgb(uint32_t c) { return {(float) ((c >> 16) & 255), (float) ((c >> 8) & 255), (float) (c & 255)}; }
inline Rgb misch(const Rgb &a, const Rgb &b, float t) {
  return {a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t};
}
inline float grenz(float v, float lo = 0, float hi = 1) { return v < lo ? lo : v > hi ? hi : v; }
inline float weich(float v) { v = grenz(v); return v * v * (3 - 2 * v); }

inline uint16_t punkt(const Rgb &c, int x, int y) {
  static const uint8_t B[8][8] = {{0, 32, 8, 40, 2, 34, 10, 42}, {48, 16, 56, 24, 50, 18, 58, 26}, {12, 44, 4, 36, 14, 46, 6, 38},
                                  {60, 28, 52, 20, 62, 30, 54, 22}, {3, 35, 11, 43, 1, 33, 9, 41}, {51, 19, 59, 27, 49, 17, 57, 25},
                                  {15, 47, 7, 39, 13, 45, 5, 37}, {63, 31, 55, 23, 61, 29, 53, 21}};
  float d = (B[y & 7][x & 7] + 0.5f) / 64;
  int r = (int) (c.r * 31 / 255 + d), g = (int) (c.g * 63 / 255 + d), b = (int) (c.b * 31 / 255 + d);
  r = r < 0 ? 0 : r > 31 ? 31 : r; g = g < 0 ? 0 : g > 63 ? 63 : g; b = b < 0 ? 0 : b > 31 ? 31 : b;
  return (uint16_t) (r << 11 | g << 5 | b);
}

struct Himmel {
  Rgb oben, mitte, horizont, berg, huegel, wiese, boden;   // boden = unterer Bildrand
  float hell = 1;       // 0 = Nacht, 1 = Tag
  float sonne_x = 0, sonne_y = 0, wolken = 0, nebel = 0;
  bool sonne = false, mond = false, regen = false, schnee = false, blitz = false, fenster = false;
  float mondalter = 0.5f;   // 0 = Neumond, 0,5 = Vollmond
};
static const int HIMMEL_B = 80, BILD_Y = 100, BILD_H = 230, HORIZONT = 230;   // Bildschirm-Koordinaten

// hoehe/richtung: Sonnenstand aus Home Assistant (sun.sun) in Grad
inline Himmel himmel(float hoehe, float richtung, bool morgens, const std::string &wetter, bool licht, time_t jetzt) {
  struct Stufe { float h; uint32_t oben, mitte, horizont, wiese; };
  static const Stufe ABEND[] = {{-14, 0x060A1C, 0x0E1735, 0x1C2A55, 0x0A1424}, {-7, 0x111B47, 0x3A3570, 0x9A5B7E, 0x14203A},
                                {-1, 0x233C7E, 0x7B5C95, 0xF08A5E, 0x24364A}, {5, 0x2A5CA6, 0x7F93C2, 0xF6BE84, 0x3E6A4C},
                                {14, 0x1E62B4, 0x4A8FD2, 0xA8CFEB, 0x3F7D48}, {90, 0x1759AE, 0x3F8BD6, 0x9CD0F2, 0x418A45}};
  static const Stufe MORGEN[] = {{-14, 0x060A1C, 0x0E1735, 0x1C2A55, 0x0A1424}, {-7, 0x14235A, 0x43447F, 0xA86A93, 0x14203A},
                                 {-1, 0x2B5093, 0x8574A8, 0xF2A08C, 0x2A4150}, {5, 0x2F69B2, 0x7FA2CC, 0xF7D0A6, 0x46765A},
                                 {14, 0x1E62B4, 0x4A8FD2, 0xA8CFEB, 0x3F7D48}, {90, 0x1759AE, 0x3F8BD6, 0x9CD0F2, 0x418A45}};
  const Stufe *S = morgens ? MORGEN : ABEND;
  int i = 0;
  while (i < 4 && hoehe > S[i + 1].h) i++;
  float t = grenz((hoehe - S[i].h) / (S[i + 1].h - S[i].h));
  Himmel h;
  h.oben = misch(rgb(S[i].oben), rgb(S[i + 1].oben), t);
  h.mitte = misch(rgb(S[i].mitte), rgb(S[i + 1].mitte), t);
  h.horizont = misch(rgb(S[i].horizont), rgb(S[i + 1].horizont), t);
  h.wiese = misch(rgb(S[i].wiese), rgb(S[i + 1].wiese), t);
  h.hell = weich((hoehe + 9) / 17);
  // Wetter: Himmel vergrauen, Wolken, Niederschlag
  auto ist = [&](const char *w) { return wetter.find(w) != std::string::npos; };
  float grau = 0;
  Rgb ton = misch(rgb(0x10151F), rgb(0x7D8B9A), h.hell);
  if (ist("partly")) h.wolken = 0.4f;
  else if (ist("fog")) { h.wolken = 0.3f; h.nebel = 0.75f; grau = 0.75f; ton = misch(rgb(0x1B212B), rgb(0x8E99A3), h.hell); }
  else if (ist("cloud") || ist("windy")) { h.wolken = 0.8f; grau = 0.5f; }
  else if (ist("snow")) { h.wolken = 1; grau = 0.78f; h.schnee = true; h.nebel = 0.25f; ton = misch(rgb(0x1A2130), rgb(0x74849B), h.hell); }
  else if (ist("lightning")) { h.wolken = 1; grau = 0.88f; h.blitz = true; h.regen = ist("rain"); ton = misch(rgb(0x120F1E), rgb(0x4F5268), h.hell); }
  else if (ist("rain") || ist("pouring") || ist("hail")) { h.wolken = 1; grau = 0.8f; h.regen = true; h.nebel = 0.2f; ton = misch(rgb(0x0E1420), rgb(0x5F7084), h.hell); }
  h.oben = misch(h.oben, misch(ton, rgb(0x000000), 0.28f), grau);
  h.mitte = misch(h.mitte, misch(ton, rgb(0x000000), 0.08f), grau);
  h.horizont = misch(h.horizont, misch(ton, rgb(0xFFFFFF), 0.22f * h.hell), grau);
  if (h.schnee) h.wiese = misch(rgb(0x34425E), rgb(0xBCCADB), h.hell);
  else h.wiese = misch(h.wiese, misch(rgb(0x000000), ton, 0.6f), grau * 0.45f);
  // Hügel: je weiter weg, desto mehr Himmel
  h.berg = misch(h.wiese, h.horizont, h.schnee ? 0.62f : 0.66f);
  h.huegel = misch(h.wiese, h.horizont, 0.34f);
  h.boden = misch(h.wiese, rgb(0x04101A), 0.45f);
  h.sonne = hoehe > -4 && h.wolken < 0.9f && !ist("fog");
  // links oben steht das Datum: höher als ein paar Grad steht die Sonne deshalb nie links der Mitte
  h.sonne_x = std::max(grenz(60 + (richtung - 60) / 240 * 620, 60, 680), 60 + 380 * weich(hoehe / 14));
  h.sonne_y = HORIZONT - 2 - grenz(hoehe / 62) * 48 - (hoehe > 0 ? 8 : 0) + (hoehe < 0 ? -hoehe * 5 : 0);
  h.mond = hoehe < -6 && h.wolken < 0.9f && !ist("fog");
  double tage = (double) jetzt / 86400.0 - 10962.7597;   // Tage seit Neumond 06.01.2000 18:14 UTC
  h.mondalter = (float) (tage / 29.530588 - floor(tage / 29.530588));
  h.fenster = licht;
  return h;
}

inline Rgb himmel_farbe(const Himmel &h, float t) {
  return t < 0.55f ? misch(h.oben, h.mitte, weich(t / 0.55f)) : misch(h.mitte, h.horizont, weich((t - 0.55f) / 0.45f));
}
// Zeile y des Hintergrunds: Startseite = Himmel bis zum Horizont, darunter Boden; Unterseiten = ruhiger, nie zu hell für weiße Schrift
inline Rgb zeile_start(const Himmel &h, int y) {
  if (y < BILD_Y + BILD_H) return himmel_farbe(h, grenz((float) y / HORIZONT));
  return misch(h.wiese, h.boden, grenz((y - BILD_Y - BILD_H + 60) / 210.0f));
}
inline Rgb zeile_unter(const Himmel &h, int y) {
  float t = y / 480.0f;
  Rgb c = t < 0.6f ? misch(h.oben, h.mitte, weich(t / 0.6f)) : misch(h.mitte, misch(h.mitte, h.horizont, 0.55f), weich((t - 0.6f) / 0.4f));
  return misch(c, rgb(0x08101E), 0.10f + 0.06f * h.hell);
}
inline void male_streifen(uint16_t *z, const Himmel &h, bool start) {
  for (int y = 0; y < 480; y++) {
    Rgb c = start ? zeile_start(h, y) : zeile_unter(h, y);
    for (int x = 0; x < HIMMEL_B; x++) z[y * HIMMEL_B + x] = punkt(c, x, y);
  }
}

inline uint32_t wuerfel(uint32_t n) { n = (n ^ 61) ^ (n >> 16); n *= 9; n ^= n >> 4; n *= 0x27d4eb2d; return n ^ (n >> 15); }

// Zeilen von..bis des Bildes (in Häppchen, damit das Display dabei bedienbar bleibt); z = ganzes Bild
inline void male_bild(uint16_t *z, const Himmel &h, int von, int bis) {
  static float h1[800], h2[800], h3[800];
  static bool fertig = false;
  if (!fertig) {
    for (int x = 0; x < 800; x++) {
      h1[x] = HORIZONT - 16 - 20 * sinf(x * 0.0071f + 0.9f) - 9 * sinf(x * 0.0193f + 2.1f) - 3 * sinf(x * 0.047f);
      h2[x] = HORIZONT + 9 - 13 * sinf(x * 0.0089f + 3.6f) - 5 * sinf(x * 0.023f + 0.4f);
      h3[x] = HORIZONT + 34 - 15 * sinf(x * 0.0062f + 4.35f) - 3 * sinf(x * 0.019f + 1.0f);
    }
    fertig = true;
  }
  struct Puff { float x, y, r; };
  // liegen so, dass Datum (links bis x 400, y 165) und Wettertext (rechts bis y 145) frei bleiben
  static const Puff W[] = {{120, 192, 15}, {140, 184, 21}, {166, 188, 18}, {186, 194, 12},          // zwei Wolken bei „heiter“
                           {612, 176, 16}, {634, 167, 23}, {662, 172, 19},
                           {416, 144, 22}, {440, 134, 28}, {470, 140, 23}, {494, 149, 15},           // dazu bei „bewölkt“
                           {16, 190, 20}, {44, 182, 26}, {74, 189, 18},
                           {510, 186, 15}, {532, 179, 21}, {560, 185, 16}, {268, 190, 17}, {292, 183, 22}, {318, 189, 16}, {740, 170, 26}};
  int nw = h.wolken < 0.1f ? 0 : h.wolken < 0.6f ? 7 : 21;
  Rgb wolke = misch(misch(rgb(0x232B40), h.horizont, 0.25f), misch(rgb(0xFFFFFF), h.horizont, 0.25f), h.hell);
  if (h.wolken > 0.9f) wolke = misch(wolke, h.mitte, h.regen || h.blitz ? 0.72f : 0.45f);
  Rgb gluehen = misch(rgb(0xFF9A4A), rgb(0xFFF3CF), grenz((HORIZONT - h.sonne_y) / 40));
  Rgb scheibe = misch(rgb(0xFFC27A), rgb(0xFFF8E0), grenz((HORIZONT - h.sonne_y) / 40));
  const float mond_x = 420, mond_y = 168, mond_r = 17;
  float phase = cosf(h.mondalter * 6.2831853f);   // 1 = Neumond, -1 = Vollmond
  const int haus_x = 566, haus_b = 46;                    // Haus: linke Kante, Breite
  float hy = h3[haus_x + haus_b / 2] + 3;                 // Unterkante
  Rgb wand = misch(rgb(0x343C56), rgb(0xF3E9DC), h.hell), dach = misch(rgb(0x23283D), rgb(0xA8513C), h.hell);
  Rgb scheibe_f = h.fenster ? rgb(0xFFD36B) : misch(rgb(0x151B2C), rgb(0x6C8CA8), h.hell);
  if (h.schnee) dach = misch(dach, rgb(0xF4F8FC), 0.75f);
  Rgb tanne = misch(misch(h.wiese, rgb(0x06140F), 0.5f), rgb(0xE8EEF4), h.schnee ? 0.35f * h.hell : 0);
  static const int BAUM[][2] = {{486, 30}, {504, 40}, {524, 32}, {640, 36}, {658, 28}, {118, 34}, {136, 44}, {156, 36}, {248, 26}, {264, 32}};
  for (int j = von; j < bis; j++) {
    int y = j + BILD_Y;
    Rgb himm = himmel_farbe(h, grenz((float) y / HORIZONT));
    float rand_o = weich(j / 46.0f), rand_u = weich((BILD_H - j) / 40.0f);   // oben und unten weich in den Verlauf übergehen
    float rand_n = weich((j - 48) / 44.0f) * rand_u;                                // Regen und Schnee erst unter Datum und Wettertext
    for (int x = 0; x < 800; x++) {
      Rgb c = himm;
      if (y < h1[x] + 1) {
        if (h.mond || (h.hell < 0.25f && h.wolken < 0.7f)) {   // Sterne
          uint32_t w = wuerfel(x * 7919u + y * 104729u);
          if (w % 1100 == 0) c = misch(c, rgb(0xFFFFFF), (0.35f + (w >> 20) % 60 / 100.0f) * rand_o * (1 - h.hell * 4 > 0 ? 1 - h.hell * 4 : 0));
        }
        if (h.sonne) {
          float dx = x - h.sonne_x, dy = y - h.sonne_y, d = sqrtf(dx * dx + dy * dy);
          c = misch(c, gluehen, 0.62f * weich(1 - d / 150) * (1 - h.wolken * 0.5f) * rand_o);
          c = misch(c, scheibe, grenz(20.5f - d));
        }
        if (h.mond) {
          float dx = x - mond_x, dy = y - mond_y, d = sqrtf(dx * dx + dy * dy);
          c = misch(c, rgb(0x8FA6E0), 0.25f * weich(1 - d / 80));
          if (d < mond_r + 1) {
            float grenze = phase * sqrtf(mond_r * mond_r - dy * dy > 0 ? mond_r * mond_r - dy * dy : 0);   // Licht-Schatten-Linie
            float an = h.mondalter < 0.5f ? grenz(dx - grenze + 0.5f) : grenz(-grenze - dx + 0.5f);
            c = misch(c, rgb(0xF5F0DC), grenz(mond_r + 0.5f - d) * (0.10f + 0.90f * an));
          }
        }
        if (nw) {
          float a = 0;
          for (int i = 0; i < nw; i++) {
            float dx = x - W[i].x, dy = (y - W[i].y) * (y > W[i].y ? 1.9f : 1.0f), q = dx * dx + dy * dy;
            if (q < W[i].r * W[i].r) { float v = weich((1 - sqrtf(q) / W[i].r) * 2.6f); a = 1 - (1 - a) * (1 - v); }
          }
          if (a > 0) c = misch(c, misch(wolke, h.mitte, grenz((y - 150) / 60.0f) * 0.35f), a * (h.wolken < 0.6f ? 0.9f : 0.8f) * grenz(j / 24.0f));
        }
        if (h.blitz) {
          float m = y < 196 ? 372 - (y - 168) * 0.5f : 372 - (y - 168) * 0.5f + 12;
          if (y > 168 && y < 226 && fabsf(x - m) < 3.2f - (y - 168) * 0.035f) c = rgb(0xFFE27A);
        }
      }
      c = misch(c, h.berg, grenz(y - h1[x] + 0.5f));
      float t2 = grenz(y - h2[x] + 0.5f);
      if (t2 > 0) c = misch(c, misch(h.huegel, h.wiese, grenz((y - h2[x]) / 70)), t2);
      float t3 = grenz(y - h3[x] + 0.5f);
      if (t3 > 0) c = misch(c, misch(h.wiese, h.boden, grenz((y - BILD_Y - BILD_H + 60) / 210.0f)), t3);
      for (auto &b : BAUM) {   // Tannen
        float fuss = h3[b[0]] + 3, oben = fuss - b[1];
        if (y < oben || y > fuss || abs(x - b[0]) > 13) continue;
        float st = fmodf((y - oben) / b[1] * 3, 1.0f), br = (0.30f + 0.70f * (y - oben) / b[1]) * 11 * (0.62f + 0.38f * st);
        c = misch(c, tanne, grenz(br - fabsf((float) x - b[0]) + 0.5f));
      }
      if (x >= haus_x - 8 && x <= haus_x + haus_b + 8 && y > hy - 60 && y < hy) {   // Haus
        float mx = haus_x + haus_b / 2.0f, dy = y - (hy - 50);
        if (x >= haus_x + 33 && x < haus_x + 40 && y > hy - 52 && y < hy - 34) c = dach;                             // Kamin
        if (x >= haus_x && x < haus_x + haus_b && y > hy - 28) c = wand;
        if (dy > 0 && dy < 24) c = misch(c, dach, grenz(dy * 1.22f - fabsf(x + 0.5f - mx) + 0.5f));           // Dach
        for (int f : {haus_x + 7, haus_x + 28})
          if (x >= f && x < f + 11 && y > hy - 21 && y < hy - 9) c = scheibe_f;
      }
      if (h.fenster && h.hell < 0.6f) {   // Lichtschein vor dem Haus
        float dx = (x - haus_x - haus_b / 2.0f) / 64, dy = (y - hy + 6) / 26, d = dx * dx + dy * dy;
        if (d < 1) c = misch(c, rgb(0xFFC55C), 0.30f * (1 - d) * (1 - h.hell));
      }
      if (h.nebel > 0 && y > HORIZONT - 60) c = misch(c, h.horizont, h.nebel * weich((y - HORIZONT + 60) / 50.0f) * (1 - 0.6f * grenz((y - HORIZONT) / 60.0f)) * rand_u);
      if (h.regen) {
        int s = x + y / 3, k = s / 11;
        uint32_t w = wuerfel(k * 31u + ((y + (wuerfel(k) % 40)) / 40) * 977u);
        if (s % 11 == (int) (w % 11) && (y + wuerfel(k) % 40) % 40 < 13 && w % 3) c = misch(c, rgb(0xDCE8F5), 0.36f * rand_n);
      }
      if (h.schnee) {
        int k = x / 16, l = y / 14;
        uint32_t w = wuerfel(k * 131u + l * 7001u);
        float dx = x - k * 16 - 3 - (int) (w % 10), dy = y - l * 14 - 3 - (int) ((w >> 8) % 8), r = 1.2f + ((w >> 16) % 14) / 10.0f;
        if (w % 5 < 2) c = misch(c, rgb(0xFFFFFF), 0.85f * rand_n * grenz(r + 0.5f - sqrtf(dx * dx + dy * dy)));
      }
      z[j * 800 + x] = punkt(c, x, y);
    }
  }
}

// ---------- Himmel auf die Seiten bringen
static const uint32_t GLAS = 0x0A1830, KNOPF = 0xFFFFFE, SPUR = 0xFFFFFD, DRUCK = 0xFFFFFC, FREI = 0xFFFFFB;   // Platzhalter wie im Generator
static const uint32_t DUNKEL = 0x10203A;

struct HimmelStand {
  uint16_t *start = nullptr, *unter = nullptr, *bild = nullptr;   // Streifen Startseite, Streifen Unterseiten, Landschaft
  lv_image_dsc_t d_start{}, d_unter{}, d_bild{};
  Himmel ziel;                 // neuester Stand
  uint32_t neu = 0, gemalt = 0, unten = 0;   // Prüfzahl: gewünscht / auf der Startseite / auf den Unterseiten
  int zeile = -1;              // nächste Zeile der Landschaft, -1 = fertig
  float glas_hell = -1;
  lv_obj_t *seite = nullptr;
  lv_style_t *glas = nullptr;
};
inline HimmelStand &hs() { static HimmelStand s; return s; }

// Glas: am Tag dunkel (weiße Schrift auf hellem Himmel), nachts ein heller Schimmer (sonst wären die Karten unsichtbar)
inline void glas_setzen(float hell) {
  HimmelStand &s = hs();
  if (fabsf(hell - s.glas_hell) < 0.03f) return;
  s.glas_hell = hell;
  Rgb c = misch(rgb(0xA3B8EE), rgb(GLAS), weich(hell * 1.6f));
  lv_style_set_bg_color(s.glas, lv_color_make((uint8_t) c.r, (uint8_t) c.g, (uint8_t) c.b));
  lv_style_set_bg_opa(s.glas, (lv_opa_t) (255 * (0.15f + 0.37f * weich(hell * 1.6f))));
  lv_obj_report_style_change(s.glas);
}

inline void himmel_start(lv_obj_t *start, std::vector<lv_obj_t *> seiten, lv_obj_t *bild, lv_style_t *glas) {
  HimmelStand &s = hs();
  esphome::RAMAllocator<uint16_t> ram(esphome::RAMAllocator<uint16_t>::ALLOC_EXTERNAL);
  auto neu = [&](lv_image_dsc_t &d, int w, int h) {
    uint16_t *p = ram.allocate(w * h);
    if (p == nullptr) return p;
    memset(p, 0, w * h * 2);
    d.header.magic = LV_IMAGE_HEADER_MAGIC;
    d.header.cf = LV_COLOR_FORMAT_RGB565;
    d.header.w = w; d.header.h = h; d.header.stride = w * 2;
    d.data_size = w * h * 2;
    d.data = (const uint8_t *) p;
    return p;
  };
  s.start = neu(s.d_start, HIMMEL_B, 480);
  s.unter = neu(s.d_unter, HIMMEL_B, 480);
  s.bild = neu(s.d_bild, 800, BILD_H);
  s.seite = start;
  s.glas = glas;
  if (s.start == nullptr || s.unter == nullptr || s.bild == nullptr) { s.start = nullptr; return; }   // kein Speicher: einfarbiger Hintergrund
  auto streifen = [](lv_obj_t *o, const lv_image_dsc_t *d) {
    lv_obj_set_style_bg_image_src(o, (const void *) d, 0);
    lv_obj_set_style_bg_image_tiled(o, true, 0);
  };
  streifen(start, &s.d_start);
  lv_obj_set_style_bg_image_src(bild, (const void *) &s.d_bild, 0);
  seiten.push_back(start);
  for (lv_obj_t *p : seiten) {
    if (p != start) streifen(p, &s.d_unter);
    for (uint32_t i = 0; i < lv_obj_get_child_count(p); i++) {   // Tasten direkt auf der Seite: Glas wie die Karten
      lv_obj_t *k = lv_obj_get_child(p, i);
      if (lv_obj_check_type(k, &lv_button_class)) lv_obj_add_style(k, glas, 0);
    }
  }
}

// Neuer Stand aus Home Assistant; ohne Sonnenstand (HA nicht erreichbar) grob nach der Uhr
inline void himmel_neu(float hoehe, float richtung, const std::string &wetter, bool licht, float uhr, time_t jetzt) {
  HimmelStand &s = hs();
  if (s.start == nullptr) return;
  if (std::isnan(hoehe) || std::isnan(richtung)) {
    hoehe = std::isnan(uhr) ? 25 : 30 * cosf((uhr - 12.5f) / 12 * 3.14159f) - 2;
    richtung = std::isnan(uhr) ? 180 : uhr * 15;
  }
  int grad = (int) roundf(hoehe > -16 ? hoehe : -16);   // tiefer ändert sich nichts mehr
  uint32_t k = 2166136261u;
  for (char c : wetter) k = (k ^ (uint8_t) c) * 16777619u;
  k = (k ^ (uint32_t) (grad + 100)) * 16777619u;
  k = (k ^ (uint32_t) (richtung < 180)) * 16777619u;
  k = (k ^ (uint32_t) licht) * 16777619u;
  k = ((k ^ (uint32_t) (jetzt / 43200)) * 16777619u) | 1;   // Mondphase
  if (k == s.neu) return;
  s.neu = k;
  s.ziel = himmel(hoehe, richtung, richtung < 180, wetter, licht, jetzt);
  s.zeile = 0;
}

// Ein Häppchen malen (alle 40 ms). Die Startseite wird erst neu gezeigt, wenn alles fertig ist.
inline void himmel_schritt(bool startseite) {
  HimmelStand &s = hs();
  if (s.zeile < 0) return;
  int bis = std::min(s.zeile + 6, BILD_H);
  male_bild(s.bild, s.ziel, s.zeile, bis);
  s.zeile = bis;
  if (bis < BILD_H) return;
  s.zeile = -1;
  male_streifen(s.start, s.ziel, true);
  s.gemalt = s.neu;
  if (startseite) glas_setzen(s.ziel.hell);
  lv_obj_invalidate(s.seite);
}

// Beim Öffnen einer Seite, vor dem Zeichnen der Diagramme. Solange eine Unterseite offen ist, bleibt ihr Himmel stehen,
// sonst passten Diagramme und neu gezeichnete Texte nicht mehr zum Rest.
inline void himmel_seite(bool startseite) {
  HimmelStand &s = hs();
  if (s.start == nullptr || s.neu == 0) return;
  if (!startseite && s.unten != s.neu) {
    male_streifen(s.unter, s.ziel, false);
    s.unten = s.neu;
  }
  glas_setzen(s.ziel.hell);
}

// Grund eines Diagramms: dasselbe Stück Himmel mit dem Glas seiner Karte darüber, genau wie LVGL es daneben zeichnet.
// Durchsichtige Zeichenflächen bräuchten doppelt so viel Speicher (4 statt 2 MB).
inline void grund(lv_obj_t *cv, uint32_t bg) {
  HimmelStand &s = hs();
  lv_draw_buf_t *b = lv_canvas_get_draw_buf(cv);
  if (bg != GLAS || s.start == nullptr || b == nullptr || b->header.cf != LV_COLOR_FORMAT_RGB565) {
    lv_canvas_fill_bg(cv, lv_color_hex(bg), LV_OPA_COVER);
    return;
  }
  lv_obj_update_layout(cv);
  lv_area_t a;
  lv_obj_get_coords(cv, &a);
  lv_obj_t *karte = lv_obj_get_parent(cv);
  uint16_t g = lv_color_to_u16(lv_obj_get_style_bg_color(karte, LV_PART_MAIN));
  lv_opa_t o = lv_obj_get_style_bg_opa(karte, LV_PART_MAIN);
  for (int y = 0; y < (int) b->header.h; y++) {
    uint16_t *d = (uint16_t *) (b->data + y * b->header.stride);
    const uint16_t *q = s.unter + std::min(479, std::max(0, (int) a.y1 + y)) * HIMMEL_B;
    uint16_t muster[HIMMEL_B];
    for (int x = 0; x < HIMMEL_B; x++) muster[x] = o < 3 ? q[x] : lv_color_16_16_mix(g, q[x], o);
    for (int x = 0; x < (int) b->header.w; x++) d[x] = muster[(a.x1 + x) % HIMMEL_B];
  }
  lv_obj_invalidate(cv);
}

// Fläche färben; Platzhalter werden zu Glas (Stil der Karte) oder weißem Schimmer
inline void flaeche(lv_obj_t *o, uint32_t f, lv_style_selector_t wo = 0) {
  if (f == GLAS) {
    lv_obj_remove_local_style_prop(o, LV_STYLE_BG_COLOR, wo);
    lv_obj_remove_local_style_prop(o, LV_STYLE_BG_OPA, wo);
    return;
  }
  lv_obj_set_style_bg_color(o, lv_color_hex(f), wo);
  lv_obj_set_style_bg_opa(o, f == KNOPF ? 38 : f == SPUR ? 56 : f == DRUCK ? 71 : f == FREI ? 0 : 255, wo);
}
inline bool ist_hell(uint32_t f) {
  return f < FREI && f != GLAS && (((f >> 16) & 255) * 30 + ((f >> 8) & 255) * 59 + (f & 255) * 11) / 100 > 140;
}

// Gerätefarben (aus Home Assistant) als Schrift: aufhellen, sonst sind Pink und Lila auf dem Glas schwach
inline uint32_t heller(uint32_t f) {
  Rgb c = misch(rgb(f), rgb(0xFFFFFF), ist_hell(f) ? 0.25f : 0.5f);
  return (uint32_t) c.r << 16 | (uint32_t) c.g << 8 | (uint32_t) c.b;
}

// Taste einfärben; auf hellen Farben wird die Schrift dunkel
inline void taste(lv_obj_t *b, uint32_t farbe) {
  flaeche(b, farbe);
  bool hell = ist_hell(farbe) || farbe == 0xFFFFFF;
  for (uint32_t i = 0; i < lv_obj_get_child_count(b); i++) {
    lv_obj_t *t = lv_obj_get_child(b, i);
    if (hell) lv_obj_set_style_text_color(t, lv_color_hex(DUNKEL), 0);
    else if (lv_color_eq(lv_obj_get_style_text_color(t, LV_PART_MAIN), lv_color_hex(DUNKEL)))
      lv_obj_set_style_text_color(t, lv_color_hex(0xFFFFFF), 0);
  }
}

// Kachel mit Zustand (Kinder: Symbol, Name, Zustand): an = helle Farbe mit dunkler Schrift, aus = Glas
inline void kachel(lv_obj_t *b, bool an, uint32_t farbe) {
  flaeche(b, an ? farbe : GLAS);
  for (uint32_t i = 0; i < lv_obj_get_child_count(b); i++)
    lv_obj_set_style_text_color(lv_obj_get_child(b, i), lv_color_hex(an && ist_hell(farbe) ? DUNKEL : an || i == 1 ? 0xFFFFFF : 0xD3DEED), 0);
}

// Leiste rechts: aktiver Bereich als weißer Kreis
inline void leiste(std::initializer_list<lv_obj_t *> tasten, int aktiv) {
  int k = 0;
  for (lv_obj_t *b : tasten) {
    bool an = k++ == aktiv;
    lv_obj_set_state(b, LV_STATE_CHECKED, an);
    lv_obj_set_style_text_color(lv_obj_get_child(b, 0), lv_color_hex(an ? DUNKEL : 0xFFFFFF), 0);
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
    linie(L, 0, y, W - 1, y, 0xFFFFFF, 1, LV_OPA_20, 4);
  }
}

// Verlauf als Linie mit zarter Flaeche darunter, rechtsbuendig (letzter Wert = rechter Rand).
// n = Anzahl Werte fuer die volle Breite, min_spanne = kleinste y-Spanne (sonst wirkt Rauschen riesig).
// ab_null = y-Achse beginnt bei 0 (fuer Leistungen), sonst automatisch um min..max.
inline Spanne zeichne_linie(lv_obj_t *cv, int W, int H, const std::vector<float> &alle, int n, uint32_t farbe,
                            uint32_t bg, float min_spanne, int raster_y, bool ab_null = false) {
  std::vector<float> v(alle.size() > (size_t) n ? alle.end() - n : alle.begin(), alle.end());
  grund(cv, bg);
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
  grund(cv, bg);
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
  r.radius = 3;
  for (size_t k = 0; k < v.size(); k++) {
    if (std::isnan(v[k])) continue;
    int x1 = (int) ((k + off) * W / n), x2 = (int) ((k + off + 1) * W / n) - 3;
    if (x2 < x1) x2 = x1;
    int y = Y(v[k]);
    lv_area_t a;
    a.x1 = x1; a.x2 = x2;
    a.y1 = y < y0 ? y : y0;
    a.y2 = y < y0 ? y0 : y;
    if (a.y2 - a.y1 < 1) a.y1 = a.y2 - 1;
    r.bg_color = lv_color_hex(k + 1 == v.size() ? 0xFFFFFF : v[k] >= 0 ? c_pos : c_neg);
    lv_draw_rect(&L, &r, &a);
    paket(&L);
  }
  linie(&L, 0, y0, W - 1, y0, 0xFFFFFF, 1, LV_OPA_40);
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
  grund(cv, bg);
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
    r.bg_color = lv_color_hex(0xFFFFFF);
    r.bg_opa = LV_OPA_20;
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
  grund(cv, bg);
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
  linie(&L, 0, y0, W - 1, y0, 0xFFFFFF, 1, LV_OPA_40);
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
  grund(cv, bg);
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
    if (k < (int) o1.size()) text(o1[k], ty, 0xFFFFFF);
    if (k < (int) o2.size()) text(o2[k], ty + (o1.empty() ? 0 : 20), 0xD3DEED);
    if (k < (int) un.size()) text(un[k], bottom + 3, k == n - 1 ? 0xFFFFFF : 0xD3DEED);
  }
  linie(&L, 0, bottom, W - 1, bottom, 0xFFFFFF, 1, LV_OPA_40);
  ebene_ende(cv, &L);
}

// Kompressor der Waermepumpe: je Abschnitt ein Balken mit dem Anteil "an" (0..100 %, feste Skala)
// und oben eine Marke fuer jeden Abschnitt mit Kompressorstart (starts > 0).
inline void zeichne_kompressor(lv_obj_t *cv, int W, int H, const std::vector<float> &anteil_alle,
                               const std::vector<float> &starts_alle, int n, uint32_t farbe, uint32_t c_start,
                               uint32_t bg) {
  auto anteil = letzte(anteil_alle, n), starts = letzte(starts_alle, n);
  grund(cv, bg);
  lv_layer_t L;
  ebene_start(cv, &L);
  const int top = 7;  // Platz fuer die Start-Marken
  linie(&L, 0, top, W - 1, top, 0xFFFFFF, 1, LV_OPA_20, 4);  // 100 %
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

// Symbolfarbe: Sonne gelb, Regen und Schnee blau, Gewitter gelb-orange, sonst weiß
inline uint32_t wetter_farbe(const std::string &c) {
  if (c == "sunny" || c == "partlycloudy") return 0xFFD45E;
  if (c.find("lightning") == 0) return 0xFFBC7A;
  if (c == "rainy" || c == "pouring" || c == "hail" || c.find("snowy") == 0) return 0xA6D0FF;
  return 0xFFFFFF;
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
    case 'm': return 0xE3C3AE;
    case 'g': return 0xFFA9D2;
    case 's': return 0xA6D0FF;
    case 'f': return 0xF0F4FA;
    case 'r': return 0xFFBC7A;
    case 'b': return 0xFF9C94;
    case 'h': return 0xFFD45E;
    default: return 0x86EAB2;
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
  grund(cv, bg);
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
      r.bg_color = lv_color_hex(0xFFFFFF);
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
    t.color = lv_color_hex(d == heute ? DUNKEL : d < heute ? 0xA9BAD2 : wochenende ? 0xD2C2FF : 0xFFFFFF);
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
