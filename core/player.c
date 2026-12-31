/* player.c - see player.h. The controls, the hold that winds, and the way the colours of the glow move are after Senstream (mackattack3k and gltshhh),
 * core/browse.c and core/glow.c. SPDX-License-Identifier: GPL-3.0-only */
#include "player.h"
#include "settings.h"

enum { INK = 0xF1F5F9, DIM = 0x94A3B8, CARD = 0x1C2130, ACCENT = 0x3B82F6 };
enum { STAYS = 450, AGAIN_MS = 700, LOST_MS = 20000, COMMANDS = 8, GLOW_MS = 33 };
enum { H_NONE, H_TOGGLE, H_EARLIER, H_LATER, H_PREVIOUS, H_NEXT, H_BAR, H_FULL, H_SUBS, H_SPEED, H_LIKE, HITS };
enum { CHAPTERS = 64, PARTS = 64, SAID = 601 };
static const short SPEEDS[] = { 100, 125, 150, 200, 75 };

static media m;
static int on, shown, hidden_shows;
static u32 touched;
static u32 base, base_at, waits;                       /* what was seen at base_at; what waits in the car */
static int local;                                      /* base is the car's own, the phone has not answered yet */
static rect hit[HITS], bar, note_button, film_is;
static struct { int down, id, x, y, side; u32 at, to; } finger;      /* side: -1 back, 1 on, if this finger winds when it stays */
static struct { int what, side, others; u32 at, told; } key;         /* the button of the car that is down */
static struct { int on; u32 at, to; } wind;                          /* the film is wound: where it is by now */
static command queue[COMMANDS];
static int queued;
static u32 drawn_second = 0xFFFFFFFFu;
static int cols, rows;
static u8 aim[GLOW_ROWS][GLOW_COLS][3];
static float is[GLOW_ROWS][GLOW_COLS][3];
static u32 stepped;
static struct { u32 ms; char title[60]; } chapter[CHAPTERS];
static struct { u32 from, to; u32 rgb; } part[PARTS];
static int chapters, parts, chapter_drawn = -1;
static char said[SAID];

static int runs(void) { return m.playing && !m.loading; }
static u32 pace(void) { return m.speed ? (u32)m.speed : 100; }      /* 0: the phone has not said, and there is no button for it */
/* the time of the film that is seen: the phone says where its player is, and what waits in the car has not been seen yet */
static u32 seen(u32 now)
{
  u32 gone = now - base_at, t = runs() ? base + gone / 100 * pace() + gone % 100 * pace() / 100 : local ? base : m.position > waits ? m.position - waits : 0;
  return m.duration && t > m.duration ? m.duration : t;
}
int pl_on(void) { return on; }
int pl_shown(void) { return on && shown; }
void pl_waiting(u32 ms) { waits = ms; }

void pl_media(const media *x, u32 now)
{
  if (!x || (!x->title[0] && !x->author[0])) { on = shown = queued = cols = rows = chapters = parts = 0; said[0] = 0; memset(&m, 0, sizeof m); memset(&finger, 0, sizeof finger); memset(&key, 0, sizeof key); wind.on = 0; return; }
  if (wind.on && !str_eq(m.title, x->title)) { wind.on = 0; key.side = finger.side = 0; }      /* another film has begun: it was not meant */
  m = *x; on = 1; local = 0; base_at = now;
  base = m.position > waits ? m.position - waits : 0;
}

