/* dim.c - what plays, on the driver display: QVICIFBuiltInDIM of QtVictoriaIF.dll, four lines and the path of a picture, as in aaayd's
 * Android Auto+. An IHU 3.0 takes no picture. It needs unit.h and car.c's qvi().
 * From Senstream (mackattack3k and gltshhh), src/dim.c. Not proven for this app in a car yet. SPDX-License-Identifier: GPL-3.0-only */
#include "unit.h"

typedef struct { const char *p; u32 n; } text;
static lock lk;
static struct { char line[4][128]; } wanted;
static volatile u32 generation;
static const char *app_name = "";

void dim_show(const char *artist, const char *title, int playing)      /* title "": nothing plays */
{
  static int was;
  char line[4][128];
  memset(line, 0, sizeof line);
  if (title[0]) {                                      /* in the order of the car's own programs: source, artist, album, title */
    str_copy(line[0], sizeof line[0], app_name);
    str_copy(line[1], sizeof line[1], artist);
    str_copy(line[3], sizeof line[3], title);
  }
  int began = playing && !was;                         /* the car may have shown another's meanwhile */
  was = playing;
  if (!began && !memcmp(line, wanted.line, sizeof line)) return;
  lock_in(&lk);
  memcpy(wanted.line, line, sizeof line);
  generation++;
  lock_out(&lk);
}

/* the 0 at the end counts: the car copies just so many bytes and then reads on to a 0 */
static text text_of(const char *s) { text t = { s, 0 }; while (s[t.n]) t.n++; if (t.n) t.n++; return t; }

static DWORD display_thread(void *unused)
{
  static char line[4][128];
  static int (*tell)(const void *, const text *, const text *, const text *, const text *, const text *);
  void *dim = 0;
  u32 seen = 0, at = 0, wait = 0, refused = 0;
  int left = 0;
  (void)unused;
  for (;; Sleep(300)) {
    if (generation != seen) {
      lock_in(&lk); seen = generation; memcpy(line, wanted.line, sizeof line); lock_out(&lk);
      left = 2;                                        /* the car drops an update while it is busy with the last one, and says nothing: so each goes twice */
      if (wait > 700) wait = 700;
    }
    if (!left || GetTickCount() - at < wait) continue;
    if (!dim) {
      void *(*instance)(void) = qvi("?GetInstance@QVICIFBuiltInDIM@@SAPAV1@XZ");
      void (*begin)(void *) = qvi("?Initialize@QVICIFBuiltInDIM@@QAAXXZ");
      tell = qvi("?RequestSetNowPlayingInfo@QVICIFBuiltInDIM@@QBA_NUQVICIF_Common_String@@0000@Z");
      dim = instance && begin && tell ? instance() : 0;
      LOG("[dim] %s", dim ? "the driver display is opened" : "the driver display cannot be reached on this unit");
      if (!dim) return 0;
      log_flush();                                     /* if it ends the app, the log says where */
      begin(dim);
    }
    text t[5];
    for (int i = 0; i < 4; i++) t[i] = text_of(line[i]);
    t[4] = text_of("");                                /* no picture: a 3.0 would not show one */
    int ok = tell(dim, &t[0], &t[1], &t[2], &t[3], &t[4]) & 0xFF;
    at = GetTickCount(); wait = !ok ? 5000 : 3000;
    if (ok) left--; else if (refused++ % 16 == 0) LOG("[dim] the driver display did not take it");
    if (ok && !left) { static int told; if (told < 20) { told++; LOG("[dim] the driver display took what plays"); } wait = 700; }
  }
  return 0;
}

void dim_start(const char *app)
{
  app_name = app;
  lock_init(&lk);
  thread_start("display", display_thread, 0, 0, 252);
}
