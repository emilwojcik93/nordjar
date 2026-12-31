/* screen.c - the connection to the phone: the car shows its picture, plays its sound, sends touches, and says what it can do
 * (docs/PROTOCOL.md, "The car as a display"). Nothing is chosen here: the phone decides. SPDX-License-Identifier: GPL-3.0-or-later */
#include "unit.h"
#include "wire.h"
#include "graph30.h"
#include "stage.h"
#include "film.h"
#include "../core/os.h"
#include "../core/page.h"
#include "../core/settings.h"

enum { BROKEN, ENDED, REFUSES };
enum { NONE, PARKED, CRASHED };                        /* the question that is up */
enum { PICTURE_WAIT = 3000, SIZE_MOST = 1920, LOST_AFTER = 8000, CALL_AFTER = 10000, GLOWS = 24, LINES = 16 };
#ifdef FILMS
enum { PLAYER = WANT_PLAYER };                         /* the car draws the controls of a film itself */
#else
enum { PLAYER = 0 };
#endif
/* what CAPS offers. A stream of another size, as an older phone app sends it, is shown all the same */
#ifdef FILMS
#define SIZES "896x1024,896x960,1280x720,1280x640,960x540,736x416"
#else
#define SIZES "896x1024,784x896,748x856,672x768,560x640,448x512"      /* games: only the shape 7:8 */
#endif
enum { GIVE_UP = 600000 };                             /* ms: a hidden connect has an end */
enum { SILENT = 150 };                                 /* ms without a message, while a stream runs: worth a line */

static tested car;                                     /* what the self-test and the streams have found, kept */
static int died;                                       /* the last two runs ended with a picture up: a person says yes before the next one */
static int confirmed;                                  /* a person has said that the car stands: kept until the app ends. What the car tells counts before it */
static u32 came[256];

/* what belongs to one connection */
static struct {
  int w, h, open, cannot, hung, framed, shown, code, settled, no, asked, first_ready, tried_test, covered;
  u32 retry, key_at, rtt, ready_at, wanted_key, strip_at;
  int alone;                                           /* the decoder is left alone: said on the page */
  char text[204], caps[512];
} c;
static struct { u32 came, shown0, skipped0, sum, count, most, gaps0, hole, loop; } second;
static struct { u32 n, shown, came, skipped, sum, most, rtt, wait, gaps, hole, loop; } ten;     /* the seconds of a picture since the last [car] line */

static int moving(void) { return car_moving && !g_set.drive; }
static int unsure(void) { return !car_told && !g_set.drive && !g_set.parked && !confirmed; }
/* 1: with the tile hidden the sound goes on: "background", while the car has not given it to another */
static int behind(void) { return g_set.background && sound_mine(); }
/* 1: a picture, and its sound, may be there now. A film of the car's player also in the small window */
static int may(void) { return app_shown && (!ui_small() || ui_film()) && !moving() && !unsure() && !died; }
/* 1: the sound may be there: with "sound_moving" also while the car moves */
static int hear(void) { return (app_shown ? !ui_small() || ui_film() : behind()) && (!moving() || g_set.sound_moving) && !unsure() && !died; }
/* 1: the tile is hidden, another app has had the sound for LOST_AFTER without a break, and there is no call: nobody hears or sees this app, so the
 * connection is closed. A prompt of the navigation or a call gives the sound back sooner. The program itself stays: in a car the display stood still for 30 s to
 * 60 s, black, each time after a hidden app of ours had ended itself. Only the person or the car ends it */
static int unheard(void)
{
  static u32 since, called;                            /* 0: not; else the tick, which may be 1 ms ahead */
  u32 now = GetTickCount();
  if (g_set.call) called = now | 1;
  if (!sound_lost) { since = 0; return 0; }
  if (!since) since = now | 1;
  if (app_shown || (called && (int)(now - called) < CALL_AFTER)) return 0;
  return (int)(now - since) >= LOST_AFTER;
}
/* what the driver display shows. Not while another source has the sound: the text there is its own then */
static void display(const char *author, const char *title, int playing) { if (!sound_lost) dim_show(author, title, playing); }
static int had_film;                                   /* a film was loaded on this or an earlier connection: the small window can show one */

static void sound_off(void) { if (sound_state != SOUND_IDLE) sound_play(0); hush_tick(0); }
static void picture_off(void)
{
  if (!c.open) return;
  stage_hide(); stage_close(); film_drop_pictures();
  c.open = c.framed = c.shown = c.covered = 0; c.key_at = 0;
}

static int send_text(link *l, int type, const char *t) { return link_say(l, type, t, (u32)strlen(t)); }