void pl_subtitle(const char *t) { str_copy(said, sizeof said, t); }
static int current(u32 ms) { int c = -1; while (c + 1 < chapters && chapter[c + 1].ms <= ms) c++; return c; }
static u32 number_at(const u8 *p, u32 *i, u32 end)
{
  u32 v = 0;
  while (*i < end && p[*i] == ' ') (*i)++;
  while (*i < end && p[*i] >= '0' && p[*i] <= '9' && v < 400000000) v = v * 10 + p[(*i)++] - '0';
  return v;
}
void pl_marks(const u8 *p, u32 n)                      /* "c MS TITLE" and "s FROM TO KIND", one in each line */
{
  chapters = parts = 0; chapter_drawn = -1;
  for (u32 i = 0, end; i < n; i = end + 1) {
    for (end = i; end < n && p[end] != '\n'; end++) {}
    u32 stop = end > i && p[end - 1] == '\r' ? end - 1 : end, at = i + 2;
    if (stop < i + 3 || p[i + 1] != ' ') continue;
    if (p[i] == 'c' && chapters < CHAPTERS) {
      chapter[chapters].ms = number_at(p, &at, stop);
      if (at < stop && p[at] == ' ') at++;
      u32 k = stop - at;
      if (k > sizeof chapter[0].title - 1) for (k = sizeof chapter[0].title - 1; k && (p[at + k] & 0xC0) == 0x80; k--) {}
      memcpy(chapter[chapters].title, p + at, k); chapter[chapters].title[k] = 0;
      chapters++;
    } else if (p[i] == 's' && parts < PARTS) {
      u32 from = number_at(p, &at, stop), to = number_at(p, &at, stop);
      if (at < stop && p[at] == ' ') at++;
      if (to <= from) continue;
      part[parts].from = from; part[parts].to = to;
      part[parts++].rgb = at < stop && p[at] == 's' && at + 1 < stop && p[at + 1] == 'p' ? 0x22C55E : 0xF59E0B;      /* "sponsor" in green, the others in amber */
    }
  }
}
static int extras(void) { return on && (m.subtitles > 0 || m.like >= 0 || m.speed > 0); }
int pl_head(int tiny) { return tiny && extras() ? TINY_HEAD + 40 : tiny ? TINY_HEAD : HEAD; }

/* ---- subtitles ---- */
static float letters_px(int tiny)
{
  static const float HIGH[4] = { 20, 26, 32, 48 };
  int k = g_set.sub_size;
  return HIGH[tiny && k > 1 ? 1 : k];                  /* the small window has no rows for large ones */
}
/* two lines in the small window, else three; two of the very large ones, so that a 16:9 film keeps its width */
static int text_most(int tiny) { return tiny || letters_px(tiny) > 40 ? 2 : 3; }
int pl_text_rows(int tiny)
{
  if (!on || !(m.subtitles == 2 || (m.subtitles < 0 && said[0]))) return 0;
  return ((int)(letters_px(tiny) * 1.3f) * text_most(tiny) + 8 + 3) & ~3;
}
static float text_wide(const char *s, float px) { int size = px > 26 ? BIG : px > 20 ? NORMAL : SMALL; return d_width(size, s) * px / (px > 26 ? 40 : px > 20 ? 26 : 20); }
static void text_line(float cx, float y, const char *s, float px, float most)
{
  float w = text_wide(s, px), x, o = px > 30 ? 3 : 2;
  if (w > most) w = most;
  x = cx - w / 2;
  if (g_set.sub_back) d_box(x - px / 4, y - px * 0.98f, w + px / 2, px * 1.3f, 4, 0, g_set.sub_back == 1 ? 0.45f : 0.85f);
  if (g_set.sub_edge == 1) for (int k = 0; k < 4; k++) d_text_scaled(px, x + (k & 1 ? o : -o), y + (k & 2 ? o : -o), s, 0, 1);
  if (g_set.sub_edge == 2) d_text_scaled(px, x + o, y + o, s, 0, 1);
  d_text_scaled(px, x, y, s, (u32)g_set.sub_colour, 1);
}
/* the lines of what is said, parted again where they are too wide; at most as many as have rows */
static int text_lines(float px, float most, int fit, char line[][SAID / 2])
{
  int n = 0;
  for (const char *s = said; *s && n < fit; ) {
    char word[SAID / 2];
    u32 len = 0, good = 0;
    const char *after = s;
    while (*s == ' ') s++;
    for (const char *p = s; ; p++) {
      if (!*p || *p == '\n' || *p == ' ') {
        if (len >= sizeof word - 1) break;
        word[len] = 0;
        if (text_wide(word, px) > most && good) break;
        good = len; after = *p ? p + 1 : p;
        if (!*p || *p == '\n') break;
      }
      if (len >= sizeof word - 2) { good = len; after = p; break; }
      if (*p != '\r') word[len++] = *p;
    }
    if (good) { memcpy(line[n], word, good); line[n++][good] = 0; }
    if (after == s && !good) break;
    s = after;
  }
  return n;
}
static void subtitles(rect area, rect film, int tiny, float head, float foot)
{
  static char line[3][SAID / 2];
  int rows_kept = pl_text_rows(tiny);
  if (!rows_kept || !said[0] || (tiny && shown)) return;
  float px = letters_px(tiny), step = (float)(int)(px * 1.3f), most = area.w - 48, cx = area.x + area.w / 2;
  float top = g_set.sub_above ? film.y - (float)rows_kept : film.y + film.h, floor = area.y + area.h - foot;
  if (top < area.y + head - 1 || top + (float)rows_kept > floor + 1) return;      /* the film has not moved yet */
  int n = text_lines(px, most, text_most(tiny), line);
  float y = g_set.sub_above ? film.y - (float)n * step - 4 : film.y + film.h + 4;      /* close to the film */
  for (int i = 0; i < n; i++) text_line(cx, y + (float)i * step + px, line[i], px, most);
}

