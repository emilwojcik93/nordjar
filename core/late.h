/* late.h - which pictures are decoded but not drawn, so that a delay does not stay. Measured in a car: a picture of about 748x800 on the
 * screen is drawn at most 30 times a second, and the stream has 30: what a gap in the network leaves waiting in the unit's decoder was never made good,
 * and each gap added to it (60 ms, then 200 to 300). SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Seen later at 60 a second: 100 ms without network left the pictures 250 to 350 ms late for up to a minute. Why: with never two in a row left out,
 * one is drawn (33 ms) and one left out, which is just the 60 that come, so nothing is made good; and after 60 pictures the backlog counted as usual,
 * so nothing was left out any more. Hence: far behind, many are left out in a row, and a backlog does not become usual by waiting. */
#pragma once
typedef struct { int usual, least, seen, row, run, floor, low, stuck; } late;   /* all 0 at the start */
enum { LATE_MANY = 2, LATE_LONG = 20, LATE_LOOK = 60, LATE_ROW = 30, LATE_STUCK = 90, LATE_USUAL = 1 };

/* For each picture that comes out of the decoder; behind: how many newer ones are in it already. 1: this one is not worth drawing.
 * Two or more than usual: none is drawn until one or none more than usual is left, but never more than LATE_ROW in a row, so the picture goes on
 * moving. One more than usual for 20 pictures: one is left out.
 * usual: what a decoder holds all the time, or a count that is wrong. It is the least that was seen in the last 60 pictures, at most LATE_USUAL.
 * A larger one is believed only after LATE_STUCK pictures in a row with two or more too many that did not get any lower. */
static inline int late_skip(late *l, int behind)
{
  int more, skip;
  if (behind < 0) behind = 0;
  if (behind < l->usual) l->usual = behind;
  if (behind < l->floor) l->floor = behind;
  more = behind - l->usual;
  if (more < LATE_MANY) l->stuck = 0;
  else if (!l->stuck || behind < l->low) { l->low = behind; l->stuck = 1; }
  else if (++l->stuck > LATE_STUCK) { l->usual = l->floor = l->low; l->stuck = 0; more = behind - l->usual; }
  l->row = more >= 1 ? l->row + 1 : 0;
  if (more >= LATE_MANY) skip = l->run < LATE_ROW;
  else skip = !l->run && l->row >= LATE_LONG;
  l->run = skip ? l->run + 1 : 0;
  if (skip) l->row = 0;
  if (more < LATE_MANY) {                              /* what is seen while catching up says nothing about what is usual */
    if (!l->seen || behind < l->least) l->least = behind;
    if (++l->seen >= LATE_LOOK) {
      int cap = l->floor > LATE_USUAL ? l->floor : LATE_USUAL;
      l->usual = l->least < cap ? l->least : cap;
      l->seen = 0;
    }
  }
  return skip;
}
