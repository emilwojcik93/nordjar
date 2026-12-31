/* page.c - see page.h. SPDX-License-Identifier: GPL-3.0-or-later */
#include "page.h"
#include "player.h"
#include "settings.h"
#include "os.h"

enum { EDGE = 16, BACK = 0x0B0D12, CARD = 0x1C2130, INK = 0xF1F5F9, DIM = 0x94A3B8, AMBER = 0xF59E0B, GREEN = 0x166534, RED = 0x991B1B };
enum { FINGERS = 10, ROOM = 128 };
volatile int ui_dirty = 1;
static int ax, ay, aw = 748, ah = 856, tiny, refused, stage_x, stage_y, stage_w, stage_h, stage_from, stage_wide = 1, stage_of = 1, state = ST_NOPHONE, broken, answer, touching, rows;
static char said[204], question[120], warning[200], line[204];
static rect yes, no, full;
static struct { int used, id; u16 x, y; } finger[FINGERS];
static ui_finger queue[ROOM];
static int queued;

static const struct { const char *big, *help; } TEXT[STATES] = {
  { "No phone found", "Connect a USB cable and turn on USB tethering on the phone. If tethering turns off, close Android Auto+. No cable: connect the car to the phone's hotspot." },
  { "Phone does not answer", "Open " APP_NAME " on the phone." },
  { "Reconnecting to the phone", "Please wait." },
  { "Allow the car on the phone", "The phone asks if this car may connect." },
  { "Phone refused", "" },
  { "Connected to the phone", PHONE_ASK },
  { "Phone is connecting to the PC", "Please wait." },
  { "Picture is starting", "Please wait." },
  { "Car is moving", "The picture comes back when the car stops." },
  { "Error on the phone", "" },
  { "Testing the car screen", "This takes about 10 seconds. Do not close the app." },
  { "Car cannot show this size", "The phone picks a smaller one." },
  { "No picture until parking is confirmed", PHONE_ASK " again." },
  { "Car decoder does not answer", "Restart the IHU." },
  { "Car gives no random numbers", "Restart the IHU." },
  { "Car decoder is busy", "Fully close other apps that show a picture. If that does not help, restart the IHU." },
};

#define LOCKED(x) do { os_lock(LOCK_UI); x; os_unlock(LOCK_UI); ui_dirty = 1; } while (0)
static void put(int phase, int f)                      /* locked. A move that finds little room is left out: downs and ups never are */
{
  if (queued >= (phase == 1 ? ROOM - 2 * FINGERS : ROOM)) return;
  queue[queued].finger = (u8)f; queue[queued].phase = (u8)phase; queue[queued].x = finger[f].x; queue[queued++].y = finger[f].y;
}
static void let_go(void) { for (int f = 0; f < FINGERS; f++) if (finger[f].used) { put(3, f); finger[f].used = 0; } }      /* locked */

