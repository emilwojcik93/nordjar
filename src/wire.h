/* wire.h - sockets, and the messages of docs/PROTOCOL.md. SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include "../core/util.h"
#define NO_SOCKET 0xFFFFFFFFu
int wire_load(void);
int wire_number(const char *text, u32 *ip);            /* "1.2.3.4" -> the network's order */
/* leave to go there. way 0: a rule in the firewall; 1 to 3: the address registered with the unit's framework as well, see wire.c. 1: given */
enum { WAYS = 4 };
int wire_leave(int protocol, const char *host, int port, int way);
u32 wire_tcp(u32 ip, int port, u32 ms, int *e);        /* NO_SOCKET: e, -2 for no answer */
int wire_send(u32 s, const u8 *p, u32 n);              /* all of it: 1 */
int wire_recv(u32 s, u8 *p, u32 most, u32 ms);         /* bytes, 0 closed, -1 broken, -2 nothing in that time */
void wire_close(u32 s);
int wire_gateways(u32 *ip, int most);                  /* and says in the log what networks there are, without addresses */
u32 wire_phone(void);                                  /* the phone behind the car's module: the second hop to the internet; 0: none */
void wire_text(char *out, int cap, u32 ip);

/* ---- one connection to the phone ---- */
enum { HELLO = 1, ACK = 3, WANT_KEY, PING, START = 7, STOP, READY = 16, CONFIG, FRAME, PONG, WAIT, REFUSED = 22, SOUND = 24, CAPS = 32, REPORT, TOUCH, CANNOT, LOG_LINES, SETTINGS = 40, OVERLAY, AUDIO, STATE, METRICS, FLUSH, MEDIA, GLOW, SUBTITLE, MARKS, COMMAND = 37 };
enum { WANT_PICTURE = 1, WANT_SOUND = 4, WANT_DISPLAY = 64, WANT_PLAYER = 128 };
enum { LINK_MOST = 2097152 };
typedef struct { u32 s, have, used; u8 *b; } link;
typedef struct { int type, flags; const u8 *p; u32 n; } message;
int link_open(link *l, const char *host, u32 ip, int port, const u8 *token, int w, int h, int fps, int wants, int *e);      /* connects and says HELLO. 1: done */
int link_say(link *l, int type, const void *p, u32 n);
int link_next(link *l, message *m, u32 ms);            /* 1: one, which stays until the next call; 0: none in that time; -1: the connection is over */
void link_close(link *l);
static inline u32 be16(const u8 *p) { return (u32)p[0] << 8 | p[1]; }
static inline u32 be32(const u8 *p) { return (u32)p[0] << 24 | (u32)p[1] << 16 | (u32)p[2] << 8 | p[3]; }
static inline void to16(u8 *p, u32 v) { p[0] = (u8)(v >> 8); p[1] = (u8)v; }
static inline void to32(u8 *p, u32 v) { to16(p, v >> 16); to16(p + 2, v); }