static void say(int what, int button, u32 position)
{
  if (queued == COMMANDS) return;
  queue[queued].what = (u8)what; queue[queued].button = (u8)button; queue[queued++].position = position;
}
int pl_command(command *c)
{
  if (!queued) return 0;
  *c = queue[0];
  memmove(queue, queue + 1, (u32)--queued * sizeof *queue);
  return 1;
}
static void toggle(int by_button, u32 now)             /* the new state is shown at once */
{
  base = seen(now); base_at = now; local = 1;
  m.playing = !m.playing;
  say(CMD_TOGGLE, by_button, 0);
}
static void seek(u32 to, int by_button, u32 now)
{
  base = to; m.position = to; base_at = now; local = 1;
  say(CMD_SEEK, by_button, to);
}
static int seekable(void) { return !m.live && m.duration; }
static int wound(int by_button, u32 now) { if (!wind.on) return 0; wind.on = 0; seek(wind.to, by_button, now); return 1; }      /* the film goes where it was let go */

/* ---- the buttons of the car ---- */
static void press(int what, u32 now) { if (what == CMD_TOGGLE) toggle(1, now); else say(what, 1, 0); }
/* Next and previous count when they are let go: held, they wind. The car tells the press and the release of each (seen 38 times out of 38). Should
 * only one of them come, or a press be told again and again, it is still one press. */
int pl_button(int what, int down, u32 now)
{
  int same = key.what == what, others = key.others && same, side = key.side;
  if (!on || (others && !down)) { memset(&key, 0, sizeof key); if (down) { key.what = what; key.others = 1; } return 0; }      /* no film: the whole press is another's */
  if (down) {
    if (same && !others && (side || now - key.told < AGAIN_MS)) { key.told = now; return 1; }
    memset(&key, 0, sizeof key);
    key.what = what; key.at = key.told = now;
    key.side = !seekable() ? 0 : what == CMD_NEXT ? 1 : what == CMD_PREVIOUS ? -1 : 0;
    if (!key.side) press(what, now);
    return 1;
  }
  memset(&key, 0, sizeof key);
  if (!same || (side && !wound(1, now))) press(what, now);
  return 1;
}