void ui_place(int x, int y, int w, int h, int small) { LOCKED(ax = x; ay = y; aw = w; ah = h; tiny = small; if (small) let_go(); pl_let_go()); }
void ui_area(int *x, int *y, int *w, int *h) { *x = ax; *y = ay; *w = aw; *h = ah; }
int ui_small(void) { return tiny; }
void ui_state(int s, const char *t)
{
  os_lock(LOCK_UI);
  if (s != state || !str_eq(said, t)) { state = s; str_copy(said, sizeof said, t); ui_dirty = 1; }
  os_unlock(LOCK_UI);
}
void ui_ask(const char *q)
{
  os_lock(LOCK_UI);
  if (!str_eq(question, q)) { str_copy(question, sizeof question, q); answer = 0; ui_dirty = 1; }
  os_unlock(LOCK_UI);
}
int ui_answer(void) { os_lock(LOCK_UI); int r = answer; answer = 0; os_unlock(LOCK_UI); return r; }
void ui_warn(const char *t) { LOCKED(str_copy(warning, sizeof warning, t)); }
void ui_overlay(const char *t) { LOCKED(str_copy(line, sizeof line, t)); }
void ui_lines(int n) { os_lock(LOCK_UI); if (rows != n) { rows = n; ui_dirty = 1; } os_unlock(LOCK_UI); }
void ui_broken(void) { LOCKED(broken = 1); }
void ui_stage(int x, int y, int w, int h) { LOCKED(stage_x = x; stage_y = y; stage_w = w; stage_h = h; if (!h) { let_go(); pl_let_go(); }); }
int ui_controls(void) { os_lock(LOCK_UI); int r = pl_shown(); os_unlock(LOCK_UI); return r; }
void ui_room(int *head, int *foot, int *centre)
{
  os_lock(LOCK_UI);
  int strip = rows ? STRIP_EDGE + STRIP_LINE * rows : 0;
  *head = 0; *foot = strip; *centre = pl_on();
  /* In the full view a film has one place: the rows of the controls are kept free all the time. Only the small window has them when they are there */
  if (pl_on() && (!tiny || pl_shown())) { *head = pl_head(tiny); *foot = tiny ? TINY_FOOT : FOOT; }
  if (refused) *foot = tiny ? TINY_FOOT : pl_on() ? FOOT + NOTE : NOTE;
  int text = pl_on() && !(tiny && pl_shown()) ? pl_text_rows(tiny) : 0;      /* the rows of the subtitles, the same for each line: the film does not jump.
                                                        * The small window has no rows for them beside the controls: they wait */
  if (text) { if (g_set.sub_above) *head += text; else *foot += text; }
  os_unlock(LOCK_UI);
}
void ui_media(const media *x) { LOCKED(pl_media(x, os_ticks())); }
int ui_film(void) { os_lock(LOCK_UI); int r = pl_on(); os_unlock(LOCK_UI); return r; }
void ui_waiting(u32 ms) { os_lock(LOCK_UI); pl_waiting(ms); os_unlock(LOCK_UI); }
void ui_glow(int cols, int lines, const u8 *rgb) { LOCKED(pl_glow(cols, lines, rgb)); }
void ui_refused(int on) { os_lock(LOCK_UI); if (refused != on) { refused = on; ui_dirty = 1; } os_unlock(LOCK_UI); }
int ui_button(int cmd, int down) { os_lock(LOCK_UI); int r = pl_button(cmd, down, os_ticks()); os_unlock(LOCK_UI); ui_dirty |= r; return r; }
int ui_command(command *c) { os_lock(LOCK_UI); int r = pl_command(c); os_unlock(LOCK_UI); return r; }
void ui_tick(void) { os_lock(LOCK_UI); if (pl_tick(os_ticks())) ui_dirty = 1; os_unlock(LOCK_UI); }
void ui_subtitle(const char *t) { LOCKED(pl_subtitle(t)); }
void ui_marks(const u8 *t, u32 n) { LOCKED(pl_marks(t, n)); }
void ui_shape(int from, int wide, int of) { LOCKED(stage_from = from; stage_wide = wide; stage_of = of > 0 ? of : 1); }
void ui_touching(int on) { LOCKED(touching = on; if (!on) let_go()); }
void ui_touch_reset(void) { LOCKED(memset(finger, 0, sizeof finger); queued = 0; touching = 0); }
int ui_touches(ui_finger *out, int most)
{
  os_lock(LOCK_UI);
  int n = queued < most ? queued : most;
  memcpy(out, queue, (u32)n * sizeof *out);
  queued -= n;
  if (queued) memmove(queue, queue + n, (u32)queued * sizeof *queue);
  os_unlock(LOCK_UI);
  return n;
}

