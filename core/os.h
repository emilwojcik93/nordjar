/* os.h - what core/ needs of the system it runs on: src/os.c on the unit. */
#pragma once
#include "util.h"
#ifdef __cplusplus
extern "C" {
#endif
u32 os_ticks(void);                                    /* ms */
void os_sleep(u32 ms);
void *os_alloc(size_t n);                              /* zeroed */
void os_free(void *p);
void os_log(const char *f, ...);                       /* any app can read the log: no title, server, user or token */
void os_thread(const char *name, void (*fn)(void *), void *arg);
enum { LOCK_UI, LOCKS };
void os_lock(int which);
void os_unlock(int which);
int os_random(u8 *p, u32 n);                           /* 0: the unit gave none, and p must not be used */
u8 *os_load(const char *name, u32 *n);                 /* "content/x": from the package; else from the app's data. os_free it */
int os_save(const char *name, const void *p, u32 n);

#ifdef __cplusplus
}
#endif
