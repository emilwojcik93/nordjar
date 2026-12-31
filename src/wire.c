/* wire.c - see wire.h. What a connection needs on the unit was found out by aaayd (Android Auto+, src/net.c, GPL-3.0): the firewall's rule, the
 * registration, a socket that is bound to nothing, and how the phone is found behind the car's module.
 * No address is written to the log. SPDX-License-Identifier: GPL-3.0-only */
#include "unit.h"
#include "wire.h"
#include "../core/os.h"

#define FIONBIO 0x8004667Eu
typedef struct { u32 count, s[64]; } set;
typedef struct { WORD family, port; u32 ip; u32 zero[2]; } address;
typedef struct { BYTE ttl, tos, flags, size; void *data; } ip_opt;
static struct {
  int ok;
  int (*startup)(WORD, void *), (*error)(void);
  u32 (*socket)(int, int, int);
  int (*connect)(u32, const void *, int), (*send)(u32, const void *, int, int), (*recv)(u32, void *, int, int), (*close)(u32);
  int (*select)(int, set *, set *, set *, const long *), (*ioctl)(u32, long, u32 *);
  int (*get_option)(u32, int, int, void *, int *), (*option)(u32, int, int, const void *, int);
  DWORD (*adapters)(void *, DWORD *);
  HANDLE (*icmp_open)(void);
  DWORD (*icmp_echo)(HANDLE, u32, void *, WORD, ip_opt *, void *, DWORD, DWORD);
  int (*icmp_close)(HANDLE);
} n;

int wire_load(void)
{
  static u8 data[1024];
  static int tried;
  if (tried) return n.ok;
  tried = 1;
  HANDLE w = dll_load("ws2.dll"), i = dll_load("iphlpapi.dll");
  n.startup = dll_function(w, "WSAStartup"); n.error = dll_function(w, "WSAGetLastError"); n.socket = dll_function(w, "socket"); n.connect = dll_function(w, "connect");
  n.send = dll_function(w, "send"); n.recv = dll_function(w, "recv"); n.close = dll_function(w, "closesocket");
  n.select = dll_function(w, "select"); n.ioctl = dll_function(w, "ioctlsocket"); n.get_option = dll_function(w, "getsockopt"); n.option = dll_function(w, "setsockopt");
  n.adapters = dll_function(i, "GetAdaptersInfo"); n.icmp_open = dll_function(i, "IcmpCreateFile"); n.icmp_echo = dll_function(i, "IcmpSendEcho"); n.icmp_close = dll_function(i, "IcmpCloseHandle");
  if (n.startup && n.error && n.socket && n.connect && n.send && n.recv && n.close && n.select && n.ioctl && n.get_option && n.option) n.ok = !n.startup(0x0202, data);
  return n.ok;
}

int wire_number(const char *t, u32 *ip)
{
  u32 out = 0;
  for (int i = 0; i < 4; i++) {
    u32 v = 0; int d = 0;
    for (; *t >= '0' && *t <= '9' && d < 4; t++, d++) v = v * 10 + (u32)(*t - '0');
    if (!d || d > 3 || v > 255 || *t != (i < 3 ? '.' : 0)) return 0;
    if (i < 3) t++;
    out |= v << 8 * i;
  }
  *ip = out;
  return out != 0;
}
void wire_text(char *o, int cap, u32 ip) { fmt(o, cap, "%d.%d.%d.%d", ip & 255, ip >> 8 & 255, ip >> 16 & 255, ip >> 24); }