static void stream_at(int x, int y, u16 *to_x, u16 *to_y)      /* locked, and a picture is up: a place on the screen to one of the whole stream */
{
  int px = x - ax - stage_x, py = y - ay - stage_y;
  px = px < 0 ? 0 : px >= stage_w ? stage_w - 1 : px;
  py = py < 0 ? 0 : py >= stage_h ? stage_h - 1 : py;
  u32 col = (u32)stage_from * 256 + (u32)px * (u32)stage_wide * 256 / (u32)(stage_w > 1 ? stage_w - 1 : 1);      /* in 1/256 of a column */
  u32 v = col / (u32)stage_of * 65535 / 256 + col % (u32)stage_of * 65535 / 256 / (u32)stage_of;
  *to_x = (u16)(v > 65535 ? 65535 : v);
  *to_y = (u16)((u32)py * 65535 / (u32)(stage_h > 1 ? stage_h - 1 : 1));
}
static int inside(rect r, int x, int y) { return (float)x >= r.x && (float)x < r.x + r.w && (float)y >= r.y && (float)y < r.y + r.h; }
int ui_touch(int kind, int id, int x, int y)
{
  int what = DO_NOTHING, f = -1, back = kind == 1 && x <= -1000 && y <= -1000;
  os_lock(LOCK_UI);
  for (int i = 0; i < FINGERS; i++) if (finger[i].used && finger[i].id == id) f = i;
  if (stage_h && pl_on()) {                            /* a film of the car's player: every finger is for the controls */
    static int one = -1;                               /* the first finger only */
    if (kind == 1 && !back && pl_note_hit(x, y)) { what = DO_CLOSE; one = -1; pl_let_go(); }
    else if (!kind && one < 0) { one = id; pl_touch(0, x, y, tiny, os_ticks()); }
    else if (id == one) { what = pl_touch(kind, x, y, tiny, os_ticks()); if (kind == 1) one = -1; }
    else if (!kind) { one = id; pl_touch(0, x, y, tiny, os_ticks()); }      /* the other one's end was not told */
  } else if (stage_h && !tiny) {                       /* a picture: fingers on it are the phone's, if it wants them. No menu */
    if (kind == 1 && !back && f < 0 && pl_note_hit(x, y)) what = DO_CLOSE;
    if (!kind && f < 0 && touching && x >= ax + stage_x && x < ax + stage_x + stage_w && y >= ay + stage_y && y < ay + stage_y + stage_h)
      for (int i = 0; i < FINGERS; i++) if (!finger[i].used) { f = i; finger[i].used = 1; finger[i].id = id; stream_at(x, y, &finger[i].x, &finger[i].y); put(0, i); break; }
    if (kind && f >= 0) {
      if (!back) stream_at(x, y, &finger[f].x, &finger[f].y);
      put(back ? 3 : kind == 1 ? 2 : 1, f);
      if (kind == 1) finger[f].used = 0;
    }
  } else if (kind == 1 && !back) {                     /* a button is pressed where the finger comes up */
    if (pl_note_hit(x, y)) what = DO_CLOSE;
    else if (tiny) { if (inside(full, x, y)) what = DO_FULL; }
    else if (question[0]) { if (inside(yes, x, y)) answer = what = DO_YES; else if (inside(no, x, y)) answer = what = DO_NO; }
  }
  os_unlock(LOCK_UI);
  ui_dirty = 1;
  return what;
}

