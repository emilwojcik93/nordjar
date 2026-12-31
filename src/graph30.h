/* graph30.h - the phone's picture on an IHU 3.0, on the unit's own video plane: see graph30.c */
#pragma once
#ifdef __cplusplus
extern "C" {
#endif

enum { G30_NONE, G30_OPENING, G30_READY, G30_PICTURE, G30_FAILED, G30_HUNG };     /* READY: joined, nothing started, the display untouched */

/* The stream is w x h; of each row the columns from `from`, `wide` of them, are shown, dw x dh large on the screen (core/fit.h): a shape
 * other than the columns' own stretches it.
 * 1: the filters are joined, 0: they are not, see graph30_error, -1: the car itself has a picture up. Waits for it, ten seconds at most. */
int graph30_open(int w, int h, int from, int wide, int dw, int dh);
void graph30_give(const unsigned char *p, unsigned n);  /* the stream's settings, or a picture, with start codes. Copies; never waits for the filters */
int graph30_left_alone(void);                          /* 1: the last -1 was not for a picture of the car's: another program has the decoder, or one has ended with it open */
int graph30_close(void);                               /* the picture away, the display as it was, the filters let go. 0: one of them hangs */
int graph30_state(void);
const char *graph30_error(void);                       /* "": none */
unsigned graph30_shown(void);                          /* pictures the renderer has taken */
int graph30_wants_key(void);                           /* 1, now and then: it could show, and waits for a whole picture */
unsigned graph30_joins(void);                          /* how often the filters were made anew after the car had the screen; video_mark (video.c) is called before each */
int graph30_idle(void);                                /* 1: the filters have run, and nothing is asked of them now */

/* Where on the screen the picture may be; w 0: nowhere, and it is away when this comes back. Any thread.
 * It comes up by itself when a whole picture is there, and steps aside for anything else that takes the display. */
void graph30_place(int x, int y, int w, int h);
void graph30_lift(void);                               /* away for a moment: a new place follows, and what was shown is given again then. Any thread */
void graph30_car_says(int status);                     /* what the car tells its own Android Auto about the screen, see wheel.c. Any thread */
void graph30_resize(int dw, int dh);                  /* another size on the screen for the open picture. In the same shape the filters stay; for another shape they are made anew,
                                                        * and the pictures since the last whole one are given to them again */
int graph30_waits(void);                               /* 1: something else has the display, so no picture can come */
int graph30_rows(void);                                /* how many rows of the place the picture fills, from its top; 0: none is open */
void graph30_check(void);                              /* at the start: a run that died with its picture up left the display in its mode */
/* For the probe. The number in graph30_tag goes with the pictures given from then on; graph30_last: how many the renderer has taken, the number of
 * the last one and when. held: something else, the camera for one, has the display while our surface is still under it; the graph's thread takes
 * it away when the display is back, so it must not be ended before that. */
extern volatile unsigned graph30_tag;
unsigned graph30_last(unsigned *tag, unsigned *tick);
void graph30_skip(void);                               /* what waits is dropped: on with the next whole picture */
unsigned graph30_left_out(void);                       /* pictures decoded and not drawn, because newer ones waited: core/late.h */
unsigned graph30_waiting(void);                        /* pictures that came and are not in the decoder yet */
int graph30_held(void);
/* Narrow and tall pictures, 748x856 for one: the decoder is told another width, see told_for in graph30.c. tell: 0 by that rule, 1 the true width, else
 * this width; for the next graph30_open. told: the width it was told. all: 1: every picture is drawn, also a late one. draw_time: how long the
 * renderer's call took since the last look, mean and longest, in 1/1000 ms. */
extern volatile int graph30_tell, graph30_all;
unsigned graph30_told(void);
unsigned graph30_draw_time(unsigned *most);
void graph30_end(void);                                /* the program ends */

void video_mark(void);                                 /* run.c: written to the disk before the filters are made */

#ifdef __cplusplus
}
#endif
