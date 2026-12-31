/* stage.c - the picture on the unit's video plane: joined, shown, taken away and let go in order. After nordprobe's run.c.
 * SPDX-License-Identifier: GPL-3.0-or-later */
#include "unit.h"
#include "graph30.h"
#include "../core/os.h"
#include "../core/page.h"
#include "../core/fit.h"
#include "../core/settings.h"
#include "stage.h"

volatile int hole_want, hole_is, app_shown, app_close, app_quit, app_ending, hidden_music;
static volatile int pictures, cut;
static u32 closing;                                    /* when stage_close found the picture held; 0: nothing waits to be closed */

void result(const char *f, ...)
{
  char t[400];
  va_list ap;
  va_start(ap, f); fmt_v(t, sizeof t, f, ap); va_end(ap);
  LOG("[app] %s", t);
  ui_warn(t);                                          /* what ui_say says of the connection is not written over */
}
static u32 divide(u64 a, u32 b, u32 *rest)             /* the program has no 64-bit division of its own */
{
  u64 r = 0;
  u32 q = 0;
  for (int i = 63; i >= 0; i--) { r = r << 1 | (a >> i & 1); q <<= 1; if (r >= b) { r -= b; q |= 1; } }
  *rest = (u32)r;
  return q;
}
u32 us(void)
{
  static int (*count)(u64 *);
  static u64 rate, begin;
  static int looked;
  u64 v = 0;
  if (!looked) {
    looked = 1;
    HANDLE d = dll_load("coredll.dll");
    int (*f)(u64 *) = dll_function(d, "QueryPerformanceFrequency");
    count = dll_function(d, "QueryPerformanceCounter");
    if (!count || !f || !f(&rate) || rate < 10000 || rate >> 32) count = 0; else count(&begin);
  }
  if (!count || !count(&v)) return GetTickCount() * 1000;
  u32 rest, unused, whole = divide(v - begin, (u32)rate, &rest);
  return whole * 1000000 + divide((u64)rest * 1000000, (u32)rate, &unused);
}

/* The mark against a loop of crashes, playing.txt: '1' while a picture is up that has not yet been up for STEADY ms, else '0'; then how many runs have
 * ended with '1' since the last picture that was up that long. A short run that ends well between them does not clear the count: it proves little. The car switched off during a stream, or the app closed by the unit, is no crash: the mark is '0' again by then, or
 * it is the first time. */
enum { STEADY = 10000 };
static int ended_so;
static lock marks;
static volatile int sound_run;                         /* the mark is to become '0': written by the thread of the files, as a picture is up */
static volatile u32 marked;                            /* when the mark became '1'; 0: it is '0' */
static void mark(int up)
{
  char t[2] = { (char)('0' + up), (char)('0' + ended_so) };
  os_save("playing.txt", t, 2);
}
/* on the disk before the unit's decoder is touched: a start that takes the unit down is known the next time, see screen.c */
void video_mark(void) { lock_in(&marks); marked = GetTickCount() | 1; mark(1); lock_out(&marks); log_flush(); }
void stage_steady(void)
{
  if (!marked || GetTickCount() - marked < STEADY) return;
  marked = 0; ended_so = 0; sound_run = 1;
  LOG("[stage] the picture has been up for %d s: this run is taken to be sound", STEADY / 1000);
}
void stage_files(void)
{
  if (!sound_run) return;
  lock_in(&marks);
  sound_run = 0;
  if (!marked) mark(0);
  lock_out(&marks);
}
int stage_crashed(void)                                /* at the start of the app */
{
  lock_init(&marks);                                   /* no picture has been up yet */
  u32 n = 0;
  u8 *t = os_load("playing.txt", &n);
  int up = t && n && t[0] == '1';
  ended_so = t && n > 1 && t[1] >= '0' && t[1] <= '9' ? t[1] - '0' : 0;
  if (t) os_free(t);
  if (up) {
    if (ended_so < 9) ended_so++;
    LOGE("[screen] the last run ended with a picture up, %d since the last sound one", ended_so);
    mark(0);
  }
  return ended_so >= 2;
}

int run_pictures(void) { return pictures; }
int run_stop(void) { return app_ending || (!app_shown && !hidden_music); }
int stage_cut_off(void) { return cut; }
void run_cut(void) { if (!pictures) return; cut = 1; graph30_place(0, 0, 0, 0); }