static int send_caps(link *l)                          /* when a value has changed */
{
  static const char *const exact[] = { "unknown", "good", "bad" };
  char t[512];
  int x, y, w, h, n;
  ui_area(&x, &y, &w, &h);
  if ((ui_small() && c.caps[0]) || !c.first_ready) return 1;
  if (ui_small() || !app_shown) { w = 748; h = 856; }  /* a connection that began in the small window or hidden: the place of the full one */
  n = fmt(t, sizeof t, "app=%s\ncar_id=%s\nplace=%dx%d\nsizes=" SIZES "\nexact=%s\n", APP_VERSION, install_id(), w, h, exact[car.exact]);
  if (car.shown896 || car.shown748) {
    n += fmt(t + n, (int)sizeof t - n, "shown=");
    if (car.shown896) n += fmt(t + n, (int)sizeof t - n, "896x1024:%d%s", car.shown896, car.shown748 ? "," : "");
    if (car.shown748) n += fmt(t + n, (int)sizeof t - n, "748x856:%d", car.shown748);
    n += fmt(t + n, (int)sizeof t - n, "\n");
  }
  if (sound_channels) fmt(t + n, (int)sizeof t - n, "sound_channels=%d\nsound_ac3=%d\n", sound_channels, sound_ac3);
  if (str_eq(t, c.caps)) return 1;
  str_copy(c.caps, sizeof c.caps, t);
  LOG("[screen] CAPS: exact=%s, shown 896x1024 %d, 748x856 %d, sound %d channels, AC-3 %d", exact[car.exact], car.shown896, car.shown748, sound_channels, sound_ac3);
  return send_text(l, CAPS, t);
}

static int cannot(link *l, const char *why)
{
  u8 b[4 + 120];
  int n;
  LOGE("[screen] CANNOT %dx%d: %s", c.w, c.h, why);
  picture_off();
  c.cannot = 1;
  to16(b, (u32)c.w); to16(b + 2, (u32)c.h);
  n = fmt((char *)b + 4, 120, "%s", why);
  if (!link_say(l, CANNOT, b, 4 + (u32)n)) return 0;
  if (c.w == 748 && c.h == 856 && car.exact != EXACT_BAD) selftest_exact(&car, 0);
  return send_caps(l);
}

/* the question and the page: what the person is to read now */
static void page(void)
{
  int wanted = c.w && !c.cannot, test = c.first_ready && !car.done && !c.tried_test;
  int heard = c.settled || GetTickCount() - c.ready_at >= 500;      /* "driving" comes with the SETTINGS, after the first READY */
  int ask = c.no || !(wanted || test) || moving() || !app_shown || ui_small() ? NONE : died ? CRASHED : heard && unsure() ? PARKED : NONE;
  int a = ui_answer();
  if (a && c.asked) {
    if (a == DO_YES && c.asked == PARKED) { confirmed = 1; car_begins(); }
    if (a == DO_YES && c.asked == CRASHED) died = 0;
    if (a == DO_NO) c.no = 1;
    LOG("[screen] the person says %s", a == DO_YES ? "yes" : "no");
    ask = NONE;
  }
  c.asked = ask;
  ui_ask(ask == PARKED ? "Is the car parked?" : ask == CRASHED ? "Last time the IHU or the app crashed with a picture on. Try again?" : "");
  if (wanted && moving()) ui_state(ST_DRIVING, "");
  else if (c.no && wanted) ui_state(ST_UNPARKED, "");
  else if (c.hung) ui_state(ST_DECODER, "");
  else if (c.alone && c.w) ui_state(ST_ALONE, "");
  else if (c.cannot) ui_state(ST_CANNOT, "");
  else if (c.code == 3) ui_state(ST_ERROR, c.text);
  else if (c.w) ui_state(ST_COMING, "");
  else if (c.code == 1) ui_state(ST_PC, "");
  else if (c.code == 2) ui_state(ST_COMING, "");
  else ui_state(ST_CONNECTED, "");
}

