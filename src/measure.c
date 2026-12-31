/* measure.c - the car's test of its own screen: can it show 748x856 and 896x1024 at 60 pictures a second, and how many does it show. No phone or
 * network: the pictures are in the package (tools/make_measure.py). What is found is in the log, in lines that begin with [measure], and in
 * data\selftest.txt for CAPS. Only while parked. SPDX-License-Identifier: GPL-3.0-or-later */
#include "unit.h"
#include "graph30.h"
#include "stage.h"
#include "../core/os.h"
#include "../core/page.h"
#include "../core/fit.h"
#include "../core/settings.h"

/* parked: only that, whatever "driving" says. ui_small: the app is a tile */
static int stopped(void) { return car_moving || car_stops() || !app_shown || ui_small(); }

enum { REFUSED = -1, NOTHING_OUT = -2, CUT = -3 };      /* the filters do not join; they do, and no picture comes out; the test did not come to its end */
enum { LASTS = 3500, WARMS = 700, COMES = 3000 };

/* The pictures of one file, again and again, at 60 a second, all drawn. Gives the pictures shown a second, or one of the above. */
static int one(int w, int h)
{
  static u32 came[256];
  char name[40];
  int result = CUT, up = 0;
  u32 n = 0, at = 0, given = 0, seen = 0, sum = 0, count = 0, most = 0, first = 0, begin, begin_seen = 0, slowest = 0;
  fmt(name, sizeof name, "content/measure/%dx%d.pic", w, h);
  u8 *d = os_load(name, &n);
  if (!d) { LOGE("[measure] %s is missing", name); return CUT; }
  graph30_all = 1;
  int joined = stage_open(w, h, FIT_WHOLE);
  for (u32 t = GetTickCount(); joined < 0 && !stopped() && GetTickCount() - t < 5000; ) { Sleep(250); joined = stage_open(w, h, FIT_WHOLE); }
  if (joined > 0) {
    u32 start = us(), late = 0;
    begin = GetTickCount();
    for (;;) {
      u32 now = GetTickCount(), tag, tick, k = graph30_last(&tag, &tick);
      int s = graph30_state();
      if (stopped() || stage_cut_off() || graph30_held() || s == G30_HUNG) break;
      if (s == G30_FAILED) { result = NOTHING_OUT; break; }
      if (up && s != G30_PICTURE) break;               /* something has come over it, the camera for one */
      up |= s == G30_PICTURE;
      if (k != seen) {
        if (!seen) { first = now; stage_show(); LOG("[measure] the first picture after %u ms", now - begin); }
        seen = k;
        if (begin_seen) { u32 age = tick - came[tag & 255]; sum += age; count++; if (age > most) most = age; }
      }
      if (first && !begin_seen && now - first >= WARMS) { begin_seen = seen; graph30_draw_time(&slowest); begin = now; }
      if (begin_seen && now - begin >= LASTS) {
        result = (int)(((seen - begin_seen) * 1000 + (now - begin) / 2) / (now - begin));
        u32 draw = graph30_draw_time(&slowest);
        LOG("[measure] %dx%d told as %u, 60 a second: %d shown a second, the renderer's call %u.%u ms, at most %u, in the decoder %u ms, at most %u", w, h, graph30_told(), result,
            draw / 1000, draw / 100 % 10, slowest / 1000, count ? sum / count : 0, most);
        break;
      }
      if (!first && now - begin > COMES) { if (!graph30_waits()) result = NOTHING_OUT; LOG("[measure] %dx%d told as %u: no picture in %d s", w, h, graph30_told(), COMES / 1000); break; }
      if (graph30_wants_key()) at = 0;
      /* as many as the pace asks for; what the decoder has not taken yet is not made longer */
      u32 due = (us() - start) / 1000 * 60 / 1000;
      if (given + late < due) {
        if (graph30_waiting() >= 3) late = due - given;
        else {
          if (at + 4 > n) at = 0;
          u32 size = (u32)d[at] << 24 | (u32)d[at + 1] << 16 | (u32)d[at + 2] << 8 | d[at + 3];
          if (size > n - at - 4) { LOGE("[measure] %s is damaged", name); break; }
          came[given & 255] = now; graph30_tag = given++;
          graph30_give(d + at + 4, size); at += 4 + size;
        }
      } else Sleep(1);
    }
  } else if (graph30_state() == G30_FAILED && !stage_cut_off()) result = REFUSED;       /* not: the decoder was busy, or the screen was taken */
  if (stopped()) result = CUT;
  LOG("[measure] %dx%d is over: %s", w, h, graph30_error()[0] ? graph30_error() : "fine");
  stage_hide(); stage_close();
  graph30_all = 0;
  os_free(d);
  return result;
}

/* "bad" is kept only after two starts of the app that failed: one failure can be one that passes (a queue is held, no thread, a damaged stream).
 * Until then the file says that nothing is known, and the car tests itself again at its next start. */
static int struck;                                     /* this run has counted its failure */
void selftest_load(tested *t)
{
  u32 n = 0;
  u8 *p = os_load("selftest.txt", &n);
  int v[5] = { 0 };                                    /* done exact shown896 shown748 failed */
  memset(t, 0, sizeof *t);
  if (p) for (u32 i = 0, k = 0; i < n && k < 5; i++) { if (p[i] >= '0' && p[i] <= '9') v[k] = v[k] * 10 + p[i] - '0'; else if (p[i] == ' ') k++; }
  t->done = v[0] == 1; t->exact = v[1] <= EXACT_BAD ? v[1] : EXACT_UNKNOWN; t->shown896 = v[2]; t->shown748 = v[3]; t->failed = v[4];
  if (p) os_free(p);
}
void selftest_save(const tested *t)
{
  char b[64];
  int once = t->exact == EXACT_BAD && t->failed < 2;
  int n = fmt(b, sizeof b, "%d %d %d %d %d\n", once ? 0 : t->done, once ? EXACT_UNKNOWN : t->exact, t->shown896, t->shown748, t->failed);
  os_save("selftest.txt", b, (u32)n);
}
void selftest_exact(tested *t, int good)
{
  if (good) t->failed = 0;
  else if (!struck) { struck = 1; t->failed++; }
  t->exact = good ? EXACT_GOOD : EXACT_BAD;
  if (!good) t->shown748 = 0;
  selftest_save(t);
}

int selftest_run(tested *t)
{
  int narrow, wide = CUT;
  LOG("[measure] begins");
  int lines = g_set.overlay;                           /* no strip: the pictures are measured in full size. Nothing reads the phone meanwhile */
  g_set.overlay = 0;
  narrow = one(748, 856);
  if (narrow != CUT) {
    for (u32 b = GetTickCount(); !stopped() && GetTickCount() - b < 400; ) Sleep(20);
    if (!stopped()) wide = one(896, 1024);
  }
  g_set.overlay = lines;
  if (narrow == CUT || wide == CUT) { LOG("[measure] ends, cut short: nothing is recorded"); return 0; }
  t->done = 1;
  t->shown748 = narrow > 0 ? narrow : 0;
  t->shown896 = wide > 0 ? wide : 0;
  selftest_exact(t, narrow > 0);
  LOG("[measure] ends");
  return 1;
}
