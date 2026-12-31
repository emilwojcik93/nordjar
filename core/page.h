/* page.h - the one page: the state of the connection in words, a question, the strip under the picture, and the fingers on the picture.
 * SPDX-License-Identifier: GPL-3.0-or-later */
#pragma once
#include "draw.h"
#ifdef __cplusplus
extern "C" {
#endif
enum { DO_NOTHING, DO_FULL, DO_YES, DO_NO, DO_CLOSE };
/* MEDIA of the phone, and what goes back as COMMAND */
/* speed: 100 is normal. subtitles: 0 none, 1 off, 2 on. like: -1, nobody is signed in. subtitles -1: the phone has not said */
typedef struct { char title[256], author[256]; int playing, loading, live, next, previous, speed, subtitles, like; u32 position, duration; } media;
enum { CMD_TOGGLE = 1, CMD_NEXT, CMD_PREVIOUS, CMD_SEEK, CMD_SUBTITLES, CMD_SPEED, CMD_LIKE };
typedef struct { u8 what, button; u32 position; } command;
/* ST_REFUSED and ST_ERROR show the phone's own words with them */
enum { ST_NOPHONE, ST_NOAPP, ST_AGAIN, ST_WAIT, ST_REFUSED, ST_CONNECTED, ST_PC, ST_COMING, ST_DRIVING, ST_ERROR, ST_TEST, ST_CANNOT, ST_UNPARKED, ST_DECODER, ST_RANDOM, ST_ALONE, STATES };
enum { STRIP_EDGE = 12, STRIP_LINE = 28 /* the strip under the picture: 12 and 28 points for each line */ };

void ui_place(int x, int y, int w, int h, int small);  /* the app's part of the screen */
void ui_area(int *x, int *y, int *w, int *h);
int ui_small(void);                                    /* 1: the app is a tile */
void ui_state(int state, const char *text);            /* text: what the phone said, "" for none */
void ui_ask(const char *question);                     /* with yes and no; "" takes it away */
int ui_answer(void);                                   /* DO_YES or DO_NO, once; 0: none */
void ui_warn(const char *text);                        /* a lasting line on the page */
void ui_overlay(const char *lines);                    /* the phone's text for the strip under the picture, up to three lines */
void ui_lines(int n);                                  /* how many lines the strip has; 0: no strip */
void ui_stage(int x, int y, int w, int h);             /* the picture, from the area's top left corner; h 0: none */
int ui_controls(void);                                 /* 1: the controls of a film are there */
void ui_room(int *head, int *foot, int *centre);       /* the rows that stay free above and below the picture, and whether it lies in the middle */
/* the film that the car controls (player.h). All of them from any thread */
void ui_media(const media *m);                         /* 0: there is no film */
int ui_film(void);                                     /* 1: a film is loaded, and the car draws its controls */
void ui_waiting(u32 ms);                               /* of the film, what waits in the car */
void ui_glow(int cols, int rows, const u8 *rgb);       /* 0 columns: none */
void ui_refused(int why);                              /* there is no sound: 1, another app has it; 2, the output cannot be opened; 0: all is well */
int ui_button(int cmd, int down);                      /* a button of the car, pressed or let go. 1: there is a film */
int ui_command(command *c);                            /* takes the next one for the phone; 0: none */
void ui_tick(void);                                    /* often: what only becomes known by waiting */
void ui_subtitle(const char *text);                    /* what is said now, lines parted by '\n'; "": nothing */
void ui_marks(const u8 *text, u32 n);                  /* MARKS */
void ui_shape(int from, int wide, int of);             /* the columns of the stream that the picture shows, of how many (core/fit.h) */
void ui_broken(void);                                  /* the QML did not load: say so, no finger will arrive */

/* The unit's video plane lies above the window: nothing in the picture's rectangle is seen, and the rest of the screen is drawn around it. */
int ui_touch(int kind, int id, int x, int y);          /* 0 down, 1 up, 2 moved; up at -1000,-1000: the unit took it back. The window's thread */
typedef struct { u8 finger, phase; u16 x, y; } ui_finger;      /* TOUCH: phase 0 down, 1 moved, 2 up, 3 cancelled; 0 to 65535 of the stream */
void ui_touching(int on);                              /* the phone wants TOUCH; off cancels what is down */
int ui_touches(ui_finger *out, int most);              /* takes them; how many */
void ui_touch_reset(void);                             /* a new connection: nothing is down, nothing waits */

int ui_frame(u32 ticks, rect *film);                   /* drawing thread */
extern volatile int ui_dirty;
#ifdef __cplusplus
}
#endif