/* the picture as it is wanted and may be. 0: the connection is broken */
static int picture(link *l)
{
  u32 now = GetTickCount();
  if (c.open && (stage_cut_off() || !may())) {
    LOG("[screen] the picture goes away: %s", moving() ? "the car moves" : "not allowed now");
    picture_off();
    if (!link_say(l, STOP, 0, 0)) return 0;
  }
  if (!c.open && c.w && !c.cannot && !c.hung && may() && !stage_closing() && (!c.retry || (int)(now - c.retry) >= 0)) {
    car_begins();
    c.retry = 0;
    int joined = stage_open(c.w, c.h, g_set.fit);
    c.alone = joined < 0 && graph30_left_alone();
    if (joined > 0) {
      c.open = 1; c.strip_at = 0; second.shown0 = 0; second.skipped0 = graph30_left_out();
      if (sound_state == SOUND_TAKEN || sound_state == SOUND_REFUSED) sound_play(0);      /* the picture is back: the sound is asked for anew */
      if (!link_say(l, START, 0, 0)) return 0;
    } else {
      int failed = graph30_state() == G30_FAILED && !stage_cut_off(), hung = graph30_state() == G30_HUNG;
      stage_close();
      if (hung) c.hung = 1;
      else if (failed) return cannot(l, "the decoder does not join");
      else c.retry = GetTickCount() + 2000;            /* the car has its own picture up, or the camera, or the decoder is left alone */
    }
  }
  if (!c.open) return 1;
  int s = graph30_state();
  u32 tag, tick, n = graph30_last(&tag, &tick);
  if (n != second.shown0 + second.count) {             /* a new one is on the screen */
    u32 age = tick - came[tag & 255];
    u8 b[8];
    second.count = n - second.shown0; second.sum += age; if (age > second.most) second.most = age;
    to32(b, tag); to32(b + 4, age);
    if (!link_say(l, ACK, b, 8)) return 0;
  }
  if (n && !c.shown) { c.shown = 1; c.key_at = 0; stage_show(); }
  if (g_set.overlay) c.strip_at = n;                   /* a smaller picture proves nothing */
  if (n - c.strip_at > 90 && c.w == 748 && c.h == 856 && car.exact != EXACT_GOOD) selftest_exact(&car, 1);
  if (c.framed && graph30_wants_key() && (!c.wanted_key || now - c.wanted_key >= 500)) {
    c.wanted_key = now | 1;
    if (!link_say(l, WANT_KEY, 0, 0)) return 0;
  }
  int covered = c.shown && (graph30_held() || graph30_waits());   /* something else has the display. Not our own change of place: that asks no sound back */
  if (c.covered && !covered && sound_state == SOUND_TAKEN) sound_play(0);
  c.covered = covered;
  if (c.shown && !covered && second.count) stage_steady();      /* frames are shown */
  if (s == G30_HUNG) {                                 /* a STOP, or the phone does not hear a later START */
    c.hung = 1; picture_off();
    if (!link_say(l, STOP, 0, 0)) return 0;
  }
  else if (s == G30_FAILED) {
    if (!c.shown) return cannot(l, "the decoder gives no picture");
    LOGE("[screen] the decoder: %s; once more", graph30_error());
    picture_off(); c.retry = GetTickCount() + 2000;
    if (!link_say(l, STOP, 0, 0)) return 0;
  } else if (c.key_at) {
    if (graph30_waits()) c.key_at = now | 1;           /* something else has the display */
    else if ((int)(now - c.key_at) >= PICTURE_WAIT) return cannot(l, "no picture 3 s after the key frame");
  }
  return 1;
}

static void ready(link *l, const u8 *p, u32 n)
{
  (void)l;
  int w = n >= 14 && p[0] == 1 ? (int)be16(p + 2) : 0, h = w ? (int)be16(p + 4) : 0;
  if (w > SIZE_MOST || h > SIZE_MOST) w = h = 0;
  if (w) LOG("[screen] the phone sends %dx%d, %u a second", w, h, p[1]);
  picture_off();
  c.cannot = c.hung = 0; c.retry = 0;
  if (w && !c.w) c.no = 0;                             /* a new stream: a "no" does not count for it */
  if (!w) { c.no = 0; sound_off(); film_flush(); }
  else if (sound_state == SOUND_TAKEN || sound_state == SOUND_REFUSED) sound_play(0);
  if (w != c.w || h != c.h) memset(&ten, 0, sizeof ten);      /* a [car] line is about one size */
  c.w = w; c.h = h;
  if (!c.first_ready) c.ready_at = GetTickCount();
  c.first_ready = 1;
}

/* a FRAME goes to the decoder: at once, or in film mode when its time has come */
static void give(u32 no, const u8 *p, u32 n, int key)
{
  c.framed = 1; came[no & 255] = GetTickCount(); graph30_tag = no;
  if (key && !c.shown && !c.key_at) c.key_at = GetTickCount() | 1;
  graph30_give(p, n);
}
static void film(u32 now)
{
  picture_held *x;
  while ((x = film_due(now))) { give(x->no, x->d, x->n, x->key); ihu_free(x); }
}

static void sound(const u8 *samples, u32 frames, int channels, u32 time)
{
  if (!hear()) return;
  if (sound_state == SOUND_IDLE) sound_play(1);
  sound_put((const short *)samples, (int)frames, channels, time);
}

/* METRICS may hold numbers and short words. Only the keys of the protocol's table and its characters go into the log, and a value that could be
 * an address is left out: the log can be sent away. One line, at most 400 characters. */