/* ---- the finger ---- */
static int inside(rect r, int x, int y) { return r.w > 0 && (float)x >= r.x && (float)x < r.x + r.w && (float)y >= r.y && (float)y < r.y + r.h; }
static u32 at_bar(int x)
{
  float k = bar.w > 0 ? ((float)x - bar.x) / bar.w : 0;
  k = k < 0 ? 0 : k > 1 ? 1 : k;
  return (u32)(k * (float)(m.duration / 100)) * 100;
}
static u32 jumped(u32 from, int by)
{
  int t = (int)from + by, end = (int)m.duration - 3000;
  if (t > end) t = end;
  return t < 0 ? 0 : (u32)t;
}
void pl_let_go(void) { if (finger.down && !key.side) wind.on = 0; memset(&finger, 0, sizeof finger); }
int pl_touch(int kind, int x, int y, int tiny, u32 now)
{
  (void)tiny;
  touched = now;
  if (kind == 0) {
    memset(&finger, 0, sizeof finger);
    finger.down = 1; finger.x = x; finger.y = y; finger.at = now;
    hidden_shows = !shown;
    if (shown) for (int i = 1; i < HITS; i++) if (inside(hit[i], x, y)) finger.id = i;
    if (finger.id == H_BAR) finger.to = at_bar(x);
    else if (finger.id == H_EARLIER || finger.id == H_PREVIOUS) finger.side = -1;
    else if (finger.id == H_LATER || finger.id == H_NEXT) finger.side = 1;
    else if (finger.id == H_NONE && inside(film_is, x, y)) finger.side = (float)x < film_is.x + film_is.w / 3 ? -1 : (float)x > film_is.x + film_is.w * 2 / 3 ? 1 : 0;
  } else if (finger.down && kind == 2) {
    int dx = x - finger.x, dy = y - finger.y;
    if (finger.id == H_NONE && !wind.on && dx * dx + dy * dy > 40 * 40) finger.side = 0;      /* on its way: it does not stay */
    if (finger.id == H_BAR || finger.side) finger.x = x;
    if (finger.id == H_BAR) finger.to = at_bar(x);
  } else if (finger.down && kind == 1) {
    int id = finger.id, what = DO_NOTHING;
    finger.down = 0; finger.id = H_NONE; finger.side = 0;
    if (x <= -1000 && y <= -1000) { if (!key.side) wind.on = 0; return DO_NOTHING; }      /* the unit took the finger back */
    if (!key.side && wound(0, now)) {}
    else if (hidden_shows) shown = 1;
    else if (id == H_BAR) seek(at_bar(x), 0, now);
    else if (id != H_NONE && !inside(hit[id], x, y)) {}
    else if (id == H_NONE) shown = 0;                  /* a second tap, beside the controls */
    else if (id == H_TOGGLE) toggle(0, now);
    else if (id == H_EARLIER) seek(jumped(seen(now), -10000), 0, now);
    else if (id == H_LATER) seek(jumped(seen(now), 30000), 0, now);
    else if (id == H_PREVIOUS) say(CMD_PREVIOUS, 0, 0);
    else if (id == H_NEXT) say(CMD_NEXT, 0, 0);
    else if (id == H_FULL) what = DO_FULL;
    else if (id == H_SUBS) { m.subtitles = m.subtitles == 2 ? 1 : 2; if (m.subtitles != 2) said[0] = 0; say(CMD_SUBTITLES, 0, 0); }
    else if (id == H_LIKE) { m.like = !m.like; say(CMD_LIKE, 0, 0); }
    else if (id == H_SPEED) {
      int k = 0;
      while (k < 4 && SPEEDS[k] != (int)pace()) k++;
      base = seen(now); base_at = now; local = 1; m.speed = SPEEDS[(k + 1) % 5]; say(CMD_SPEED, 0, 0);
    }
    return what;
  }
  return DO_NOTHING;
}

