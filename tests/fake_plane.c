/* fake_plane.c - stands in for graph30.c in a build made with --fake-plane: takes the pictures, and "shows" each 20 ms later. For the emulator only.
 * SPDX-License-Identifier: GPL-3.0-or-later */
#include "../src/unit.h"
#include "../src/graph30.h"
static int state, placed;
static volatile int covered;                            /* the car has said that something comes over the screen */
static u32 due[256], given, shown;
static int fake_w;

static void note_tag(void);
static int at_x, at_y, at_w, at_h;
/* The plane lies ABOVE the window. The emulator is told where it is, by a look for a file of that name (tests/emulate.py). */
static void tell(void)
{
  wchar_t n[80];
  if (placed && !covered && state == G30_PICTURE) wsprintfW(n, L"\\plane\\%d\\%d\\%d\\%d", at_x, at_y, at_w, at_h); else wsprintfW(n, L"\\plane\\off");
  ihu_file_exists(n);
}
static int alone;
static int kept;                                        /* a whole picture has gone in since the last drop: graph30.c has what it needs to give again */
static u32 back_at;                                     /* when the pictures that are given again have come out */
static void away(int keep)
{
  if (state == G30_PICTURE) state = G30_READY;
  if (!keep) kept = 0;
  back_at = keep && kept && given ? GetTickCount() + 100 : 0;
  tell();
}
int graph30_left_alone(void) { return alone; }
int graph30_open(int w, int h, int from, int wide, int dw, int dh) { LOG("[fake] open %dx%d %d %d as %dx%d", w, h, from, wide, dw, dh); fake_w = w; given = shown = 0; kept = 0; back_at = 0; alone = ihu_file_exists(L"\\UH1\\leftopen"); if (alone) { state = G30_NONE; return -1; } if (ihu_file_exists(L"\\UH1\\busy")) { state = G30_NONE; return -1; } if (ihu_file_exists(L"\\UH1\\slow")) Sleep(3000); state = ihu_file_exists(L"\\UH1\\cut") && wide != w ? G30_FAILED : G30_READY; if (w < 896 && h > 576 && dw > 320 && ihu_file_exists(L"\\UH1\\nonarrow")) { state = G30_FAILED; return 0; } return 1; }
void graph30_give(const u8 *p, u32 n)
{
  int pic = 0, key = 0;
  for (u32 i = 0; i + 3 < n; i++) if (!p[i] && !p[i + 1] && p[i + 2] == 1 && ((p[i + 3] & 31) == 1 || (p[i + 3] & 31) == 5)) { pic = 1; key |= (p[i + 3] & 31) == 5; }
  if (!pic || !state) return;
  if (key) kept = 1;
  if (!kept && shown) return;                            /* it builds on what is gone: a whole one first */
  note_tag(); due[given++ & 255] = GetTickCount() + 20;
  if (key && state == G30_READY && shown) back_at = GetTickCount() + 20;
}
int graph30_close(void) { if (state) LOG("[fake] close: %u given, %u shown", given, shown); state = G30_NONE; tell(); return 1; }
int graph30_state(void) { return state == G30_PICTURE && (covered || ihu_file_exists(L"\\UH1\\aside")) ? G30_READY : state; }
const char *graph30_error(void) { return ""; }
unsigned graph30_shown(void) { if (back_at && placed && (int)(GetTickCount() - back_at) >= 0) { back_at = 0; if (state == G30_READY) { state = G30_PICTURE; tell(); } } while (placed && !ihu_file_exists(L"\\UH1\\blank") && shown < given && (int)(GetTickCount() - due[shown & 255]) >= 0) { shown++; if (state != G30_PICTURE) { state = G30_PICTURE; tell(); } } return shown; }
int graph30_wants_key(void) { return (state == G30_READY && shown && !kept && placed) || (state && !given && ihu_file_exists(L"\\UH1\\nokey")); }      /* as if no whole picture had come yet */
volatile unsigned graph30_tag;
static u32 tags[256];
volatile int graph30_tell, graph30_all;
unsigned graph30_told(void) { return (unsigned)(fake_w < 896 && graph30_tell != 1 ? 960 : fake_w); }
unsigned graph30_draw_time(unsigned *most) { *most = 9000; return 5000; }
unsigned graph30_waiting(void) { return 0; }
unsigned graph30_left_out(void) { return 0; }
void graph30_skip(void) {}
unsigned graph30_last(unsigned *tag, unsigned *tick) { unsigned n = graph30_shown(); *tag = n ? tags[(n - 1) & 255] : 0; *tick = GetTickCount(); return n; }
int graph30_held(void) { return covered || ihu_file_exists(L"\\UH1\\held"); }      /* as if the camera had the display */
unsigned graph30_joins(void) { return 0; }
int graph30_idle(void) { return 1; }
void graph30_place(int x, int y, int w, int h)
{
  int was = placed, moved = x != at_x || y != at_y || w != at_w || h != at_h;
  if (w > 0 && !placed) LOG("[fake] up");
  placed = w > 0 && h > 0; at_x = x; at_y = y; at_w = w; at_h = h;
  if (placed) LOG("[fake] place %d,%d %dx%d", x, y, w, h); else LOG("[fake] away");
  if (!placed) away(0); else if (was && moved) away(1); else { if (!was && kept && shown) back_at = GetTickCount() + 100; tell(); }
}
void graph30_lift(void) { LOG("[fake] lift"); placed = 0; away(1); }
void graph30_car_says(int s) { if (s >= 0 && s <= 4) { covered = s < 2; tell(); LOG("[fake] the car says %d: %s", s, covered ? "covered" : "free"); } }
int graph30_rows(void) { return 0; }
void graph30_resize(int dw, int dh) { LOG("[fake] size %dx%d", dw, dh); if (dw != at_w || dh != at_h) away(1); }
int graph30_waits(void) { return covered || ihu_file_exists(L"\\UH1\\aside"); }
void graph30_check(void) {}
void graph30_end(void) {}
/* and the emulator is told the number of each picture as it goes into the decoder, by a look for a file of that name */
static void note_tag(void) { wchar_t n[24]; tags[given & 255] = graph30_tag; wsprintfW(n, L"\\pic\\%u", graph30_tag); ihu_file_exists(n); }