static void metrics(const u8 *p, u32 n)
{
  static const char KEYS[] = " event size fps path codec kbps channels app net link pictures lost dropped queue queue_most host_ms rtt rtt_var sound_dropped keys delay temp battery seconds code by ";
  char line[408];
  u32 used = 7, most = n > 1000 ? 1000 : n;
  memcpy(line, "[phone]", 8);
  for (u32 i = 0, end; i < most; i = end + 1) {
    char key[24];
    u32 k = 0, v, dots = 0, colons = 0;
    for (end = i; end < most && p[end] != '\n'; end++) {}
    if (end == most && n > most) break;                /* cut in the middle */
    u32 stop = end > i && p[end - 1] == '\r' ? end - 1 : end;
    for (v = i; v < stop && p[v] != '=' && k < sizeof key - 3; v++) if (p[v] != ' ') key[++k] = (char)p[v]; else break;
    if (!k || v >= stop || p[v] != '=' || stop - ++v < 1 || stop - v > 16) continue;
    key[0] = ' '; key[k + 1] = ' '; key[k + 2] = 0;
    int known = 0, fine = 1;
    for (const char *s = KEYS; *s && !known; s++) { u32 j = 0; while (key[j] && s[j] == key[j]) j++; known = !key[j]; }
    for (u32 j = v; j < stop; j++) {
      u8 c = p[j];
      dots += c == '.'; colons += c == ':';
      if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '.' || c == ',' || c == ':' || c == '-')) fine = 0;
    }
    if (!known || !fine || dots > 2 || colons > 1 || used + 1 + k + 1 + (stop - v) > 400) continue;
    line[used++] = ' ';
    memcpy(line + used, key + 1, k); used += k;
    line[used++] = '=';
    memcpy(line + used, p + v, stop - v); used += stop - v;
  }
  line[used] = 0;
  if (used > 7) LOG("%s", line);
}