/* ---- what happens by waiting ---- */
static int glow_step(u32 now)
{
  u32 gone = now - stepped;
  if (!cols || gone < GLOW_MS) return 0;
  stepped = now;
  float k = gone > 600 ? 1 : (float)gone / (120 + (float)gone);
  int moved = 0;
  for (int j = 0; j < rows; j++) for (int i = 0; i < cols; i++) for (int c = 0; c < 3; c++) {
    float d = (float)aim[j][i][c] - is[j][i][c];
    if (d > 1.5f || d < -1.5f) { is[j][i][c] += d * k; moved = 1; }
    else if (d != 0) { is[j][i][c] = (float)aim[j][i][c]; moved = 1; }
  }
  return moved;
}
void pl_glow(int c, int r, const u8 *rgb)
{
  if (c < 1 || r < 1 || c > GLOW_COLS || r > GLOW_ROWS) { cols = rows = 0; return; }
  if (c != cols || r != rows) memset(is, 0, sizeof is);     /* it comes up from black */
  cols = c; rows = r;
  for (int j = 0; j < r; j++) for (int i = 0; i < c; i++) memcpy(aim[j][i], rgb + (j * c + i) * 3, 3);
}
int pl_tick(u32 now)
{
  if (!on) return 0;
  int again = glow_step(now);
  if (key.side && now - key.at >= LOST_MS) { wound(1, now); memset(&key, 0, sizeof key); again = 1; }      /* a release that has not come by now will not */
  int side = key.side ? key.side : finger.down ? finger.side : 0;
  u32 stays = now - (key.side ? key.at : finger.at);
  if (side && seekable() && stays >= STAYS) {
    u32 step = wind.on ? now - wind.at : 0;            /* 8 s of the film in a second, then 30, then 90 */
    if (!wind.on) { wind.on = 1; wind.to = seen(now); }
    if (step > 200) step = 200;
    wind.at = touched = now; shown = 1; hidden_shows = 0;
    wind.to = jumped(wind.to, side * (stays < 2000 ? 8 : stays < 4500 ? 30 : 90) * (int)step);
    again = 1;
  }
  if (finger.down) touched = now;
  if (shown && now - touched >= (u32)g_set.controls_ms) { shown = 0; again = 1; }
  if (shown && (seen(now) / 1000 != drawn_second || current(seen(now)) != chapter_drawn)) {      /* noted here: not each frame draws the time */
    drawn_second = seen(now) / 1000; chapter_drawn = current(seen(now)); again = 1;
  }
  return again;
}

