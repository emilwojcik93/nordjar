/* settings_test.c - core/settings.c: the SETTINGS of the phone. cc -Wall -o settings_test tests/settings_test.c core/settings.c core/util.c && ./settings_test
 * SPDX-License-Identifier: GPL-3.0-or-later */
#include <stdio.h>
#include <string.h>
#include "../core/settings.h"
static int fails;
static void ok(const char *w, int c) { printf("%s %s\n", c ? "ok   " : "FAIL ", w); fails += !c; }
static void take(const char *t) { set_take((const u8 *)t, (u32)strlen(t)); }
int main(void)
{
  set_defaults();
  ok("before the first SETTINGS", !g_set.drive && g_set.hush == 1 && g_set.fit == FIT_WHOLE && g_set.sound_delay == 60 && !g_set.overlay && !g_set.touch);
  take("driving=1\nhush=0\nfit=fill\nsound_delay=120\noverlay=1\ntouch=1\n");
  ok("all six are taken", g_set.drive == 1 && g_set.hush == 0 && g_set.fit == FIT_FILL && g_set.sound_delay == 120 && g_set.overlay == 1 && g_set.touch == 1);
  take("touch=0\r\nnew_key=7\r\n");
  ok("a missing key keeps the value, an unknown one is left, the last line needs no end", g_set.drive == 1 && g_set.sound_delay == 120 && !g_set.touch);
  take("overlay=3");
  ok("overlay: up to three lines", g_set.overlay == 3);
  take("overlay=4\noverlay=-1");
  ok("and no more", g_set.overlay == 3);
  take("log=1\nlog=2");
  ok("log", g_set.log == 1);
  take("if_unknown=parked\nafter_crash=go");
  ok("the two answers", g_set.parked == 1 && g_set.go == 1);
  take("if_unknown=1\nafter_crash=yes\nif_unknown=");
  ok("another word changes nothing", g_set.parked == 1 && g_set.go == 1);
  take("if_unknown=ask\nafter_crash=ask");
  ok("ask", !g_set.parked && !g_set.go);
  take("sound_moving=1\nsound_moving=2");
  ok("sound_moving", g_set.sound_moving == 1);
  take("film_buffer=2000\nfilm_buffer=2001\nfilm_buffer=-1");
  ok("film_buffer: up to 2 s", g_set.film == 2000);
  take("around=colour\naround_colour=804020\naround_light=40\nsub_size=3\nsub_colour=FFff00\nsub_edge=2\nsub_back=1\nsub_place=above\ncontrols_ms=10000\nbackground=1\ncall=1");
  ok("the look around a film and of its subtitles", g_set.around == AROUND_COLOUR && g_set.around_colour == 0x804020 && g_set.light == 40 && g_set.sub_size == 3 && g_set.sub_colour == 0xFFFF00 && g_set.sub_edge == 2 && g_set.sub_back == 1 && g_set.sub_above && g_set.controls_ms == 10000 && g_set.background && g_set.call);
  take("around=glow\naround_colour=12345\naround_colour=GG0000\naround_light=101\nsub_size=4\nsub_edge=3\nsub_place=left\ncontrols_ms=4000");
  ok("what is no value changes nothing", g_set.around == AROUND_COLOUR && g_set.around_colour == 0x804020 && g_set.light == 40 && g_set.sub_size == 3 && g_set.sub_edge == 2 && g_set.sub_above && g_set.controls_ms == 10000);
  take("fit_small=fill\nfit_small=some\nfit_small=x");
  ok("fit_small", g_set.fit_small == FIT_FILL && g_set.fit == FIT_FILL);
  set_defaults();
  ok("and the first ones", !g_set.fit_small && g_set.around == AROUND_EDGES && g_set.light == 60 && g_set.sub_size == 1 && g_set.sub_colour == 0xFFFFFF && g_set.sub_edge == 1 && !g_set.sub_back && !g_set.sub_above && g_set.controls_ms == 5000 && !g_set.background && !g_set.call);
  take("film_buffer=2000\nsound_moving=1\nfit=some\ndriving=1\nsound_delay=120");
  take("film_buffer=0");
  ok("and back to game mode", g_set.film == 0);
  take("fit=some");
  take("driving=\ndriving=2\ndriving=yes\ndriving=-1\nsound_delay=39\nsound_delay=201\nsound_delay=99999999999\nfit=wide\ndriving\n=1\n");
  ok("a damaged value changes nothing", g_set.drive == 1 && g_set.sound_delay == 120 && g_set.fit == FIT_SOME);
  take("fit=stretch\nsound_delay=40");
  ok("the limits are taken", g_set.fit == FIT_STRETCH && g_set.sound_delay == 40);
  take("sound_delay=200");
  ok("and the upper one", g_set.sound_delay == 200);
  take("phone_id=3F9A\nlog_detail=1");
  ok("phone_id and log_detail", !strcmp(g_set.phone, "3F9A") && g_set.detail);
  take("phone_id=3f9a\nphone_id=12345\nphone_id=a@b.\nphone_id=\nlog_detail=2");
  ok("what is no id changes nothing", !strcmp(g_set.phone, "3F9A") && g_set.detail);
  set_defaults();
  ok("and they are gone with the connection", !g_set.phone[0] && !g_set.detail);
  set_defaults();
  ok("a new connection: driving and log are 0 again", !g_set.drive && !g_set.log && g_set.sound_delay == 60);
  return fails != 0;
}