/* ---- the film that the car controls: MEDIA, GLOW and COMMAND. The title and the author are never written to a log ---- */
static struct { u32 time; u8 cols, rows, rgb[16 * 9 * 3]; } glows[GLOWS];
static int glow_first, glow_count;
/* the subtitles that wait for their time, and until when the one that is shown stays. No text of them is written to a log */
static struct { u32 begin, end; char text[601]; } lines[LINES];
static int line_first, line_count, line_shown;
static u32 line_till;
static void lines_drop(void) { line_count = line_shown = 0; ui_subtitle(""); }
static void subtitle_take(const u8 *p, u32 n)
{
  if (n < 8 || n > 608) return;
  if (line_count == LINES) { line_first = (line_first + 1) % LINES; line_count--; }
  int i = (line_first + line_count++) % LINES;
  lines[i].begin = be32(p); lines[i].end = be32(p + 4);
  memcpy(lines[i].text, p + 8, n - 8); lines[i].text[n - 8] = 0;
}
/* in film mode by the film's clock; without one, at once and for as long as the line is meant to stay */
static void subtitle_due(void)
{
  u32 t;
  int clock = g_set.film && film_time(&t);
  if (g_set.film && !clock) return;                    /* the film stands or fills: what is shown stays */
  if (!clock) t = GetTickCount();
  while (line_count && (!clock || (int)(lines[line_first].begin - t) <= 20)) {
    ui_subtitle(lines[line_first].text);
    line_shown = lines[line_first].text[0] != 0;
    line_till = clock ? lines[line_first].end : t + (lines[line_first].end - lines[line_first].begin);
    line_first = (line_first + 1) % LINES; line_count--;
    if (!clock) break;
  }
  if (line_shown && (int)(t - line_till) >= 0) { line_shown = 0; ui_subtitle(""); }
}
static void media_take(const u8 *p, u32 n)
{
  static media x;
  memset(&x, 0, sizeof x);
  x.subtitles = x.like = -1;
  for (u32 i = 0, end; i < n; i = end + 1) {
    u32 eq, stop, v = 0;
    char key[12];
    int digits = 0;
    for (end = i; end < n && p[end] != '\n'; end++) {}
    for (eq = i; eq < end && p[eq] != '='; eq++) {}
    if (eq == end || eq - i >= sizeof key) continue;
    memcpy(key, p + i, eq - i); key[eq - i] = 0;
    stop = p[end - 1] == '\r' ? end - 1 : end;
    char *text = str_eq(key, "title") ? x.title : str_eq(key, "author") ? x.author : 0;
    if (text) {
      u32 k = stop - eq - 1;
      if (k > sizeof x.title - 1) for (k = sizeof x.title - 1; k && (p[eq + 1 + k] & 0xC0) == 0x80; k--) {}      /* at a character */
      memcpy(text, p + eq + 1, k); text[k] = 0;
      continue;
    }
    for (u32 j = eq + 1; j < stop && p[j] >= '0' && p[j] <= '9' && v < 400000000; j++, digits++) v = v * 10 + p[j] - '0';
    if (!digits) continue;
    if (str_eq(key, "playing")) x.playing = v == 1;
    else if (str_eq(key, "loading")) x.loading = v == 1;
    else if (str_eq(key, "live")) x.live = v == 1;
    else if (str_eq(key, "next")) x.next = v == 1;
    else if (str_eq(key, "previous")) x.previous = v == 1;
    else if (str_eq(key, "position")) x.position = v;
    else if (str_eq(key, "duration")) x.duration = v;
    else if (str_eq(key, "speed")) { if (v >= 25 && v <= 400) x.speed = (int)v; }
    else if (str_eq(key, "subtitles")) { if (v <= 2) x.subtitles = (int)v; }
    else if (str_eq(key, "like")) { if (v <= 1) x.like = (int)v; }
  }
  ui_waiting(film_waiting());
  ui_media(&x);
  if (!ui_film()) { glow_count = 0; lines_drop(); }
  else if (x.subtitles == 0 || x.subtitles == 1) lines_drop();
  if (ui_film()) had_film = 1;
  display(x.author, x.title, x.playing);
}
static void film_over(void)                            /* the connection is over */
{
  ui_media(0); ui_glow(0, 0, 0); ui_refused(0); ui_marks(0, 0);
  glow_count = 0;
  lines_drop();
  display("", "", 0);
}
static void glow_take(const u8 *p, u32 n)
{
  if ((g_set.around != AROUND_EDGES && g_set.around != AROUND_FILM) || n < 6 || !p[4] || p[4] > 16 || !p[5] || p[5] > 9 || n != 6 + (u32)p[4] * p[5] * 3) return;
  if (glow_count == GLOWS) { glow_first = (glow_first + 1) % GLOWS; glow_count--; }
  int i = (glow_first + glow_count++) % GLOWS;
  glows[i].time = be32(p); glows[i].cols = p[4]; glows[i].rows = p[5];
  memcpy(glows[i].rgb, p + 6, n - 6);
}
static void glow_due(void)                             /* with the picture of its time */
{
  u32 t;
  while (glow_count) {
    if (g_set.film && (!film_time(&t) || (int)(glows[glow_first].time - t) > 20)) return;
    ui_glow(glows[glow_first].cols, glows[glow_first].rows, glows[glow_first].rgb);
    glow_first = (glow_first + 1) % GLOWS; glow_count--;
  }
}
/* 1: another app took the sound and keeps it. Not for a spoken word of the navigation, and not in a call of the phone. */
enum { SOUND_KEPT = 10000 };
static int sound_kept(void)
{
  static u32 since;
  if (sound_state != SOUND_TAKEN || g_set.call) { since = 0; return 0; }
  if (!since) since = GetTickCount() | 1;
  return (int)(GetTickCount() - since) >= SOUND_KEPT;
}
/* what the fingers and the buttons of the car ask of the phone, and what else the page needs while a film is there. 0: the connection is broken */
static int player(link *l)
{
  static const char *const DO[] = { "", "toggle", "next", "previous", "seek", "subtitles", "speed", "like" };
  command x;
  ui_refused(!app_shown ? 0 : sound_state == SOUND_REFUSED ? sound_lost ? 1 : 2 : sound_kept());      /* another app has it, or the output does not open */
  ui_waiting(film_waiting());
  glow_due();
  subtitle_due();
  ui_tick();
  while (ui_command(&x)) {
    char t[64];
    int n = fmt(t, sizeof t, "do=%s\n", DO[x.what]);
    if (x.what == CMD_SEEK) n += fmt(t + n, (int)sizeof t - n, "position=%u\n", x.position);
    fmt(t + n, (int)sizeof t - n, "by=%s\n", x.button ? "button" : "touch");
    if (!send_text(l, COMMAND, t)) return 0;
  }
  if (c.open) stage_lay();
  return 1;
}