/* ---- drawing ---- */
static void clock_text(char *to, int cap, u32 ms)
{
  u32 s = ms / 1000;
  if (s >= 3600) fmt(to, cap, "%d:%02d:%02d", s / 3600, s / 60 % 60, s % 60); else fmt(to, cap, "%d:%02d", s / 60, s % 60);
}
static void centred(int size, float cx, float y, const char *s, float most, u32 rgb)
{
  float w = d_width(size, s);
  if (w > most) w = most;
  d_text(size, cx - w / 2, y, s, most, rgb, 1);
}
static void round_button(int id, float cx, float cy, float r)
{
  hit[id] = (rect){ cx - r - 6, cy - r - 6, 2 * r + 12, 2 * r + 12 };
  int down = (finger.down && finger.id == id) || (key.side && id == (key.side > 0 ? H_NEXT : H_PREVIOUS));
  d_box(cx - r, cy - r, 2 * r, 2 * r, r, down ? 0x3A4356 : CARD, 0.9f);
}
/* the colour of the film's edge next to x, y, darker the farther from the film, and black at the edge of the app */
static u32 light(float x, float y, rect area, rect film, float most)
{
  float u = (x - film.x) / film.w, v = (y - film.y) / film.h;
  float dx = x < film.x ? film.x - x : x > film.x + film.w ? x - film.x - film.w : 0, dy = y < film.y ? film.y - y : y > film.y + film.h ? y - film.y - film.h : 0;
  float d = dx > dy ? dx + dy / 2 : dy + dx / 2;       /* near enough to the distance */
  float f = 1 - d / 300;
  if (g_set.around == AROUND_FILM) {                   /* the whole grid, as large as the app's place, in the film's shape */
    float shape = film.w / film.h, room = area.w / area.h;
    u = (x - area.x) / area.w; v = (y - area.y) / area.h; f = 1;
    if (shape > room) u = 0.5f + (u - 0.5f) * room / shape; else v = 0.5f + (v - 0.5f) * shape / room;
  }
  float edge = x - area.x, other = area.x + area.w - x;
  if (other < edge) edge = other;
  other = y - area.y; if (other < edge) edge = other;
  other = area.y + area.h - y; if (other < edge) edge = other;
  if (f <= 0) return 0;
  f = g_set.around == AROUND_FILM ? most : f * f * most * (edge >= 60 ? 1 : 0.4f + edge / 100);
  u = (u < 0 ? 0 : u > 1 ? 1 : u) * (float)cols - 0.5f; v = (v < 0 ? 0 : v > 1 ? 1 : v) * (float)rows - 0.5f;
  if (u < 0) u = 0;
  if (v < 0) v = 0;
  if (u > (float)(cols - 1)) u = (float)(cols - 1);
  if (v > (float)(rows - 1)) v = (float)(rows - 1);
  int i = (int)u, j = (int)v, i2 = i < cols - 1 ? i + 1 : i, j2 = j < rows - 1 ? j + 1 : j;
  float fx = u - (float)i, fy = v - (float)j;
  u32 rgb = 0;
  for (int c = 0; c < 3; c++) {
    float a = is[j][i][c] * (1 - fx) + is[j][i2][c] * fx, b = is[j2][i][c] * (1 - fx) + is[j2][i2][c] * fx;
    rgb = rgb << 8 | (u32)((a * (1 - fy) + b * fy) * f);
  }
  return rgb;
}
/* a part of the empty place: a few boxes with a colour at each corner, which the graphics processor draws from one to the other */
static void glow_part(rect p, int nx, int ny, rect area, rect film, float most)
{
  if (p.w < 1 || p.h < 1) return;
  float w = p.w / (float)nx, h = p.h / (float)ny;
  for (int j = 0; j < ny; j++) for (int i = 0; i < nx; i++) {
    float x = p.x + w * (float)i, y = p.y + h * (float)j;
    u32 c[4] = { light(x, y, area, film, most), light(x + w, y, area, film, most), light(x, y + h, area, film, most), light(x + w, y + h, area, film, most) };
    if (c[0] | c[1] | c[2] | c[3]) d_shade(x, y, w, h, c);
  }
}
void pl_no_note(void) { note_button = (rect){ 0, 0, 0, 0 }; }
void pl_note(rect r, int tiny, int why)
{
  float high = 56;
  note_button = (rect){ r.x + 60, r.y + r.h - high - 8, r.w - 120, high };
  const char *first = why == 2 ? "Could not open the sound output." : "No car sound: another app has it.";
  centred(tiny ? SMALL : NORMAL, r.x + r.w / 2, r.y + (tiny ? 24 : 28), first, r.w - 24, INK);
  centred(SMALL, r.x + r.w / 2, r.y + (tiny ? 48 : 58), "Close this app and open it again.", r.w - 24, DIM);
  d_box(note_button.x, note_button.y, note_button.w, note_button.h, 12, ACCENT, 1);
  centred(NORMAL, r.x + r.w / 2, note_button.y + high / 2 + 9, "Close app", note_button.w - 20, INK);
}
int pl_note_hit(int x, int y) { return inside(note_button, x, y); }

