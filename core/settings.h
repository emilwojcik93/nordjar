/* settings.h - the SETTINGS of the phone (docs/PROTOCOL.md). The car keeps none of them: after each connection they are the first ones again.
 * SPDX-License-Identifier: GPL-3.0-or-later */
#pragma once
#include "util.h"
#include "fit.h"
#ifdef __cplusplus
extern "C" {
#endif
typedef struct {
  int drive;                                           /* "driving": 1, the picture stays while the car moves */
  int hush;                                            /* 1: our sound is silent while Android Auto+ speaks a direction */
  int fit;                                             /* FIT_*, fit.h */
  int fit_small;                                       /* a film in the small window: FIT_WHOLE, FIT_FILL (stretched a little) or FIT_STRETCH */
  int sound_delay;                                     /* ms of sound that may wait in the car */
  int overlay;                                         /* 0 to 3: the lines of the strip under the picture */
  int touch;                                           /* 1: fingers on the picture go to the phone */
  int log;                                             /* 1: the lines of the car's log go to the phone */
  int parked;                                          /* "if_unknown": 1 "parked", no word of the car counts as parked; 0 "ask" */
  int go;                                              /* "after_crash": 1 "go", no question after runs that ended badly; 0 "ask" */
  int film;                                            /* "film_buffer": 0 game mode; else the ms that wait before picture and sound are played */
  int sound_moving;                                    /* 1: the sound goes on when the car moves and the picture goes */
  int around, light, around_colour;                    /* around a film: AROUND_*, how bright 0 to 100, and the colour of "colour" */
  int sub_size, sub_colour, sub_edge, sub_back, sub_above;      /* subtitles: 0 to 3; RRGGBB; 0 none, 1 outline, 2 shadow; 0 to 2; 1: above the film */
  int controls_ms;                                     /* how long the controls of a film stay */
  int call;                                            /* 1: the phone is in a call or rings */
  int background;                                      /* 1: with the tile hidden the sound goes on while it is ours */
  int detail;                                          /* "log_detail": 1, a line of numbers each second */
  char phone[5];                                       /* "phone_id": the id of the phone app's install, or nothing */
} settings;
enum { AROUND_BLACK, AROUND_EDGES, AROUND_FILM, AROUND_COLOUR };
extern settings g_set;                                 /* the connection's thread writes; others only read */
void set_defaults(void);
void set_take(const u8 *text, u32 n);                  /* "key=value" lines; what is not known or not a value changes nothing */
#ifdef __cplusplus
}
#endif
