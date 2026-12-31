/* fit.c - see fit.h. Sides are cut in steps of 64 columns: the renderer is given an address, and the car refused one that was not a multiple of 4
 * (graph30.c). Sizes on the screen are multiples of 4. SPDX-License-Identifier: GPL-3.0-or-later */
#include "fit.h"
fitted fit(int w, int h, int pw, int ph, int mode)
{
  fitted f = { 0, w, pw & ~3, ph & ~3 };
  if (mode == FIT_STRETCH) return f;
  int fill = h * f.dw / f.dh;                          /* the columns that would fill the place */
  if (mode != FIT_WHOLE && fill < w) {
    int wide = mode == FIT_FILL ? fill : (w + fill) / 2;
    wide = (wide + 32) & ~63;
    if (wide >= 64 && wide < w) { f.wide = wide; f.from = ((w - wide) / 2) & ~63; }
  }
  f.dh = (f.dw * h / f.wide) & ~3;
  if (f.dh > (ph & ~3)) { f.dh = ph & ~3; f.dw = (f.dh * f.wide / h) & ~3; }
  return f;
}
fitted fit_stretched(fitted f, int h, int pw, int ph, int most)
{
  pw &= ~3; ph &= ~3;
  if (pw < 16 || ph < 16 || f.wide < 1 || h < 1) return f;
  int w = ph * f.wide / h;                             /* as wide as the film is when it has all the rows */
  if (w <= pw) { f.dh = ph; f.dw = w * (100 + most) / 100; if (f.dw > pw) f.dw = pw; }
  else { f.dw = pw; f.dh = pw * h / f.wide * (100 + most) / 100; if (f.dh > ph) f.dh = ph; }
  f.dw &= ~3; f.dh &= ~3;
  return f;
}