void pl_draw(rect area, rect film, int tiny, int refused, u32 now)
{
  float x = area.x, y = area.y, w = area.w, h = area.h, cx = x + w / 2, foot_at = film.y + film.h;
  memset(hit, 0, sizeof hit); bar = (rect){ 0, 0, 0, 0 }; film_is = film; pl_no_note();
  d_box(x, y, w, film.y - y, 0, 0, 1);
  d_box(x, film.y, film.x - x, film.h, 0, 0, 1);
  d_box(film.x + film.w, film.y, x + w - film.x - film.w, film.h, 0, 0, 1);
  d_box(x, foot_at, w, y + h - foot_at, 0, 0, 1);
  float light = (float)g_set.light / 100;
  if (g_set.around == AROUND_COLOUR) {
    u32 c = (u32)g_set.around_colour, dark = 0;
    for (int i = 16; i >= 0; i -= 8) dark |= (u32)((float)(c >> i & 255) * light) << i;
    u32 all[4] = { dark, dark, dark, dark };
    float strip[4][4] = { { x, y, w, film.y - y }, { x, foot_at, w, y + h - foot_at }, { x, film.y, film.x - x, film.h }, { film.x + film.w, film.y, x + w - film.x - film.w, film.h } };
    for (int i = 0; i < 4; i++) if (strip[i][2] >= 1 && strip[i][3] >= 1) d_shade(strip[i][0], strip[i][1], strip[i][2], strip[i][3], all);
  } else if (cols && g_set.around != AROUND_BLACK) {
    float most = light * (g_set.around == AROUND_FILM ? 0.7f : 1.08f) * (shown ? 0.62f : 1);
    if (most > 1) most = 1;
    glow_part((rect){ x, y, w, film.y - y }, 8, 5, area, film, most);
    glow_part((rect){ x, foot_at, w, y + h - foot_at }, 8, 5, area, film, most);
    glow_part((rect){ x, film.y, film.x - x, film.h }, 4, 4, area, film, most);
    glow_part((rect){ film.x + film.w, film.y, x + w - film.x - film.w, film.h }, 4, 4, area, film, most);
  }
  /* nothing is put down where the picture still is: it moves first */
  float head = (float)pl_head(tiny), foot = tiny ? TINY_FOOT : FOOT, note = refused ? tiny ? TINY_FOOT : NOTE : 0;
  if (tiny && refused) foot = 0;                       /* in the small window the note has the place of the controls */
  if (!shown) foot = head = 0;
  subtitles(area, film, tiny, head, foot + note);      /* the controls have the place first */
  if (film.y + 1 < y + head || foot_at > y + h - foot - note + 1) return;
  if (refused) pl_note((rect){ x, y + h - foot - note, w, note }, tiny, refused);
  if (!shown) return;
  float right = tiny ? 96 : 24;
  d_text(tiny ? NORMAL : BIG, x + 24, y + (tiny ? 30 : 40), m.title, w - 24 - right, INK, 1);
  /* the small buttons, from the right; the author and the present chapter have what is left of their row */
  float bx = x + w - 16, by = y + (tiny ? 62 : 50), bh = tiny ? 36 : 42;
  int ids[3], count = 0;
  const char *names[3];
  char speed[8];
  if (m.like >= 0) { ids[count] = H_LIKE; names[count++] = "Like"; }
  if (m.speed) {
  if (m.speed % 100) fmt(speed, sizeof speed, m.speed % 10 ? "%d.%02dx" : "%d.%dx", m.speed / 100, m.speed % 10 ? m.speed % 100 : m.speed % 100 / 10);
  else fmt(speed, sizeof speed, "%dx", m.speed / 100);
  ids[count] = H_SPEED; names[count++] = speed;
  }
  if (m.subtitles > 0) { ids[count] = H_SUBS; names[count++] = "Subtitles"; }
  for (int i = 0; i < count; i++) {
    float wide = ids[i] == H_SPEED ? 84 : 104;
    bx -= wide;
    hit[ids[i]] = (rect){ bx, by - 6, wide - 8, bh + 12 };
    int lit = (ids[i] == H_LIKE && m.like == 1) || (ids[i] == H_SUBS && m.subtitles == 2) || (ids[i] == H_SPEED && m.speed != 100);
    d_box(bx, by, wide - 8, bh, 10, lit ? ACCENT : CARD, 0.9f);
    centred(SMALL, bx + (wide - 8) / 2, by + bh / 2 + 7, names[i], wide - 16, INK);
  }
  int c = current(seen(now));
  float room = bx - x - 40;
  if (tiny) d_text(SMALL, x + 24, y + (extras() ? 86 : 54), c >= 0 ? chapter[c].title : m.author, room, c >= 0 ? ACCENT : DIM, 1);      /* no rows for both */
  else {
    d_text(SMALL, x + 24, y + 66, m.author, room, DIM, 1);
    if (c >= 0) d_text(SMALL, x + 24, y + 90, chapter[c].title, room, ACCENT, 1);
  }
  if (tiny) {                                          /* four corners: the full screen */
    float fx = x + w - 44, fy = y + 32;
    hit[H_FULL] = (rect){ x + w - 88, y, 88, TINY_HEAD };
    for (int i = 0; i < 4; i++) {
      float sx = i & 1 ? 1 : -1, sy = i & 2 ? 1 : -1, px = fx + sx * 14, py = fy + sy * 14;
      d_box(px - (sx > 0 ? 10 : 0), py - 1.7f, 10, 3.4f, 1.6f, INK, 1);
      d_box(px - 1.7f, py - (sy > 0 ? 10 : 0), 3.4f, 10, 1.6f, INK, 1);
    }
  }
  if (tiny && refused) return;
  float cy = y + h - (tiny ? 90 : 130), big = tiny ? 36 : 52, small = tiny ? 30 : 40;
  if (seekable()) {
    round_button(H_EARLIER, cx - 130, cy, small); centred(SMALL, cx - 130, cy + 7, "-10 s", 80, INK);
    round_button(H_LATER, cx + 130, cy, small); centred(SMALL, cx + 130, cy + 7, "+30 s", 80, INK);
  }
  if (m.previous) { round_button(H_PREVIOUS, cx - 240, cy, small); d_triangle(cx - 236, cy, -13, INK, 1); d_box(cx - 254, cy - 13, 4, 26, 1.5f, INK, 1); }
  if (m.next) { round_button(H_NEXT, cx + 240, cy, small); d_triangle(cx + 236, cy, 13, INK, 1); d_box(cx + 250, cy - 13, 4, 26, 1.5f, INK, 1); }
  round_button(H_TOGGLE, cx, cy, big);
  if (m.playing) { d_box(cx - 16, cy - 21, 10, 42, 2.5f, INK, 1); d_box(cx + 6, cy - 21, 10, 42, 2.5f, INK, 1); } else d_triangle(cx + 2, cy, 23, INK, 1);
  u32 t = wind.on ? wind.to : finger.down && finger.id == H_BAR ? finger.to : seen(now);
  if (!seekable()) return;                             /* live, or a length that is not known: no slider */
  char text[24];
  float k = (float)(t / 100) / (float)(m.duration / 100 ? m.duration / 100 : 1), ly = y + h - (tiny ? 28 : 44), high = tiny ? 25 : 30;
  if (k > 1) k = 1;
  bar = (rect){ x + 110, ly - 3, w - 220, 6 };
  hit[H_BAR] = (rect){ bar.x - 20, ly - high, bar.w + 40, 2 * high };
  d_box(bar.x, bar.y, bar.w, bar.h, 3, INK, 0.25f);
  d_box(bar.x, bar.y, bar.w * k, bar.h, 3, ACCENT, 1);
  float total = (float)(m.duration / 100 ? m.duration / 100 : 1);
  for (int i = 0; i < parts; i++) {
    float a = (float)(part[i].from / 100) / total, b = (float)(part[i].to / 100) / total;
    if (a < 1) d_box(bar.x + bar.w * a, bar.y - 2, bar.w * ((b > 1 ? 1 : b) - a) + 2, bar.h + 4, 1, part[i].rgb, 1);
  }
  for (int i = 0; i < chapters; i++)                   /* a line where each begins */
    if (chapter[i].ms && chapter[i].ms < m.duration) d_box(bar.x + bar.w * ((float)(chapter[i].ms / 100) / total) - 1.5f, bar.y - 6, 3, bar.h + 12, 1, INK, 0.9f);
  float knob = finger.down && finger.id == H_BAR ? 14 : 9;
  d_box(bar.x + bar.w * k - knob, ly - knob, 2 * knob, 2 * knob, knob, INK, 1);
  clock_text(text, sizeof text, t); d_text(SMALL, bar.x - 18 - d_width(SMALL, text), ly + 7, text, 100, INK, 1);
  clock_text(text, sizeof text, m.duration); d_text(SMALL, bar.x + bar.w + 18, ly + 7, text, 100, DIM, 1);
}