static void take(link *l, const message *m)
{
  switch (m->type) {
    case PONG: if (m->n == 4) c.rtt = GetTickCount() - be32(m->p); break;
    case READY: ready(l, m->p, m->n); break;
    case CONFIG: if (c.open) graph30_give(m->p, m->n); break;
    case FRAME: {
      if (!c.open || m->n < 9) break;
      u32 no = be32(m->p);
      second.came++;
      if (g_set.film) film_picture(be32(m->p + 4), no, m->flags & 1, m->p + 8, m->n - 8);
      else give(no, m->p + 8, m->n - 8, m->flags & 1);
      break; }
    case SOUND: if (m->n == 4 + 1920) sound(m->p + 4, 480, 2, be32(m->p)); break;
    case AUDIO: {
      if (m->n < 8) break;
      int channels = m->p[4];
      u32 frames = be16(m->p + 6);
      if (channels >= 1 && channels <= 8 && frames >= 1 && frames <= 960 && m->n == 8 + frames * (u32)channels * 2) sound(m->p + 8, frames, channels, be32(m->p));
      break; }
    case SETTINGS: {
      int drive = g_set.drive, fit = g_set.fit, buffer = g_set.film;
      char phone[5];
      str_copy(phone, sizeof phone, g_set.phone);
      set_take(m->p, m->n);
      if (!str_eq(phone, g_set.phone)) LOG("[screen] phone id=%s, car id=%s", g_set.phone, install_id());
      if (g_set.detail) LOGD("[detail] settings driving=%d hush=%d fit=%d sound_delay=%d overlay=%d touch=%d log=%d if_unknown=%d after_crash=%d film_buffer=%d sound_moving=%d background=%d call=%d",
                             g_set.drive, g_set.hush, g_set.fit, g_set.sound_delay, g_set.overlay, g_set.touch, g_set.log, g_set.parked, g_set.go, g_set.film, g_set.sound_moving, g_set.background, g_set.call);
      if (!g_set.film != !buffer) { sound_film(g_set.film ? SOUND_HOLDS : SOUND_GAME); LOG("[screen] film mode: %d ms", g_set.film); }
      c.settled = 1;
      log_send(g_set.log);
      if (g_set.parked) car_begins();                  /* a picture that began with "driving" 1 stays, until the car tells that it moves */
      if (g_set.go && died) { died = 0; c.no = 0; }    /* the phone has answered the question */
      if (g_set.parked || g_set.drive) c.no = 0;       /* and this one */
      ui_touching(g_set.touch);
      if (g_set.drive != drive) { LOG("[screen] while driving: %s", g_set.drive ? "allowed" : "blocked"); if (g_set.drive) car_begins(); }
      if (c.open && g_set.fit != fit) { picture_off(); link_say(l, STOP, 0, 0); }   /* other columns: a new decoder, and START again */
      else stage_lay();
      ui_lines(g_set.overlay);
      ui_dirty = 1;                                    /* the look around a film and of its subtitles may be another */
      break; }
    case OVERLAY: {
      char t[204];
      u32 n = m->n < 200 ? m->n : 200;
      memcpy(t, m->p, n); t[n] = 0;
      ui_overlay(t);
      break; }
    case MEDIA: if (PLAYER) media_take(m->p, m->n); break;
    case GLOW: if (PLAYER) glow_take(m->p, m->n); break;
    case SUBTITLE: if (PLAYER) subtitle_take(m->p, m->n); break;
    case MARKS: if (PLAYER != 0 && m->n <= 8000) ui_marks(m->p, m->n); break;
    case FLUSH:
      glow_count = 0;
      lines_drop();
      if (!g_set.film) break;
      film_flush();
      c.framed = 0; c.key_at = 0;                      /* no picture is asked for or waited for until one has come */
      break;
    case METRICS: metrics(m->p, m->n); break;
    case STATE: {
      if (m->n < 1) break;
      u32 n = m->n - 1 < 200 ? m->n - 1 : 200;
      c.code = m->p[0]; memcpy(c.text, m->p + 1, n); c.text[n] = 0;
      break; }
  }
}

static int report(link *l, u32 went)
{
  static const char *const SOUNDS[] = { "idle", "asking", "on", "refused", "taken" };
  u32 skipped = c.open ? graph30_left_out() - second.skipped0 : 0, gaps = sound_gaps - second.gaps0, mean = second.count ? second.sum / second.count : 0;
  const char *snd = sound_state == SOUND_ON && sound_hushed ? "hushed" : SOUNDS[sound_state];
  const char *pic = c.open && c.shown ? (c.covered ? "covered" : "on") : c.w && moving() ? "driving" : (c.open && graph30_waits()) || stage_closing() ? "covered" : "off";
  char t[512];
  fmt(t, sizeof t, "shown=%u\ncame=%u\nskipped=%u\ndecoder=%u\ndecoder_most=%u\nrtt=%u\nsound=%s\nsound_wait=%u\nsound_gaps=%u\ncar=%s\npicture=%s\n",
      second.count * 1000 / went, second.came * 1000 / went, skipped, mean, second.most, c.rtt, snd, sound_state == SOUND_ON ? sound_waiting() : 0, gaps,
      !car_told ? "unknown" : car_moving ? "moving" : "parked", pic);
  if (g_set.detail)                                    /* decoded: taken by the renderer's side; left_out: decoded and not drawn */
    LOGD("[detail] came=%u decoded=%u drawn=%u left_out=%u decoder=%u decoder_most=%u rtt=%u hole=%u loop=%u film_wait=%u sound=%s sound_wait=%u sound_gaps=%u picture=%s",
         second.came, second.count + skipped, second.count, skipped, mean, second.most, c.rtt, second.hole, second.loop, c.open && g_set.film ? film_waiting() : 0, snd,
         sound_state == SOUND_ON ? sound_waiting() : 0, gaps, pic);
  if (c.open) {                                        /* one line each 10 s of a picture: a line each second would be some 500 kB an hour */
    ten.shown += second.count; ten.came += second.came; ten.skipped += skipped; ten.sum += second.sum; ten.rtt += c.rtt; ten.gaps += gaps;
    ten.wait += sound_state == SOUND_ON ? sound_waiting() : 0;
    if (second.most > ten.most) ten.most = second.most;
    if (++ten.n == 10) {
      LOG("[car] shown=%u came=%u skipped=%u decoder=%u decoder_most=%u rtt=%u sound=%s sound_wait=%u sound_gaps=%u hole=%u loop=%u disk=%u picture=%s size=%dx%d", ten.shown, ten.came, ten.skipped,
          ten.shown ? ten.sum / ten.shown : 0, ten.most, ten.rtt / 10, snd, ten.wait / 10, ten.gaps, ten.hole, ten.loop, hush_slowest(), pic, c.w, c.h);
      memset(&ten, 0, sizeof ten);
    }
  }
  second.shown0 += second.count; second.count = second.came = second.sum = second.most = second.hole = second.loop = 0;
  second.skipped0 = graph30_left_out(); second.gaps0 = sound_gaps;
  return send_text(l, REPORT, t);
}

