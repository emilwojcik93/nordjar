/* hush.c - our sound is silent while Android Auto+ speaks a direction.
 * Its log is read four times a second, and only while we play: opened, the new bytes, closed again, since Android Auto+ moves its files on at its start. Never on the thread that takes the pictures
 * from the network: in a car the disk kept it waiting for up to 0.6 s about each 4.4 s, and picture and sound stood still. SPDX-License-Identifier: GPL-3.0-or-later */
#include "unit.h"
#include "../core/directions.h"

static directions d;
static DWORD at;
static int known;                                      /* 0: what is in the file already is old */

static int look(u32 now)                               /* 1: a direction is spoken */
{
  static char b[16384];
  HANDLE h = CreateFileW(L"\\HDD3\\homebrew\\logs\\AAProdigy\\view.log", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, 0, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
  if (h != INVALID_HANDLE_VALUE) {
    DWORD size = GetFileSize(h, 0), got = 0;
    if (!known) { at = size; known = 1; }
    if (size < at) at = 0;                             /* a new file */
    if (size - at > sizeof b) at = size - sizeof b;
    if (size > at && SetFilePointer(h, (LONG)at, 0, FILE_BEGIN) == at && ReadFile(h, b, size - at, &got, 0)) { directions_feed(&d, b, (int)got, now); at += got; }
    CloseHandle(h);
  } else if (GetLastError() == 2) { at = 0; known = 1; }      /* not there: all that a new one says is new */
  return directions_now(&d, now);
}

static volatile int listening, speaks;
static volatile u32 slowest;
void hush_look(void)                                   /* on the thread of the files */
{
  static u32 looked;
  u32 t = GetTickCount();
  if (!listening) { known = speaks = 0; memset(&d, 0, sizeof d); return; }
  if (t - looked < 250) return;
  looked = t;
  speaks = look(t);
  t = GetTickCount() - t;
  if (t > slowest) slowest = t;
}
u32 hush_slowest(void) { u32 r = slowest; slowest = 0; return r; }

void hush_tick(int listen)
{
  static int silent;
  int is = listen && speaks;
  listening = listen;
  if (is == silent) return;
  silent = is;
  sound_hush(is);
  LOG("[sound] %s", is ? "silent: the navigation speaks" : "back after the navigation");
}
