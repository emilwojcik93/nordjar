/* late_test.c - core/late.h against a model of the unit: a stream over a network with gaps, a decoder that takes 12 ms, a screen of 60 Hz that needs one
 * or two of its pictures to draw one of ours. And one stall of 300 ms in a stream of 60 a second with a renderer of 33 ms, which left a real car late.
 * cc -O1 -Wall -o late_test tests/late_test.c && ./late_test. SPDX-License-Identifier: GPL-3.0-or-later */
#include <stdio.h>
#include <stdlib.h>
#include "../core/late.h"
enum { MOST = 20000 };
static double came[MOST];
static int fails;
typedef struct { double mean, worst, end, fps; int longest; } result;
static double decode = 12;
/* one stall of 300 ms in a stream of 60 a second, a renderer of 33 ms. gives the ms after the stall's end until the delay stays at most `normal`; drawn: a second, before the stall */
typedef struct { double recovery, before, after, freeze, drawn; } stalled;
static stalled stall(double d, double fps, int lost_count)
{
  int n = (int)(fps * 40), drawn = 0;
  double free_at = 0, stall_at = 20000, stall_end = 20300, last_late = 0, before = 0, after = 0, last_drawn = 0, freeze = 0;
  late l = { 0 };
  stalled r = { 0 };
  for (int i = 0; i < n; i++) { double t = i * 1000.0 / fps; came[i] = t >= stall_at && t < stall_end ? stall_end : t; }
  for (int i = 0; i < n; i++) {
    double out = (came[i] > free_at ? came[i] : free_at) + d;
    int behind = lost_count;
    for (int k = i + 1; k < n && came[k] <= out; k++) behind++;
    if (late_skip(&l, behind)) { free_at = out; continue; }
    free_at = out - d + (d > 33.3 ? d : 33.3);         /* the renderer's call takes 33 ms, the decoder's work included */
    double age = free_at - came[i];
    if (came[i] > 10000 && free_at < stall_at) { if (age > before) before = age; drawn++; }
    if (free_at > stall_end && came[i] < 39000 && age > 100) last_late = free_at;
    if (free_at > 35000 && free_at < 40000 && age > after) after = age;
    if (free_at > stall_end && free_at - (last_drawn > stall_end ? last_drawn : stall_end) > freeze) freeze = free_at - (last_drawn > stall_end ? last_drawn : stall_end);
    last_drawn = free_at;
  }
  r.recovery = last_late ? last_late - stall_end : 0; r.before = before; r.after = after; r.freeze = freeze; r.drawn = drawn / 10.0;
  return r;
}
static result run(double fps, int seconds, int per_draw, double lost_count, int gaps, int with)
{
  int n = (int)(fps * seconds), drawn = 0, tail = 0, row = 0;
  double free_at = 0, sum = 0, end = 0, screen = 1000.0 / 60, hold = 0;
  late l = { 0 };
  result r = { 0 };
  srand(7);
  for (int i = 0; i < n; i++) {                        /* as they come: a little uneven, and now and then nothing for 60 to 250 ms, then all at once */
    double t = i * 1000.0 / fps + rand() % 9;
    if (gaps && rand() % (int)(fps * gaps) == 0) hold = t + 60 + rand() % 190;
    came[i] = t < hold ? hold : t;
    if (i && came[i] < came[i - 1]) came[i] = came[i - 1];
  }
  for (int i = 0; i < n; i++) {
    double out = (came[i] > free_at ? came[i] : free_at) + decode;
    int behind = (int)lost_count;
    for (int k = i + 1; k < n && came[k] <= out; k++) behind++;
    if (with && late_skip(&l, behind)) { free_at = out; if (++row > r.longest) r.longest = row; continue; }
    row = 0;
    long tick = (long)(out / screen) + per_draw;       /* the drawing waits for the screen */
    free_at = tick * screen;
    double age = free_at - came[i];
    drawn++; sum += age;
    if (age > r.worst) r.worst = age;
    if (i > n * 9 / 10) { end += age; tail++; }
  }
  r.mean = sum / drawn; r.end = end / tail; r.fps = drawn / (double)seconds;
  return r;
}
static void check(const char *what, int ok) { printf("%s %s\n", ok ? "ok   " : "FAIL ", what); fails += !ok; }
static void say(const char *what, result r) { printf("      %-34s delay: mean %4.0f, at the end %4.0f, most %4.0f ms; %.1f drawn a second\n", what, r.mean, r.end, r.worst, r.fps); }
int main(void)
{
  result a = run(30, 300, 2, 0, 20, 0), b = run(30, 300, 2, 0, 20, 1);
  say("large picture, all are drawn", a); say("large picture, late ones skipped", b);
  check("the model shows what the car did: the delay grows and stays", a.end > 150);
  check("now it does not stay", b.end < 60 && b.mean < 65); check("and nearly all are still drawn", b.fps > 28.5); check("never more than LATE_ROW in a row are left out", b.longest <= LATE_ROW); printf("      longest run left out at 30: %d\n", b.longest);
  a = run(30, 300, 2, 0, 0, 0); b = run(30, 300, 2, 0, 0, 1); say("no gaps, all are drawn", a); say("no gaps, late ones skipped", b);
  check("a smooth stream is left alone", b.fps > 29.5);
  a = run(30, 300, 1, 0, 20, 0); b = run(30, 300, 1, 0, 20, 1); say("small picture, all are drawn", a); say("small picture, late ones skipped", b);
  check("a small picture is no worse", b.mean <= a.mean + 1 && b.fps > 29);
  a = run(60, 300, 1, 0, 20, 0); b = run(60, 300, 1, 0, 20, 1); say("60 a second, all are drawn", a); say("60 a second, late ones skipped", b);
  check("where the decoder itself is the limit, no more than a few are left out for nothing", b.mean <= a.mean + 5 && b.fps > 50);
  b = run(30, 300, 2, 4, 20, 1); say("the count is wrong by four", b); check("a wrong count does not halve the stream, and the delay is still cured", b.fps > 28 && b.end < 80);
  static const double ds[] = { 1, 5, 12 };
  for (int i = 0; i < 3; i++) {
    stalled x = stall(ds[i], 60, 0);
    printf("      stall of 300 ms, 60 in, decoder %2.0f ms: normal again after %4.0f ms; delay before %3.0f, long after %3.0f ms; longest without a new picture %3.0f ms; %.0f drawn a second before\n",
      ds[i], x.recovery, x.before, x.after, x.freeze, x.drawn);
    check("a stall is made good in about a second", x.recovery <= 1100);
    check("a steady stream of 60 keeps its delay short", x.before < 100 && x.after < 100);
    check("and the picture goes on moving", x.freeze < 450 && x.drawn >= 10);
  }
  { stalled x = stall(5, 60, 10); printf("      the count is wrong by ten: long after %3.0f ms, %.0f drawn a second before\n", x.after, x.drawn); check("a count that is very wrong is learned", x.drawn > 20 && x.after < 100); }
  return fails != 0;
}
