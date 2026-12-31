/* unit.h - what the files that talk to the unit share. Everything here is C; only the window is C++ (shell.cpp). */
#pragma once
#include <ihu/ihu.h>
#include "../core/util.h"
#ifdef __cplusplus
extern "C" {
#endif

#define APP_FOLDER L"" APP_NAME                        /* on a USB stick */

/* ---- log.c ---- */
enum { LOG_ERROR, LOG_INFO, LOG_DETAIL };
void log_start(const wchar_t *program);
void log_run(void);                                    /* the thread that writes it, and copies all logs to a USB stick */
const char *install_id(void);                          /* log.c */
void log_flush(void);                                  /* what has been logged so far is on the disk when this comes back; waits half a second at most */
void log_line(int level, const char *f, ...);          /* from any thread, never waits for the disk */
void log_send(int on);                                 /* SETTINGS log: 1: log_take gives lines, the last 100 from before first */
u32 log_take(char *to, u32 most);                      /* whole lines that have not been taken, parted by '\n'; their bytes, 0: none */
#define LOGE(...) log_line(LOG_ERROR, __VA_ARGS__)
#define LOG(...) log_line(LOG_INFO, __VA_ARGS__)
#define LOGD(...) log_line(LOG_DETAIL, __VA_ARGS__)
extern const wchar_t *g_data;                          /* "...\0x000000F3\data\" */

typedef struct { int cs[8]; } lock;                    /* CRITICAL_SECTION */
#define lock_init(l) InitializeCriticalSection(l)
#define lock_in(l) EnterCriticalSection(l)
#define lock_out(l) LeaveCriticalSection(l)
HANDLE thread_start(const char *name, DWORD (*fn)(void *), void *arg, DWORD stack, int priority);     /* 251: normal; smaller is more urgent */
void *dll_function(HANDLE dll, const char *name);      /* with a line in the log if it is not there */
HANDLE dll_load(const char *name);
extern void *(*copy_fast)(void *, const void *, size_t);    /* the unit's own memcpy */
void touch_stack(int pages);                           /* before a function with large frames runs on a thread: the unit hands out a stack page by page */

/* ---- car.c ---- */
void car_start(void);
extern volatile int car_moving, car_told;              /* moving: the car restricts the driver. told: it has said anything at all, which it does only when something changes */
void car_begins(void);                                 /* a picture begins: before car_stops */
int car_stops(void);                                   /* 1: it moves, or nobody knows and nobody was asked, and "driving" does not allow that: no picture */
void *qvi(const char *name);                           /* a function of QtVictoriaIF.dll */

/* ---- sound.c: the phone's samples to the car's speakers ---- */
void sound_start(void);
void sound_play(int on);                               /* 1: ask the car for its sound and play what is put; 0: stop, and what waits is dropped */
void sound_put(const short *s, int frames, int channels, u32 time);      /* 48000 Hz, 1 to 8 channels as docs/PROTOCOL.md has them; time: of the first sample, ms */
void sound_leave(void);                                /* the person closes the app: the car is told that it can have its sound back. After sound_play(0) */
u32 sound_waiting(void);                               /* ms */
extern volatile u32 sound_gaps;                        /* counts up: nothing of ours was left to play */
extern volatile int sound_channels, sound_ac3;         /* what the output accepts: 2, 6 or 8 (0 not asked yet); an AC-3 bit stream */
enum { SOUND_IDLE, SOUND_ASKING, SOUND_ON, SOUND_REFUSED, SOUND_TAKEN };
extern volatile int sound_state;
extern volatile int sound_lost;                        /* the car's sound is another's: it was taken, or it is refused */
int sound_mine(void);                                  /* 1: the car has given it to us and not taken it back */
extern volatile int sound_other_place;                 /* 1: the unit has this app among the others, not among the media apps */
void sound_hush(int on);                               /* silent, with a short ramp down and up; what plays goes on */
extern volatile int sound_hushed;
/* film mode, see film.c */
enum { SOUND_GAME, SOUND_HOLDS, SOUND_PLAYS };         /* HOLDS: what is put waits */
void sound_film(int mode);
void sound_flush(void);                                /* what waits is dropped */
u32 sound_head(u32 *time);                             /* ms that wait; time: of the first of them */
void sound_skip(u32 time);                             /* what is older than this is dropped */
int sound_clock(u32 *time, u32 now);                   /* 1: the sound plays, and this is the time of what is heard now */

/* ---- hush.c: Android Auto+ speaks a direction ---- */
void hush_tick(int listen);                            /* often, from one thread. listen: our sound plays and the setting is on */
void hush_look(void);                                  /* reads the disk: only on the thread of the files, see os.c */
u32 hush_slowest(void);                                /* the longest time in ms that the disk took since the last call */

/* ---- os.c, firewall.c, permit.cpp ---- */
void os_start(void);
void files_start(void);
void firewall_start(void);                             /* before any thread */
int firewall_permit(int protocol, int port);           /* outgoing, 6 TCP or 17 UDP, to this port; 0: the rule is in force */
int permit_ask(const char *url);                       /* "https://host:port/"; "" gives it back. Never on the window's thread */

/* ---- the picture on the unit's video plane behind the window, see stage.c and graph30.c ---- */
extern volatile int hole_want, hole_is;                /* the window is see-through; answered by shell.cpp */
extern volatile int app_shown;                         /* the app is on the screen. shell.cpp sets it */
extern volatile int app_close;                         /* the button of the page that closes the app. shell.cpp sets it */
extern volatile int app_quit;                          /* the thread of the connection has let go of everything: shell.cpp ends the program */
extern volatile int app_ending;                         /* the event loop is over, main.cpp: the connection is closed at once, and nothing else */
extern volatile int hidden_music;                       /* screen.c: the link broke under hidden music, and it is connected again: run_stop must not say stop */

/* ---- dim.c ---- */
void dim_start(const char *app);
void dim_show(const char *artist, const char *title, int playing);      /* title "": nothing plays */
void run_cut(void);                                    /* takes the picture away. Any thread */
int run_pictures(void);                                /* 1: from before stage_open to the end of stage_close */
int run_stop(void);                                    /* 1: what waits for the network is to give up */
void result(const char *f, ...);                       /* a word for the log and the page */
u32 us(void);

/* ---- screen.c: the connection to the phone, on a thread of its own ---- */
void screen_start(void);

/* ---- measure.c: the car's own test of its screen, kept in the data folder ---- */
enum { EXACT_UNKNOWN, EXACT_GOOD, EXACT_BAD };
typedef struct { int done, exact, shown896, shown748, failed; } tested;      /* shown: pictures a second at 60; 0: not measured. failed: starts at which 748x856 did not work */
void selftest_exact(tested *t, int good);              /* what is known of 748x856 now; kept on the disk */
void selftest_load(tested *t);
void selftest_save(const tested *t);
int selftest_run(tested *t);                           /* about 10 s, with pictures on the screen. 0: cut off, and nothing is changed */

#define LEFT_OPEN L"\\Temp\\AAProdigy-decoder.open"     /* there while a program has the 3.0's decoder open. The name is Android Auto+'s on purpose: each app sees that another one died with it */
#define LEFT_WHO L"\\Temp\\IHU-decoder.who"           /* beside it: the number of the process that wrote it, see graph30.c */
void carword_start(void);                              /* carword.c: the car's word that the camera is about to come */
#ifdef __cplusplus
}
#endif
