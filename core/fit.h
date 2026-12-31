/* fit.h - how a stream of w x h lies in a place of pw x ph. SPDX-License-Identifier: GPL-3.0-or-later */
#pragma once
enum { FIT_WHOLE, FIT_SOME, FIT_FILL, FIT_STRETCH, FITS };
typedef struct { int from, wide, dw, dh; } fitted;     /* the columns shown; the picture on the screen, at the top left of the place */
fitted fit(int w, int h, int pw, int ph, int mode);
/* The film in a place that has another shape, without bars: `f` as fit() gave it, for a stream h high, made wider or higher by at most `most` percent.
 * What does not fit into that keeps some of its bars */
fitted fit_stretched(fitted f, int h, int pw, int ph, int most);
