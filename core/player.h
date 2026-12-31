/* player.h - the page of a film that the car controls (docs/PROTOCOL.md, "The player of the car"): what MEDIA says, the controls, the car's buttons,
 * the glow. Plain C with nothing of the unit in it. All calls are made by page.c with LOCK_UI held. SPDX-License-Identifier: GPL-3.0-or-later */
#pragma once
#include "draw.h"
#include "page.h"

enum { GLOW_COLS = 16, GLOW_ROWS = 9 };
/* the rows that the controls need above and below the picture, and those of the note about a refused sound; more above with the small buttons */
enum { HEAD = 96, FOOT = 200, NOTE = 140, TINY_HEAD = 64, TINY_FOOT = 136 };      /* a 4:3 film keeps its width between HEAD and FOOT, a 16:9 one also with NOTE */

void pl_media(const media *m, u32 now);                /* 0: there is no film */
int pl_on(void);                                       /* 1: a film is loaded */
int pl_shown(void);                                    /* 1: the controls are there */
void pl_waiting(u32 ms);                               /* of the film, what waits in the car */
int pl_touch(int kind, int x, int y, int tiny, u32 now);      /* one finger: 0 down, 1 up, 2 moved; DO_* */
void pl_let_go(void);                                  /* the finger is gone without a word */
int pl_button(int what, int down, u32 now);            /* a button of the car: CMD_*, pressed or let go. 1: there is a film */
int pl_command(command *c);                            /* the next one for the phone; 0: none */
int pl_tick(u32 now);                                  /* often. 1: the page is to be drawn again */
void pl_glow(int cols, int rows, const u8 *rgb);       /* 0 columns: none */
void pl_subtitle(const char *text);                    /* "": nothing */
void pl_marks(const u8 *text, u32 n);
int pl_head(int tiny);                                 /* the rows of the title and what is with it */
int pl_text_rows(int tiny);                            /* the rows that are kept for subtitles; 0: they are off */
void pl_draw(rect area, rect film, int tiny, int refused, u32 now);   /* around the film: black, the glow, the controls */
void pl_note(rect r, int tiny, int why);               /* there is no sound, see ui_refused: words and the button that closes the app */
int pl_note_hit(int x, int y);                         /* 1: that button */
void pl_no_note(void);