static int stream(link *l)
{
  message m;
  int question = 0, r;
  u32 now = GetTickCount(), before, tick = now, heard = now, said = now, logged = now - 1000, silent = 0;      /* silent: when the last line about a silence was written */
  memset(&c, 0, sizeof c); memset(&second, 0, sizeof second); memset(&ten, 0, sizeof ten);
  second.gaps0 = sound_gaps;
  for (;;) {
    if (sound_lost) hidden_music = 0;
    if (app_ending || app_close || unheard() || (!app_shown && !(hidden_music && !c.settled) &&      /* connected again while hidden: the phone has its say first */
        !(c.first_ready && g_set.background && (sound_mine() || sound_lost)))) {      /* lost for a moment: the connection stays */ link_say(l, STOP, 0, 0); return ENDED; }
    stage_closing();                                   /* a picture that the camera held is let go here */
    before = GetTickCount() - now;                     /* how long this thread was away from the network */
    if (c.shown && before > ten.loop) ten.loop = before;
    if (c.shown && before > second.loop) second.loop = before;
    if ((r = link_next(l, &m, 4)) < 0) return BROKEN;
    now = GetTickCount();
    if (r) {
      if (c.shown && now - heard > ten.hole) ten.hole = now - heard;
      if (c.shown && now - heard > second.hole) second.hole = now - heard;
      if (!PLAYER && c.shown && now - heard > SILENT && (!silent || now - silent >= 1000)) {      /* games only: a paused film is silent */
        if (silent) LOG("[screen] the link was silent for %u ms, %u ms after the last such line", now - heard, now - silent);
        else LOG("[screen] the link was silent for %u ms, the first time on this connection", now - heard);
        silent = now | 1;
      }
      heard = now;
      if (m.type == WAIT) question = 1;
      else if (m.type == REFUSED) { char t[204]; u32 n = m.n < 200 ? m.n : 200; memcpy(t, m.p, n); t[n] = 0; ui_state(ST_REFUSED, t); return REFUSES; }
      else { if (m.type == READY) question = 0; take(l, &m); }
    }
    if (question) ui_state(ST_WAIT, ""); else if (c.first_ready) page();
    if (c.first_ready && !car.done && !c.tried_test && may() && !ui_small() && !c.no && (car_told || confirmed || g_set.parked || g_set.drive) && !car_moving) {      /* READY and STATE wait in the socket meanwhile */
      c.tried_test = 1;
      car_begins();
      if (c.open) { picture_off(); if (!link_say(l, STOP, 0, 0)) return BROKEN; }
      ui_state(ST_TEST, ""); ui_ask("");
      selftest_run(&car);
      heard = GetTickCount();
      continue;
    }
    film(now);
    if (c.first_ready && !picture(l)) return BROKEN;
    if (!hear()) { sound_off(); film_flush(); }
    if (c.first_ready && !player(l)) return BROKEN;
    hush_tick(g_set.hush && sound_state == SOUND_ON);
    if (ui_small() == 0) {
      ui_finger f[16];
      int n = ui_touches(f, 16);
      for (int i = 0; i < n; i++) {
        u8 b[6] = { f[i].finger, f[i].phase };
        to16(b + 2, f[i].x); to16(b + 4, f[i].y);
        if (!link_say(l, TOUCH, b, 6)) return BROKEN;
      }
    }
    if (now - heard > (question ? 60000u : 10000u)) { LOGE("[screen] nothing has come for %d s", question ? 60 : 10); return BROKEN; }      /* the phone is silent while it asks its owner */
    if (now - tick >= 1000) {
      u8 b[4];
      to32(b, now); if (!link_say(l, PING, b, 4)) return BROKEN;
      said = now;
      if (c.first_ready && !report(l, now - tick)) return BROKEN;
      tick = now;
    }
    if (c.first_ready && !send_caps(l)) return BROKEN;
    if (now - said > 4000) { said = now; if (!link_say(l, PING, 0, 0)) return BROKEN; }
    if (!r && g_set.log && now - logged >= 1000) {     /* the lowest priority: only when nothing waits to be read. No line about it */
      static char lines[8000];
      u32 n = log_take(lines, sizeof lines);
      logged = now;
      if (n && !link_say(l, LOG_LINES, lines, n)) return BROKEN;
    }
  }
}

