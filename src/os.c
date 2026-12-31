/* os.c - core/os.h on the unit: memory, threads, files. From Senstream (mackattack3k), without its network part, see wire.c.
 * SPDX-License-Identifier: GPL-3.0-only */
#include "unit.h"
#include "stage.h"
#include "../core/os.h"

extern wchar_t g_base[260];

u32 os_ticks(void) { return GetTickCount(); }
void os_sleep(u32 ms) { Sleep(ms); }
void *os_alloc(size_t n) { return ihu_alloc(n); }
void os_free(void *p) { ihu_free(p); }
void os_log(const char *f, ...)
{
  char t[600];
  va_list ap;
  va_start(ap, f);
  fmt_v(t, sizeof t, f, ap);
  va_end(ap);
  LOG("%s", t);
}
static lock locks[LOCKS];
void os_start(void) { for (int i = 0; i < LOCKS; i++) lock_init(&locks[i]); firewall_start(); }
void os_lock(int l) { lock_in(&locks[l]); }
void os_unlock(int l) { lock_out(&locks[l]); }

typedef struct { void (*fn)(void *); void *arg; } job;
static DWORD run(void *p)
{
  job j = *(job *)p;
  ihu_free(p);
  touch_stack(16);
  j.fn(j.arg);
  return 0;
}
void os_thread(const char *name, void (*fn)(void *), void *arg)
{
  job *j = ihu_alloc(sizeof *j);
  if (!j) return;
  j->fn = fn; j->arg = arg;
  thread_start(name, run, j, 256 * 1024, 249);         /* takes the stream from the network: before the threads of other programs, which have 251 */
}
/* What reads or writes the disk while a picture is up. The disk can keep a thread waiting for half a second */
static DWORD files(void *unused)
{
  (void)unused;
  touch_stack(6);
  for (;; Sleep(50)) { hush_look(); stage_files(); }
}
void files_start(void) { thread_start("files", files, 0, 0, 252); }

int os_random(u8 *p, u32 n)
{
  if (CeGenRandom(n, p)) return 1;
  LOGE("[os] the unit has no random numbers to give");
  memset(p, 0, n);
  return 0;
}
static void place_of(wchar_t *w, const char *name)
{
  wchar_t n[80];
  int i = 0;
  for (; name[i] && i < 79; i++) n[i] = name[i] == '/' ? L'\\' : (wchar_t)name[i];
  n[i] = 0;
  if (!str_find(name, "content/")) wsprintfW(w, L"%sapp\\%s", g_base, n); else wsprintfW(w, L"%s%s", g_data, n);
}
u8 *os_load(const char *name, u32 *n)
{
  wchar_t w[360];
  DWORD size = 0;
  place_of(w, name);
  u8 *p = ihu_read_file(w, &size);
  if (!p) {                                            /* power went between the two steps of os_save */
    wchar_t fresh[370];
    wsprintfW(fresh, L"%s.new", w);
    p = ihu_read_file(fresh, &size);
  }
  *n = p ? size : 0;
  return p;
}
int os_save(const char *name, const void *p, u32 n)    /* first beside it, so that a car that is switched off does not leave half a file */
{
  wchar_t w[360], fresh[370];
  DWORD put = 0;
  place_of(w, name);
  wsprintfW(fresh, L"%s.new", w);
  HANDLE f = CreateFileW(fresh, GENERIC_WRITE, 0, 0, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, 0);
  if (f == INVALID_HANDLE_VALUE) return 0;
  int ok = WriteFile(f, p, n, &put, 0) && put == n;
  FlushFileBuffers(f);
  CloseHandle(f);
  if (!ok) return 0;
  DeleteFileW(w);
  return MoveFileW(fresh, w) != 0;
}
