/* util.h - small helpers that need neither Windows nor a C library */
#pragma once
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;

/* What the two packages of this source do not share (build.py --films), beside the values of films.conf */
#ifdef FILMS
#define APP_NAME "Rulla"                               /* also the name of its phone app, and of its folders */
#define PHONE_PORT 47810
#define PHONE_ASK "Choose a film on the phone"
#define FIREWALL_SUBLAYER { 0x7a6f93ef, 0x2070, 0x4a0b, { 0x8d, 0x4d, 0xa6, 0x0b, 0x79, 0x12, 0xaa, 0x03 } }
#else
#define APP_NAME "NordJar"
#define PHONE_PORT 47800
#define PHONE_ASK "Start a game on the phone"
#define FIREWALL_SUBLAYER { 0x7608c4b1, 0xe651, 0x44fd, { 0xb8, 0xb1, 0xbf, 0x2a, 0x53, 0x46, 0x95, 0xf8 } }
#endif
#ifdef __cplusplus
extern "C" {
#endif
void *memcpy(void *d, const void *s, size_t n);
void *memmove(void *d, const void *s, size_t n);
void *memset(void *d, int c, size_t n);
int memcmp(const void *a, const void *b, size_t n);
size_t strlen(const char *s);

/* %d %u %x %s %c %% with an optional zero-padded width (%02x), %S: a 16-bit string. Always terminated. Returns the length. */
int fmt_v(char *out, int cap, const char *f, va_list ap);
int fmt(char *out, int cap, const char *f, ...);
int str_eq(const char *a, const char *b);
int str_int(const char *s, int otherwise);
/* "aa bb cc ..." of at most `most` bytes */
const char *hex_text(char *out, int cap, const u8 *p, u32 n, u32 most);

void str_copy(char *to, int cap, const char *from);
int str_find(const char *s, const char *what);         /* where, or -1; capitals do not matter */

/* reading JSON: a value is a stretch of the text, and nothing is built from it */
typedef struct { const char *p, *end; } jv;            /* p 0: there is none */
jv json(const char *p, u32 n);
jv json_key(jv object, const char *key);
int json_next(jv array, jv *it);                       /* it->p 0 at first; 0: that was the last */
const char *json_str(jv v, char *out, int cap);        /* UTF-8; "" if it is no text */
int json_int(jv v, int otherwise);
int json_true(jv v);
u32 json_ticks(jv v);                                  /* Jellyfin's times, 10000 to a ms, in ms */
int json_quote(char *out, int cap, const char *s);     /* "s" with its quotes, for sending */
#ifdef __cplusplus
}
#endif
