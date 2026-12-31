/* settings.c - see settings.h. SPDX-License-Identifier: GPL-3.0-or-later */
#include "settings.h"

#define FIRST { .hush = 1, .fit = FIT_WHOLE, .sound_delay = 60, .around = AROUND_EDGES, .light = 60, .sub_size = 1, .sub_colour = 0xFFFFFF, .sub_edge = 1, .controls_ms = 5000 }
settings g_set = FIRST;
void set_defaults(void) { static const settings first = FIRST; g_set = first; }

static int number(const char *s)                       /* digits only, -1: no number */
{
  int v = 0, n = 0;
  for (; s[n] >= '0' && s[n] <= '9' && n < 7; n++) v = v * 10 + s[n] - '0';
  return n && !s[n] ? v : -1;
}
static int rgb(const char *s)                          /* RRGGBB, -1: no colour */
{
  int v = 0, n = 0;
  for (; s[n] && n < 6; n++) {
    int c = s[n] | 32, d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
    if (d < 0) return -1;
    v = v * 16 + d;
  }
  return n == 6 && !s[n] ? v : -1;
}
static void one(const char *key, const char *value)
{
  static const char *const fits[FITS] = { "whole", "some", "fill", "stretch" };
  int v = number(value);
  if (str_eq(key, "phone_id")) {                       /* 4 of 0-9 A-F and nothing else: it goes into the log */
    int n = 0;
    while (n < 4 && ((value[n] >= '0' && value[n] <= '9') || (value[n] >= 'A' && value[n] <= 'F'))) n++;
    if (n == 4 && !value[4]) str_copy(g_set.phone, sizeof g_set.phone, value);
    return;
  }
  if (str_eq(key, "fit")) { for (int i = 0; i < FITS; i++) if (str_eq(value, fits[i])) g_set.fit = i; return; }
  if (str_eq(key, "fit_small")) { for (int i = 0; i < FITS; i++) if (i != FIT_SOME && str_eq(value, fits[i])) g_set.fit_small = i; return; }
  if (str_eq(key, "sound_delay")) { if (v >= 40 && v <= 200) g_set.sound_delay = v; return; }
  if (str_eq(key, "if_unknown")) { if (str_eq(value, "parked") || str_eq(value, "ask")) g_set.parked = value[0] == 'p'; return; }
  if (str_eq(key, "after_crash")) { if (str_eq(value, "go") || str_eq(value, "ask")) g_set.go = value[0] == 'g'; return; }
  if (str_eq(key, "film_buffer")) { if (v >= 0 && v <= 2000) g_set.film = v; return; }
  if (str_eq(key, "overlay")) { if (v >= 0 && v <= 3) g_set.overlay = v; return; }
  if (str_eq(key, "around")) {
    static const char *const ways[] = { "black", "edges", "film", "colour" };
    for (int i = 0; i < 4; i++) if (str_eq(value, ways[i])) g_set.around = i;
    return;
  }
  if (str_eq(key, "around_light")) { if (v >= 0 && v <= 100) g_set.light = v; return; }
  if (str_eq(key, "around_colour")) { if (rgb(value) >= 0) g_set.around_colour = rgb(value); return; }
  if (str_eq(key, "sub_colour")) { if (rgb(value) >= 0) g_set.sub_colour = rgb(value); return; }
  if (str_eq(key, "sub_size")) { if (v >= 0 && v <= 3) g_set.sub_size = v; return; }
  if (str_eq(key, "sub_edge")) { if (v >= 0 && v <= 2) g_set.sub_edge = v; return; }
  if (str_eq(key, "sub_back")) { if (v >= 0 && v <= 2) g_set.sub_back = v; return; }
  if (str_eq(key, "sub_place")) { if (str_eq(value, "under") || str_eq(value, "above")) g_set.sub_above = value[0] == 'a'; return; }
  if (str_eq(key, "controls_ms")) { if (v == 3000 || v == 5000 || v == 10000) g_set.controls_ms = v; return; }
  int *flag = str_eq(key, "driving") ? &g_set.drive : str_eq(key, "hush") ? &g_set.hush : str_eq(key, "touch") ? &g_set.touch : str_eq(key, "log") ? &g_set.log :
              str_eq(key, "sound_moving") ? &g_set.sound_moving :
              str_eq(key, "background") ? &g_set.background : str_eq(key, "call") ? &g_set.call : str_eq(key, "log_detail") ? &g_set.detail : 0;
  if (flag && (v == 0 || v == 1)) *flag = v;
}
void set_take(const u8 *p, u32 n)
{
  char line[64];
  for (u32 i = 0; i < n; i++) {
    u32 k = 0;
    int eq = -1;
    for (; i < n && p[i] != '\n'; i++) {
      if (p[i] == '\r' || k >= sizeof line - 1) continue;
      if (p[i] == '=' && eq < 0) { eq = (int)k; line[k++] = 0; } else line[k++] = (char)p[i];
    }
    line[k] = 0;
    if (eq > 0) one(line, line + eq + 1);
  }
}