static fitted seen, whole, filled;                     /* how the picture lies: now, with nothing else on the page, and in the small window without bars */
static int filled_how;
static int stream_w, stream_h, left, top;                        /* left, top: from the area's top left corner */
/* The plane lies above the window: it gets the picture's own rectangle and no more, or it would hide what is beside the picture. */
static void place(void) { int x, y, aw, ah; ui_area(&x, &y, &aw, &ah); graph30_place(x + left, y + top, seen.dw, seen.dh); }
static volatile int lifted;                            /* the app's place has changed under a film: the plane is off until it is laid anew */
void stage_lift(void) { if (pictures && !cut) { graph30_lift(); lifted = 1; } }
/* for the strip, the controls and the note: the same columns, moved, and smaller in the same shape only if there is no room else. A film that fills the
 * small window keeps that shape beside the controls too: another one would need new filters */
static void lay(void)
{
  int x, y, aw, ah, head, foot, centre;
  ui_area(&x, &y, &aw, &ah);
  ui_lines(g_set.overlay);
  ui_room(&head, &foot, &centre);
  int how = centre && ui_small() ? g_set.fit_small : 0, controls = ui_controls();
  if (how && (!controls || filled_how != how)) filled = fit_stretched(whole, stream_h, aw, controls ? ah : ah - head - foot, how == FIT_FILL ? 15 : 900);
  filled_how = how;
  fitted of = how ? filled : whole;
  seen = of;
  if (seen.dh > ah - head - foot) { seen.dh = (ah - head - foot) & ~3; seen.dw = (of.dw * seen.dh / of.dh) & ~3; }
  left = (aw - seen.dw) / 2 & ~3;
  top = centre ? (ah - seen.dh) / 2 & ~3 : 0;
  if (top > ah - foot - seen.dh) top = (ah - foot - seen.dh) & ~3;
  if (top < head) top = head;
}

static int open_as(int W, int H, int how)
{
  int x, y, aw, ah, r = -1;
  ui_area(&x, &y, &aw, &ah);
  if (ui_small()) { aw = 748; ah = 856; }              /* "whole" is for the full view too; lay() makes it small for the small window */
  whole = fit(W, H, aw, ah, how);
  stream_w = W; stream_h = H; filled_how = 0;
  lay();
  if (cut || !app_shown) return 0;
  r = graph30_open(W, H, seen.from, seen.wide, seen.dw, seen.dh);     /* one try: the thread of the socket is not to sleep here */
  if (r != 1) return r < 0 ? -1 : 0;
  if (!cut) place();
  if (cut || car_stops() || !app_shown) { cut = 1; graph30_place(0, 0, 0, 0); }      /* said meanwhile */
  return !cut;
}
int stage_open(int W, int H, int how)
{
  if (stage_closing()) return -1;                      /* the last one is still held */
  cut = 0; pictures = 1; lifted = 0;
  LOG("[stage] a picture begins; while driving: %s", g_set.drive ? "allowed" : "blocked");
  video_mark();
  return open_as(W, H, how);
}
void stage_lay(void)                                   /* the strip, the controls or the note come or go while the picture is up */
{
  int w = seen.dw, h = seen.dh, x = left, y = top;
  if (!pictures || cut) return;
  int moved = lifted;
  lifted = 0;
  lay();
  if (!moved && seen.dh == h && seen.dw == w && left == x && top == y) return;
  if (hole_want) ui_stage(left, top, seen.dw, seen.dh);
  if (seen.dh != h || seen.dw != w) graph30_resize(seen.dw, seen.dh);
  place();
  if (cut || car_stops() || !app_shown) { cut = 1; graph30_place(0, 0, 0, 0); }      /* said meanwhile */
}
/* the window stays solid until there is a picture behind it */
void stage_show(void) { if (pictures && !cut) { ui_shape(seen.from, seen.wide, stream_w); ui_stage(left, top, seen.dw, seen.dh); hole_want = 1; } }
void stage_hide(void) { if (pictures) { graph30_place(0, 0, 0, 0); ui_stage(0, 0, 0, 0); hole_want = 0; } }
void stage_close(void)
{
  if (!pictures) return;
  graph30_place(0, 0, 0, 0);
  ui_stage(0, 0, 0, 0);
  hole_want = 0;
  /* the camera has the display: what is left of our picture is taken away after it. Nobody waits here for that, see stage_closing */
  if (!closing) closing = GetTickCount() | 1;
  stage_closing();
}
int stage_closing(void)                                /* often, from the thread that calls stage_close. 1: the last picture is not let go yet */
{
  if (!closing) return 0;
  if (graph30_held() && (int)(GetTickCount() - closing) < 60000) return 1;
  closing = 0;
  graph30_close();
  pictures = 0;
  lock_in(&marks);
  marked = 0; sound_run = 0; mark(0);
  lock_out(&marks);
  return 0;
}