/* The framework is known to take "https://host:443/". The other forms are tried by Android Auto+; which of them opens another port is one of the questions. */
int wire_leave(int protocol, const char *host, int port, int way)
{
  char t[200];
  int rule = !firewall_permit(protocol, port);
  if (!way) return rule;
  fmt(t, sizeof t, way == 1 ? "https://%s:%d/" : way == 2 ? "%s:%d" : "%s", host, port);
  return permit_ask(t);
}
static int ready(u32 s, int write, u32 ms)             /* 1 ready, 0 not yet, -1 broken */
{
  set a = { 1, { s } }, bad = { 1, { s } };
  long t[2] = { (long)(ms / 1000), (long)(ms % 1000 * 1000) };
  int r = n.select(0, write ? 0 : &a, write ? &a : 0, &bad, t);
  return r < 0 || (r && !a.count) ? -1 : r > 0;
}
u32 wire_tcp(u32 ip, int port, u32 ms, int *e)
{
  address a = { 2, (WORD)((port & 255) << 8 | port >> 8), ip, { 0, 0 } };
  u32 s = n.socket(2, 1, 6), on = 1, off = 0;
  *e = 0;
  if (s == NO_SOCKET) { *e = n.error(); return s; }
  n.ioctl(s, (long)FIONBIO, &on);
  if (n.connect(s, &a, sizeof a) && (*e = n.error()) == 10035) {
    int r = 0, size = sizeof *e;
    for (u32 t = GetTickCount(); !r && GetTickCount() - t < ms && !run_stop(); ) r = ready(s, 1, 20);
    *e = r > 0 ? 0 : -2;
    if (r < 0 && (n.get_option(s, 0xFFFF, 0x1007, e, &size) || !*e)) *e = 10061;
  }
  if (*e) { n.close(s); return NO_SOCKET; }
  int one = 1, room = 256 * 1024;
  n.option(s, 6, 1, &one, 4);                          /* TCP_NODELAY */
  n.option(s, 0xFFFF, 0x1002, &room, 4);               /* SO_RCVBUF */
  n.ioctl(s, (long)FIONBIO, &off);
  return s;
}
int wire_send(u32 s, const u8 *p, u32 k) { while (k) { if (ready(s, 1, 3000) <= 0) return 0; int r = n.send(s, p, (int)(k > 16384 ? 16384 : k), 0); if (r <= 0) return 0; p += r; k -= (u32)r; } return 1; }
int wire_recv(u32 s, u8 *p, u32 most, u32 ms)
{
  int r = ready(s, 0, ms);
  if (r <= 0) return r ? -1 : -2;
  r = n.recv(s, p, (int)most, 0);
  return r < 0 ? -1 : r;
}
void wire_close(u32 s) { if (s != NO_SOCKET) n.close(s); }

static int is_private(u32 ip) { u32 a = ip & 255, b = ip >> 8 & 255; return a == 10 || (a == 192 && b == 168) || (a == 172 && (b & 0xF0) == 16); }
int wire_gateways(u32 *ip, int most)
{
  static u8 b[16384];
  DWORD size = sizeof b;
  int count = 0, left = 24;
  static const char *const OWN[] = { "none", "private", "the car's own", "other" }, *const GATE[] = { "none", "private", "the car's module", "other" };
  static u32 said[24];                                 /* what the log has: written again only when something has changed */
  static int nsaid;
  u32 seen[24];
  int k = 0;
  if (!n.adapters || n.adapters(b, &size)) return 0;
  for (const u8 *a = b; a && left--; a = *(u8 *const *)(const void *)a) {      /* IP_ADAPTER_INFO */
    u32 g = 0, o = 0;
    wire_number((const char *)a + 0x1B0, &o); wire_number((const char *)a + 0x1D8, &g);
    if (g && o && count < most) ip[count++] = g;
    seen[k++] = *(const u32 *)(const void *)(a + 0x1A0) << 8 | (u32)(!o ? 0 : is_private(o) ? 1 : (o & 0xFFFF) == 0x12C6 ? 2 : 3) << 4 | (u32)(!g ? 0 : is_private(g) ? 1 : (g & 0xFFFF) == 0x12C6 ? 2 : 3);
  }
  if (k != nsaid || memcmp(seen, said, (u32)k * 4)) {
    for (int i = 0; i < k; i++) LOG("[net] network of kind %u: address %s, gateway %s", seen[i] >> 8, OWN[seen[i] >> 4 & 15], GATE[seen[i] & 15]);
    memcpy(said, seen, (u32)k * 4); nsaid = k;
  }
  return count;
}
u32 wire_phone(void)
{
  static u8 request[32] __attribute__((aligned(8)));
  static u32 answer[128] __attribute__((aligned(8)));  /* ICMP_ECHO_REPLY: the hop that dropped the echo, then why */
  ip_opt opt = { 2, 0, 0, 0, 0 };
  HANDLE h;
  u32 found = 0;
  if (!n.icmp_open || !n.icmp_echo || !n.icmp_close || !(h = n.icmp_open()) || h == INVALID_HANDLE_VALUE) return 0;
  if (n.icmp_echo(h, 0x08080808u, request, sizeof request, &opt, answer, sizeof answer, 1000) >= 1 && answer[1] == 11013 && is_private(answer[0])) found = answer[0];
  n.icmp_close(h);
  return found;
}

