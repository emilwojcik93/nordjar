/* film.c - see film.h. The sound waits in the ring of sound.c, the pictures here, so graph30.c gets each one when it is to be seen and does not
 * know about times. The sound card is the clock; where there is no sound output, the clock of the car. SPDX-License-Identifier: GPL-3.0-or-later */
#include "unit.h"
#include "film.h"
#include "../core/settings.h"

enum { LEAD = 20 };                                    /* ms from the decoder to the screen; the phone sets the rest (its delay setting) */
enum { BEFORE = 30 };                                  /* ms that are in the output's buffers before the first sound is heard */
enum { HELD_MOST = 240, BYTES_MOST = 4 << 20 };        /* 2 s at 8 Mbit/s are 2 MB. More: the oldest goes on to the decoder early, nothing is lost */

static picture_held *head, *tail;
static u32 held, bytes;
static int playing;
static u32 clock_ms, clock_at;                         /* the time of the film at the tick clock_at */

void film_picture(u32 time, u32 no, int key, const u8 *p, u32 n)
{
  picture_held *x = ihu_alloc(sizeof *x + n);
  if (!x) return;
  x->time = time; x->no = no; x->key = key; x->n = n;
  memcpy(x->d, p, n);
  if (tail) tail->next = x; else head = x;
  tail = x; held++; bytes += n;
}
static picture_held *take_head(void)
{
  picture_held *x = head;
  head = x->next; if (!head) tail = 0;
  held--; bytes -= x->n;
  return x;
}
u32 film_waiting(void)
{
  u32 t, sound, pictures = head ? tail->time - head->time : 0;
  if (!g_set.film) return 0;
  sound = sound_head(&t);
  if (sound) sound += BEFORE;
  return (int)pictures > (int)sound ? pictures : sound;
}
int film_time(u32 *time) { *time = clock_ms; return playing; }
void film_drop_pictures(void) { while (head) ihu_free(take_head()); }
void film_flush(void)
{
  film_drop_pictures();
  playing = 0;
  if (g_set.film) { sound_flush(); sound_film(SOUND_HOLDS); }
}

static void clock_tick(u32 now)
{
  u32 first, level = sound_head(&first);
  if (!playing) {                                      /* fill: until there is this much of sound or of pictures */
    u32 pictures = head ? tail->time - head->time : 0;
    if (!level && !head) return;
    if (sound_state == SOUND_ASKING) return;           /* the output is not there yet, or will not be */
    if (level < (u32)g_set.film && ((int)pictures < 0 || pictures < (u32)g_set.film)) return;
    playing = 1;
    clock_ms = level ? first - BEFORE : head->time; clock_at = now;
    sound_film(SOUND_PLAYS);
    LOG("[film] plays: %u ms of sound and %u ms of pictures wait", level, pictures);
    return;
  }
  u32 heard;
  if (sound_clock(&heard, now)) clock_ms = heard;
  else if (!level || (sound_state != SOUND_ON && sound_state != SOUND_ASKING)) {
    clock_ms += now - clock_at;
    if (sound_state != SOUND_ON && sound_state != SOUND_ASKING) sound_skip(clock_ms);      /* what would have been heard by now */
  }                                                    /* else the output is about to start: the clock waits for it */
  clock_at = now;
  if (!head && !sound_head(&first)) {                  /* a hole longer than the buffer */
    playing = 0;
    sound_film(SOUND_HOLDS);
    LOG("[film] the buffer is empty: it fills again");
  }
}

picture_held *film_due(u32 now)
{
  if (g_set.film) clock_tick(now);
  else playing = 0;                                    /* game mode: film mode, when it comes back, fills and starts anew */
  if (!head) return 0;
  if (!g_set.film || held > HELD_MOST || bytes > BYTES_MOST || (playing && (int)(head->time - clock_ms) <= LEAD)) return take_head();
  return 0;
}
