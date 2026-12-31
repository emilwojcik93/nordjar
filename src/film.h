/* film.h - film mode (docs/PROTOCOL.md, "Films"): picture and sound wait in the car and are played by their time stamps. All from one thread.
 * SPDX-License-Identifier: GPL-3.0-or-later */
#pragma once
#include "../core/util.h"
typedef struct picture_held { struct picture_held *next; u32 time, no, n; int key; u8 d[]; } picture_held;

void film_picture(u32 time, u32 no, int key, const u8 *p, u32 n);      /* a FRAME waits */
picture_held *film_due(u32 now);                       /* often. A picture whose time has come, else 0; the caller frees it. Also moves the clock */
u32 film_waiting(void);                                /* ms of the film that the car has and has not shown or played yet */
int film_time(u32 *time);                              /* 1: the film plays, and this is its clock */
void film_drop_pictures(void);                         /* the picture is closed */
void film_flush(void);                                 /* pictures and sound are dropped, and the buffer fills again */