/* ---- the messages ---- */
int link_say(link *l, int type, const void *p, u32 k)
{
  u8 b[8 + 1024];
  memset(b, 0, 8); b[0] = (u8)type; to32(b + 4, k);
  if (k > 1024) return wire_send(l->s, b, 8) && wire_send(l->s, p, k);      /* LOG */
  if (k) memcpy(b + 8, p, k);
  return wire_send(l->s, b, 8 + k);
}
int link_open(link *l, const char *host, u32 ip, int port, const u8 *token, int w, int h, int fps, int wants, int *e)
{
  static const char name[] = "Volvo " APP_NAME;
  static int way;                                      /* what has worked last */
  u8 *keep = l->b, b[28 + sizeof name];
  memset(l, 0, sizeof *l); l->b = keep; l->s = NO_SOCKET;
  if (!l->b && !(l->b = ihu_alloc(LINK_MOST + 65536))) { *e = 8; return 0; }
  for (int i = 0; i < WAYS; i++) {                     /* only as much leave as is needed: the next way only if the firewall refuses */
    int k = (way + i) % WAYS;
    wire_leave(6, host, port, k);
    l->s = wire_tcp(ip, port, 6000, e);
    if (l->s != NO_SOCKET || *e != 10013) { if (l->s != NO_SOCKET) { way = k; LOG("[net] connected with way %d", k); } break; }
  }
  if (l->s == NO_SOCKET) return 0;
  memcpy(b, "IHUC", 4); to16(b + 4, 1); to16(b + 6, (u32)w); to16(b + 8, (u32)h); b[10] = (u8)fps; b[11] = (u8)wants;
  memcpy(b + 12, token, 16); memcpy(b + 28, name, sizeof name - 1);
  if (link_say(l, HELLO, b, 28 + sizeof name - 1)) return 1;
  link_close(l); *e = 10054;
  return 0;
}
int link_next(link *l, message *m, u32 ms)
{
  u32 end = GetTickCount() + ms;
  if (l->used) { l->have -= l->used; if (l->have) memmove(l->b, l->b + l->used, l->have); l->used = 0; }
  for (;;) {
    if (l->have >= 8) {
      u32 k = be32(l->b + 4);
      if (k > LINK_MOST) { LOGE("[net] a message of %u bytes: the connection is given up", k); return -1; }
      if (l->have >= 8 + k) { m->type = l->b[0]; m->flags = l->b[1]; m->p = l->b + 8; m->n = k; l->used = 8 + k; return 1; }
    }
    int left = (int)(end - GetTickCount());
    int r = wire_recv(l->s, l->b + l->have, LINK_MOST + 65536 - l->have, left > 0 ? (u32)left : 0);
    if (r == -2) return 0;
    if (r <= 0) return -1;
    l->have += (u32)r;
  }
}
void link_close(link *l) { wire_close(l->s); l->s = NO_SOCKET; l->have = l->used = 0; }