/* who this car is to a phone: 16 random bytes, made once */
static int who(u8 *token)
{
  u32 n = 0;
  u8 *t = os_load("car.id", &n);
  int ok = t && n == 16;
  if (ok) memcpy(token, t, 16); else if ((ok = os_random(token, 16))) os_save("car.id", token, 16);
  if (t) os_free(t);
  return ok;
}
static u32 where(void)                                 /* the phone's address: over its hotspot, or the gateway over USB tethering */
{
  u32 gate[8], ip = wire_phone();
  if (!ip) for (int i = 0, k = wire_gateways(gate, 8); i < k; i++) if ((gate[i] & 0xFFFF) != 0x12C6) ip = gate[i];
  return ip;
}

/* the person closes the app on its page: the picture, the decoder and the sound are let go first, then the window's thread quits (shell.cpp) */
static void finish(void)
{
  LOG("[screen] the app ends: the person has closed it");
  picture_off(); film_flush(); film_over(); sound_off();
  for (u32 t = GetTickCount(); (stage_closing() || sound_state != SOUND_IDLE) && GetTickCount() - t < 65000; ) Sleep(20);
  sound_leave();
  app_quit = 1;
  for (;;) Sleep(1000);
}

static void run(void *unused)
{
  static link l;
  u8 token[16];
  char at[20];
  int e, refused = 0, again = 0, tries = 0;
  u32 since = 0;                                       /* when the hidden connect began */
  (void)unused;
  Sleep(1500);
  if (!who(token)) { ui_state(ST_RANDOM, ""); return; }
  for (;;) {
    stage_closing();
    while (app_ending) Sleep(1000);                    /* the program ends: no new connection */
    if (app_close) finish();
    if (sound_lost || app_shown) hidden_music = 0;
    if ((!app_shown || (ui_small() && !had_film)) && !hidden_music) { Sleep(100); continue; }
    u32 ip = wire_load() ? where() : 0;
    if (app_ending) continue;                          /* where() takes a while */
    if (ip) {
      int x, y, w, h;
      ui_area(&x, &y, &w, &h);
      if (ui_small() || !app_shown) { w = 748; h = 856; }
      wire_text(at, sizeof at, ip);
      if (link_open(&l, at, ip, PHONE_PORT, token, w, h, 60, WANT_PICTURE | WANT_SOUND | WANT_DISPLAY | PLAYER, &e)) {
        ui_touch_reset();
        int r = stream(&l);
        link_close(&l);
        while (app_ending) Sleep(1000);                /* the program ends: nothing else is touched from here */
        tries = 0; since = GetTickCount();
        hidden_music = r == BROKEN && !app_shown && sound_mine() && (g_set.background || (hidden_music && !c.settled));      /* before the SETTINGS go */
        picture_off(); sound_off(); ui_overlay(""); ui_ask(""); ui_touch_reset();
        film_flush(); sound_film(SOUND_GAME); film_over();
        set_defaults(); car_begins();                  /* the SETTINGS are the phone's: "driving" is 0 again */
        log_send(0);
        LOG("[screen] the connection is over: %d", r);
        refused = r == REFUSES;
        if (r == BROKEN) { ui_state(ST_AGAIN, ""); again = 1; }
      } else if (!again && !refused) ui_state(ST_NOAPP, "");
      else again = 0;                                  /* one more try before "the app does not answer" */
    } else { ui_state(ST_NOPHONE, ""); refused = 0; }
    u32 wait = refused ? 5000 : 2000;
    if (hidden_music) {                                /* at growing distances, and not for ever */
      wait = tries == 0 ? 2000 : tries == 1 ? 5000 : tries == 2 ? 10000 : 30000;
      tries++;
      if (GetTickCount() - since >= GIVE_UP) { hidden_music = 0; LOG("[screen] no connection for %d minutes under hidden music: it is given up", GIVE_UP / 60000); }
    }
    for (u32 t = GetTickCount(), was = (u32)app_shown; (app_shown || hidden_music) && (u32)app_shown == was && !(hidden_music && sound_lost) && GetTickCount() - t < wait; ) { stage_closing(); Sleep(20); }
  }
}

void screen_start(void)
{
  died = stage_crashed();
  selftest_load(&car);
  car_begins();
  os_thread("phone", run, 0);
}