/* ---- drawing ---- */
static void button(rect r, const char *text, u32 rgb)
{
  d_box(r.x, r.y, r.w, r.h, 12, rgb, 1);
  d_text(NORMAL, r.x + (r.w - d_width(NORMAL, text)) / 2, r.y + r.h / 2 + 9, text, r.w - 10, INK, 1);
}
static float words(int size, float x, float y, const char *s, float most, float step, int lines, u32 rgb)      /* in the middle; gives where the next begin */
{
  if (!s[0]) return y;
  int n = d_lines(size, x, y, s, most, step, lines, rgb, 0, 0);
  if (n == 1) d_text(size, x + (most - d_width(size, s)) / 2, y, s, most, rgb, 1); else d_lines(size, x, y, s, most, step, lines, rgb, 1, 1);
  return y + (float)n * step;
}
/* locked. A line that is too wide is written smaller, and cut at a character if that is not enough */
static void strip(float x, float y, float most)
{
  const char *s = line;
  for (int i = 0; i < rows && *s; i++, y += STRIP_LINE) {
    char one[sizeof line];
    u32 n = 0;
    for (; *s && *s != '\n'; s++) if (*s != '\r') one[n++] = *s;
    one[n] = 0;
    if (*s) s++;
    d_text(d_width(NORMAL, one) <= most ? NORMAL : SMALL, x, y + 22, one, most, INK, 1);
  }
}
int ui_frame(u32 ticks, rect *film)
{
  (void)ticks;
  memset(film, 0, sizeof *film);
  os_lock(LOCK_UI);
  ui_dirty = 0;
  d_clip((rect){ 0, 0, 768, 1024 });
  float x = (float)ax, y = (float)ay, w = (float)aw, h = (float)ah, in = w - 2 * EDGE;
  yes = no = full = (rect){ 0, 0, 0, 0 };
  pl_no_note();
  if (stage_h && pl_on()) {                            /* a film of the car's player */
    rect area = { x, y, w, h }, at = { x + (float)stage_x, y + (float)stage_y, (float)stage_w, (float)stage_h };
    pl_draw(area, at, tiny, refused, os_ticks());
    if (rows && !pl_shown() && !refused && !pl_text_rows(tiny) && stage_y + stage_h + STRIP_EDGE + STRIP_LINE * rows <= ah) strip(x + EDGE, at.y + at.h + STRIP_EDGE / 2, in);
  } else if (stage_h && !tiny) {                       /* around the picture, black, and the strip */
    float left = (float)stage_x, right = left + (float)stage_w, top = y + (float)stage_y, foot = top + (float)stage_h;
    if (stage_y > 0) d_box(x, y, w, (float)stage_y, 0, 0, 1);
    if (stage_x > 0) d_box(x, top, left, (float)stage_h, 0, 0, 1);
    if (right < w) d_box(x + right, top, w - right, (float)stage_h, 0, 0, 1);
    if (stage_y + stage_h < ah) d_box(x, foot, w, y + h - foot, 0, 0, 1);
    if (refused) { if (stage_y + stage_h + NOTE <= ah) pl_note((rect){ x, y + h - NOTE, w, NOTE }, 0, refused); }
    else if (rows && stage_h + STRIP_EDGE + STRIP_LINE * rows <= ah) strip(x + EDGE, foot + STRIP_EDGE / 2, in);
  } else {
    d_box(x, y, w, h, 0, BACK, 1);
    d_text(NORMAL, x + EDGE, y + 40, APP_NAME, in, DIM, 1);
    if (tiny) {
      full = (rect){ x + EDGE, y + 60, in, 62 };
      button(full, "Full screen", CARD);
      d_lines(SMALL, x + EDGE, y + 154, TEXT[state].big, in, 26, 2, INK, 1, 1);
    } else {
      float t = y + h * 3 / 10;
      if (question[0]) {
        words(BIG, x + EDGE, t, question, in, 52, 4, INK);
        yes = (rect){ x + EDGE, y + h - 150, in / 2 - 8, 80 }; no = (rect){ x + EDGE + in / 2 + 8, y + h - 150, in / 2 - 8, 80 };
        button(yes, "Yes", GREEN); button(no, "No", RED);
      } else {
        t = words(BIG, x + EDGE, t, TEXT[state].big, in, 52, 3, INK) + 8;
        words(NORMAL, x + EDGE, t, (state == ST_ERROR || state == ST_REFUSED) && said[0] ? said : TEXT[state].help, in, 34, 6, DIM);
        if (refused) pl_note((rect){ x, y + h - 140 - NOTE, w, NOTE }, 0, refused);
        if (warning[0]) d_lines(SMALL, x + EDGE, y + h - 110, warning, in, 26, 3, AMBER, 1, 1);
      }
      if (broken) d_text(SMALL, x + EDGE, y + h - 130, "App screen did not load. Touch does not work.", in, AMBER, 1);
      d_text(SMALL, x + EDGE, y + h - 20, "Version " APP_VERSION, in, DIM, 1);
    }
  }
  os_unlock(LOCK_UI);
  return 1;
}
