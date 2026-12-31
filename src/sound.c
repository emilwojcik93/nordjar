/* sound.c - plays the sound that the phone sends. In game mode it is never a clock: the picture does not wait for it. In film mode it is the clock
 * of the film (film.c).
 * The dealings with the car and with waveOut are from Android Auto+ (aaayd), where they run in cars.
 *
 * The car gives its sound to one app at a time. We ask for it when the first sound comes, and stop at once when the car takes it back. */
#include "unit.h"
#include "../core/settings.h"

typedef struct __attribute__((packed)) { WORD tag, channels; DWORD rate, bytes_per_second; WORD block, bits, extra; } wave_format;   /* WAVEFORMATEX: 18 bytes */
typedef struct __attribute__((packed)) { wave_format f; WORD valid; DWORD mask; unsigned char sub[16]; } wave_extensible;      /* WAVEFORMATEXTENSIBLE */
typedef struct { WORD mid, pid; DWORD version; unsigned short name[32]; DWORD formats; WORD channels, reserved; DWORD support; } wave_caps;
typedef struct wave_header { char *data; DWORD length, recorded, user, flags, loops; struct wave_header *next; DWORD reserved; } wave_header;
typedef char wave_check[sizeof(wave_format) == 18 && sizeof(wave_extensible) == 40 && sizeof(wave_caps) == 84 ? 1 : -1];
#define DONE 1
#define RATE 48000u
#define FRAMES 480
enum { AGAIN = 30 };                                   /* ms */
enum { SHORT_FILM = 200 };                             /* ms. A film buffer up to this is a game's "even pictures": what a silence of the link left late does not stay */
#define BUFFERS 6                                      /* 60 ms in all */
#define MOST 8
#define BLEND 240                                      /* frames of the ramp where the sound starts, stops or jumps: 5 ms */
static short samples[BUFFERS][FRAMES * MOST];
static wave_header header[BUFFERS];
volatile int sound_state, sound_channels, sound_ac3, sound_hushed;
volatile u32 sound_gaps;
void sound_hush(int on) { sound_hushed = on; }

/* ---- what is to be played: frames of MOST places, of which the first `channels` are used ---- */
#define RING 131072u                                   /* 2.7 s, for film mode; game mode uses half of it. A power of two */
static short ring[RING][MOST];
static u32 in, out;                                    /* counted in frames */
static int channels = 2;
static u32 over_since;
static int jumped, flowing;                            /* what comes next does not follow what was played: ramp to it; the last frame came from the ring */
static lock lk;
static int mode;                                       /* SOUND_GAME, SOUND_HOLDS, SOUND_PLAYS */
static u32 ends;                                       /* the time just after the newest frame in the ring */
static u32 heard_time, heard_at;                       /* what was heard at the tick heard_at; 0: nothing yet */
static int flushed;                                    /* the next silence was asked for: it is no gap */
static HANDLE wake;
static volatile int wanted, ours, leaving;
volatile int sound_lost;                               /* the car has given its sound to another app, or refuses it */
int sound_mine(void) { return ours && !sound_lost; }

static void flush(void) { in = out = 0; over_since = 0; jumped = 1; heard_at = 0; }      /* with the lock */
static u32 head_time(void) { return ends - (in - out) / (RATE / 1000); }
void sound_film(int m) { lock_in(&lk); mode = m; if (m != SOUND_PLAYS) heard_at = 0; lock_out(&lk); }
void sound_flush(void) { lock_in(&lk); flush(); flushed = 1; lock_out(&lk); }
u32 sound_head(u32 *time) { lock_in(&lk); u32 r = (in - out) / (RATE / 1000); *time = head_time(); lock_out(&lk); return r; }
void sound_skip(u32 time)
{
  lock_in(&lk);
  int old = (int)(time - head_time());
  if (old > 0 && in != out) { u32 n = (u32)old * (RATE / 1000); out += n < in - out ? n : in - out; jumped = 1; }
  lock_out(&lk);
}
int sound_clock(u32 *time, u32 now)
{
  lock_in(&lk);
  int r = mode == SOUND_PLAYS && heard_at && now - heard_at < 100 && sound_state == SOUND_ON;
  if (r) *time = heard_time + (now - heard_at);
  lock_out(&lk);
  return r;
}
void sound_put(const short *s, int frames, int n, u32 time)
{
  if (!wanted || n < 1 || n > MOST) return;
  lock_in(&lk);
  if (n != channels) { flush(); channels = n; }
  for (int i = 0; i < frames; i++, in++) for (int c = 0; c < MOST; c++) ring[in % RING][c] = c < n ? s[i * n + c] : 0;
  ends = time + (u32)frames / (RATE / 1000);
  u32 most = mode ? RING : RING / 2;
  if (in - out > most) { out = in - most; jumped = 1; }
  lock_out(&lk);
}
u32 sound_waiting(void) { lock_in(&lk); u32 r = (in - out) / (RATE / 1000); lock_out(&lk); return r; }

/* ---- from the phone's channels to the output's ---- */
/* The phone's order: 1 mono; 2 L R; 3 L R C; 4 L R, rear L R; 5 L R C, rear L R; 6 L R C LFE, rear L R; 7 L R C LFE, rear C, side L R;
 * 8 L R C LFE, rear L R, side L R. LEFT, RIGHT: that speaker in full; L3, R3, BOTH3: at -3 dB; NONE: left out of stereo */
enum { NONE, LEFT, RIGHT, L3, R3, BOTH3, BOTH };
static const unsigned char STEREO[MOST + 1][MOST] = {
  { 0 }, { BOTH }, { LEFT, RIGHT }, { LEFT, RIGHT, BOTH3 }, { LEFT, RIGHT, L3, R3 }, { LEFT, RIGHT, BOTH3, L3, R3 }, { LEFT, RIGHT, BOTH3, NONE, L3, R3 },
  { LEFT, RIGHT, BOTH3, NONE, BOTH3, L3, R3 }, { LEFT, RIGHT, BOTH3, NONE, L3, R3, L3, R3 } };
/* where the phone's channel goes among 6 or 8 (FL FR FC LFE BL BR SL SR) */
static const signed char PLACE[MOST + 1][MOST] = {
  { 0 }, { 2 }, { 0, 1 }, { 0, 1, 2 }, { 0, 1, 4, 5 }, { 0, 1, 2, 4, 5 }, { 0, 1, 2, 3, 4, 5 }, { 0, 1, 2, 3, -1, 6, 7 }, { 0, 1, 2, 3, 4, 5, 6, 7 } };
static int clamp(int v) { return v > 32767 ? 32767 : v < -32768 ? -32768 : v; }
static void mix(int *to, const short *from, int n, int width)
{
  enum { THREE = 23170 };                              /* -3 dB in 1/32768 */
  for (int c = 0; c < width; c++) to[c] = 0;
  if (width == 2) {
    for (int c = 0; c < n; c++) {
      int way = STEREO[n][c], v = from[c], low = v * THREE >> 15;
      if (way == LEFT || way == BOTH) to[0] += v;
      if (way == RIGHT || way == BOTH) to[1] += v;
      if (way == L3 || way == BOTH3) to[0] += low;
      if (way == R3 || way == BOTH3) to[1] += low;
    }
  } else for (int c = 0; c < n; c++) {
    int p = PLACE[n][c];
    if (p < 0) { to[4] += from[c] * THREE >> 15; to[5] += from[c] * THREE >> 15; }      /* the one rear speaker of seven */
    else to[p] += from[c];
  }
  for (int c = 0; c < width; c++) to[c] = clamp(to[c]);
}

/* one buffer of `width` channels at hz, which is heard in `ahead` ms. Returns 1 if the ring ran out in it (after it had sound): a gap */
static int fill(short *to, int width, u32 hz, u32 now, u32 ahead)
{
  static u32 part;                                     /* of a frame, in 1/65536 */
  static int blend, hold[MOST], last[MOST];
  static u32 loud = 1u << 30;                          /* of the ramp of 100 ms down and up, in frames; more: the full sound */
  u32 step = (RATE << 16) / hz;
  int i, gap = 0, mixed[MOST];
  lock_in(&lk);
  u32 delay = (u32)(mode ? g_set.film : g_set.sound_delay) * (RATE / 1000);      /* what may wait */
  int hurry = !mode || (mode == SOUND_PLAYS && g_set.film <= SHORT_FILM);
  if (hurry && in - out > delay + 40 * (RATE / 1000)) {         /* too much for a second: the oldest goes */
    if (!over_since) over_since = now | 1;
    else if ((int)(now - over_since) >= 1000) { LOG("[sound] %u ms waited: the oldest is dropped", (in - out) / (RATE / 1000)); out = in - delay; over_since = 0; jumped = 1; }
  } else over_since = 0;
  if (mode == SOUND_PLAYS && in != out) { heard_time = head_time() - ahead; heard_at = now | 1; }
  for (i = 0; i < FRAMES; i++) {
    int have = mode != SOUND_HOLDS && in - out > (step != 65536);      /* at another rate the next frame is needed too */
    if (!mode && !flowing && in - out < AGAIN * (RATE / 1000)) have = 0;      /* it has run dry: a little is gathered, or each late message is one more hole */
    if (have) {
      const short *a = ring[out % RING];
      short between[MOST];
      if (step != 65536) {
        const short *b = ring[(out + 1) % RING];
        int f = (int)(part >> 8);
        for (int c = 0; c < MOST; c++) between[c] = (short)(a[c] + ((b[c] - a[c]) * f >> 8));
        a = between;
      }
      mix(mixed, a, channels, width);
      part += step;
      u32 whole = part >> 16;
      part &= 0xFFFF;
      out += whole < in - out ? whole : in - out;
    } else for (int c = 0; c < width; c++) mixed[c] = 0;
    if (have != flowing || (jumped && have)) {         /* it starts, stops or jumps: from the last value to the new one */
      for (int c = 0; c < width; c++) hold[c] = last[c];
      blend = BLEND;
      if (flowing && !have && !flushed) gap = 1;
    }
    if (have) jumped = flushed = 0;
    flowing = have;
    if (blend) { for (int c = 0; c < width; c++) mixed[c] += (hold[c] - mixed[c]) * blend / BLEND; blend--; }
    for (int c = 0; c < width; c++) last[c] = mixed[c];
    u32 ramp = hz / 10;                                /* the navigation speaks: the samples are taken as ever, and heard as nothing */
    if (loud > ramp) loud = ramp;
    if (sound_hushed) loud -= loud > 0; else loud += loud < ramp;
    for (int c = 0; c < width; c++) to[i * width + c] = (short)(loud < ramp ? mixed[c] * (int)loud / (int)ramp : mixed[c]);
  }
  lock_out(&lk);
  return gap;
}

/* ---- whose the sound is ---- */
typedef unsigned char (*member)(void *);               /* a bool member function: only the low byte counts */
static void *resources, *media;
static member ask, stopped;
static unsigned char (*device_id)(void *, int, DWORD *), (*mute)(void *, int);

volatile int sound_other_place;
/* AbstractQVICIFResourceStatCallBack: a destructor and 13 calls, each with one answer. They may come on any thread; the answer
 * to a question comes on ours, before the question returns. */
static void call_other(void *self, int a) { (void)self; (void)a; }
static void call_answer(void *self, int a) { (void)self; ours = a & 0xFF; if (ours) sound_lost = 0; }
static void call_back(void *self, int a) { (void)self; (void)a; ours = 0; sound_lost = 1; }
static void call_changed(void *self, int a) { (void)self; ours = a & 0xFF; sound_lost = !ours; LOG("[sound] the car: its sound is %s", ours ? "ours" : "another's"); SetEvent(wake); }
static void *const calls[14] = { (void *)call_other, (void *)call_other, (void *)call_other, (void *)call_other, (void *)call_answer, (void *)call_back, (void *)call_changed,
                                 (void *)call_other, (void *)call_other, (void *)call_other, (void *)call_other, (void *)call_other, (void *)call_other, (void *)call_other };
static const void *const listener[1] = { calls };

static int find_owner(void)
{
  void *(*stat)(void) = qvi("?GetInstance@QVICIFResourceStat@@SAPAV1@XZ");
  void *(*med)(void) = qvi("?GetInstance@QVICIFMedia@@SAPAV1@XZ");
  unsigned char (*listen)(void *, const void *) = qvi("?SetOnEventCallback@QVICIFResourceStat@@QAA_NPAVAbstractQVICIFResourceStatCallBack@@@Z");
  int (*priority)(void *) = qvi("?GetAudioPriority@QVICIFResourceStat@@QBA?AW4QVICIF_AUDIO_PRIORITY@QtVictoriaIF_Common@@XZ");
  ask = qvi("?RequestAudioOutputEntertainment@QVICIFResourceStat@@QBA_NXZ");
  stopped = qvi("?ReportStoppedOutEntertainment@QVICIFResourceStat@@QBA_NXZ");
  device_id = qvi("?GetWaveDeviceId@QVICIFMedia@@QBA_NW4QVICIF_SOUND_WAVE_DEVICE_TYPE@1@PAK@Z");
  mute = qvi("?RequestSetMuteStatus@QVICIFMedia@@QAA_N_N@Z");
  if (!stat || !med || !listen || !ask || !stopped || !device_id || !mute) return 0;
  if (!(resources = stat()) || !(media = med())) return 0;
  int heard = listen(resources, listener) & 0xFF;
  LOG("[sound] audio priority %d (0 is media), the car's answers are heard: %d", priority ? priority(resources) : -1, heard);
  return heard;
}

/* An app that is not in the place for media (Category 3, see app.conf) got the sound once in a car with an IHU 3.0 and was refused it after another source had had it.
 * What a CarPlay app tries then (klusekP's src/voice.h); which of these helps is not known, so the log says each. how: 1 to 3 */
static void ask_otherwise(int how)
{
  if (how == 1) LOG("[sound] way 1, we say that we have stopped: %d", stopped(resources) & 0xFF);
  if (how == 2) { member give_back = qvi("?ReleaseAudioOutputEntertainment@QVICIFResourceStat@@QBA_NXZ"); if (give_back) LOG("[sound] way 2, given back: %d", give_back(resources) & 0xFF); }
  if (how == 3) {
    unsigned char (*listen)(void *, const void *) = qvi("?SetOnEventCallback@QVICIFResourceStat@@QAA_NPAVAbstractQVICIFResourceStatCallBack@@@Z");
    if (listen) LOG("[sound] way 3, listening anew: %d", listen(resources, listener) & 0xFF);
  }
  Sleep(200);
}

/* ---- playing ---- */
static int (*w_open)(HANDLE *, UINT, const wave_format *, DWORD, DWORD, DWORD);
static int (*w_prepare)(HANDLE, wave_header *, UINT), (*w_unprepare)(HANDLE, wave_header *, UINT), (*w_write)(HANDLE, wave_header *, UINT);
static int (*w_reset)(HANDLE), (*w_close)(HANDLE), (*w_caps)(UINT, wave_caps *, UINT);

static DWORD output(void)
{
  DWORD device = 0xFFFFFFFFu;
  if (!device_id || !(device_id(media, 4, &device) & 0xFF)) device = 0xFFFFFFFFu;
  return device;
}
static const wave_format *format(wave_extensible *x, int width, u32 hz, int extensible)
{
  static const unsigned char PCM[16] = { 1, 0, 0, 0, 0, 0, 0x10, 0, 0x80, 0, 0, 0xAA, 0, 0x38, 0x9B, 0x71 };
  memset(x, 0, sizeof *x);
  x->f.tag = extensible ? 0xFFFE : 1; x->f.channels = (WORD)width; x->f.rate = hz; x->f.block = (WORD)(width * 2); x->f.bytes_per_second = hz * (u32)width * 2; x->f.bits = 16;
  if (extensible) { x->f.extra = 22; x->valid = 16; x->mask = width == 8 ? 0x63F : width == 6 ? 0x3F : 3; memcpy(x->sub, PCM, 16); }
  return &x->f;
}
/* What the output accepts, asked without a sound (WAVE_FORMAT_QUERY: nothing is opened) */
static void ask_formats(void)
{
  wave_extensible x;
  DWORD device = output();
  int takes[3] = { 0 };
  static const int WIDTH[3] = { 2, 6, 8 };
  wave_caps caps;
  memset(&caps, 0, sizeof caps);
  if (w_caps && !w_caps(device, &caps, sizeof caps)) LOG("[sound] device %d: \"%S\", %u channels, formats %x, support %x", (int)device, caps.name, caps.channels, caps.formats, caps.support);
  for (int i = 0; i < 3; i++) {
    int ext = w_open(0, device, format(&x, WIDTH[i], RATE, 1), 0, 0, 1), plain = w_open(0, device, format(&x, WIDTH[i], RATE, 0), 0, 0, 1);
    takes[i] = !ext || !plain;
    LOG("[sound] query %d channels: extensible %d, plain %d (0 is accepted)", WIDTH[i], ext, plain);
  }
  format(&x, 2, RATE, 0);
  x.f.tag = 0x0092;                                    /* WAVE_FORMAT_DOLBY_AC3_SPDIF */
  int ac3 = w_open(0, device, &x.f, 0, 0, 1);
  LOG("[sound] query AC-3 over S/PDIF: %d (0 is accepted)", ac3);
  sound_ac3 = !ac3;
  sound_channels = takes[2] ? 8 : 2;                   /* 6 without 8 does not count: the unit accepts it, plays it, and nothing is heard */
}
static int width_for(int n)                            /* how the output is opened for n channels of the phone */
{
  if (n <= 2) return 2;
  if (n <= 6 && sound_channels >= 6) return 6;
  return sound_channels == 8 ? 8 : 2;
}

/* until nobody wants it any more, the output is not ours, or the number of channels changes; 0: it does not work */
static int play(void)
{
  static const DWORD RATES[2] = { RATE, 44100 };
  HANDLE to = 0;
  DWORD device = output(), hz = RATE;
  wave_extensible x;
  int e = 1, result = 1, width = width_for(channels);
  u32 written = 0, gaps = sound_gaps, asked = GetTickCount();
  if (width > 2) {
    for (int ext = 1; ext >= 0 && e; ext--) e = w_open(&to, device, format(&x, width, RATE, ext), 0, 0, 0);
    LOG("[sound] waveOutOpen, device %d, %d channels: %d (0 is good)", (int)device, width, e);
    if (e) { sound_channels = 2; width = 2; }
  }
  for (int k = 0; k < 2 && e; k++) {
    hz = RATES[k];
    e = w_open(&to, device, format(&x, 2, hz, 0), 0, 0, 0);
    LOG("[sound] waveOutOpen, device %d, %u Hz: %d (0 is good)", (int)device, hz, e);
  }
  if (e) return 0;
  for (int i = 0; i < BUFFERS; i++) {
    memset(&header[i], 0, sizeof header[i]);
    header[i].data = (char *)samples[i];
    header[i].length = (DWORD)(FRAMES * 2 * width);
    if ((e = w_prepare(to, &header[i], sizeof header[i]))) { LOGE("[sound] waveOutPrepareHeader: %d", e); w_close(to); return 0; }
    header[i].flags |= DONE;
  }
  LOG("[sound] mute off: %d", mute(media, 0) & 0xFF);
  for (u32 t = GetTickCount(); wanted && ours && sound_waiting() < 40 && GetTickCount() - t < 200; ) Sleep(3);
  lock_in(&lk);                                        /* what has waited for the output beyond sound_delay is old */
  u32 keep = (u32)g_set.sound_delay * (RATE / 1000);
  if (!mode && in - out > keep) out = in - keep;
  jumped = 1; flowing = 0; over_since = 0;
  lock_out(&lk);
  for (int i = 0; ; i = (i + 1) % BUFFERS) {
    volatile DWORD *flags = &header[i].flags;
    for (u32 t = GetTickCount(); !(*flags & DONE) && wanted && ours; Sleep(3))
      if (GetTickCount() - t > 3000) { LOGE("[sound] the output has stopped taking anything"); result = 0; goto done; }
    if (!wanted || !ours || width_for(channels) != width) break;
    sound_state = SOUND_ON;                            /* again: off and on may have followed too quickly to be seen here */
    if (GetTickCount() - asked > 1000) { ask(resources); asked = GetTickCount(); if (!ours) break; }
    int busy = 0;
    /* A buffer is not filled before there is sound for it, as long as the output still has two of ours: what it holds bridges a late message */
    for (;;) {
      busy = 0;
      for (int k = 0; k < BUFFERS; k++) busy += !(header[k].flags & DONE);
      if (busy <= 2 || sound_waiting() >= 10 || !wanted || !ours) break;
      Sleep(3);
    }
    if (!wanted || !ours) break;
    /* The output takes several buffers at once, so one that is done says nothing: it ran dry only when all of them are done */
    int dry = written >= BUFFERS;
    for (int k = 0; k < BUFFERS && dry; k++) dry = (header[k].flags & DONE) != 0;
    if (fill(samples[i], width, hz, GetTickCount(), (u32)busy * (FRAMES * 1000 / RATE)) || dry) sound_gaps++;
    header[i].flags &= ~(DWORD)DONE;
    if ((e = w_write(to, &header[i], sizeof header[i]))) { LOGE("[sound] waveOutWrite: %d", e); result = 0; break; }
    if (++written % 3000 == 0) LOGD("[sound] 30 s played; %u gaps; %u ms waiting", sound_gaps - gaps, sound_waiting());
  }
done:
  if (w_reset) w_reset(to);
  if (w_unprepare) for (int i = 0; i < BUFFERS; i++) w_unprepare(to, &header[i], sizeof header[i]);
  LOG("[sound] waveOutClose: %d, %u ms were played, %u gaps", w_close(to), written * 10, sound_gaps - gaps);
  return result;
}

static DWORD sound_thread(void *unused)
{
  (void)unused;
  Sleep(1200);
  HANDLE dll = dll_load("coredll.dll");
  w_open = dll_function(dll, "waveOutOpen"); w_close = dll_function(dll, "waveOutClose");
  w_prepare = dll_function(dll, "waveOutPrepareHeader"); w_unprepare = dll_function(dll, "waveOutUnprepareHeader");
  w_write = dll_function(dll, "waveOutWrite"); w_reset = dll_function(dll, "waveOutReset");
  w_caps = dll_function(dll, "waveOutGetDevCaps");
  int ready = find_owner() && w_open && w_close && w_prepare && w_write;
  if (!ready) LOGE("[sound] the car's sound cannot be used: there will be none");
  if (w_open) ask_formats();
  for (int had = 0, refused = 0, denied = 0; ; ) {   /* denied: the car has refused, after all tries */
    WaitForSingleObject(wake, 100);
    if (ours) had = 1;
    else if (had) { had = 0; LOG("[sound] another source has the sound, the car is told: %d", stopped(resources) & 0xFF); }      /* also when nothing plays */
    if (leaving == 1 && !wanted) {                     /* also if it was never asked for: the car gave it with the start */
      member give_back = resources ? qvi("?ReleaseAudioOutputEntertainment@QVICIFResourceStat@@QBA_NXZ") : 0;
      LOG("[sound] the app ends, the car's sound is given back: %d; it was %s", give_back ? give_back(resources) & 0xFF : -1, ours ? "ours" : "not asked for, or another's");
      had = ours = 0; leaving = 2;
    }
    if (!wanted) { sound_state = SOUND_IDLE; refused = 0; continue; }
    /* Taken: it is not asked for again by itself, as asking takes it from whoever has it, and the car does not tell whether that is a call or a
     * source that the person chose. If the car gives it back by itself, it plays again. */
    if (sound_state == SOUND_TAKEN && ours) { LOG("[sound] the car has given its sound back"); sound_state = SOUND_ASKING; }
    /* Also after a refusal. Not after an output that did not open (play): that would go round without end */
    if (sound_state == SOUND_REFUSED && denied && ours) { LOG("[sound] the car gives the sound that it refused"); sound_state = SOUND_ASKING; }
    if (sound_state == SOUND_REFUSED || sound_state == SOUND_TAKEN) continue;       /* until it is asked for anew */
    if (ready && !ours) {
      if (sound_other_place && refused) ask_otherwise(refused);
      int r = ask(resources) & 0xFF;
      for (int i = 0; i < 20 && !ours; i++) Sleep(25);
      LOG("[sound] asked the car for its sound: %d, it is %s", r, ours ? "ours" : "another's");
    }
    if (ready && !ours && ++refused < (sound_other_place ? 4 : 3)) { SetEvent(wake); continue; }      /* the source before may not have let go of it yet */
    refused = 0;
    if (!ready || !ours) { sound_lost = denied = ready; sound_state = SOUND_REFUSED; continue; }
    had = 1; denied = 0;
    int fine = play();
    if (!ours) { had = 0; LOG("[sound] stopped, the car is told: %d", stopped(resources) & 0xFF); sound_state = SOUND_TAKEN; }
    else if (!fine) sound_state = SOUND_REFUSED;
  }
  return 0;
}

void sound_leave(void)
{
  leaving = 1;
  SetEvent(wake);
  for (int i = 0; i < 100 && leaving == 1; i++) Sleep(10);
}
void sound_play(int on)
{
  lock_in(&lk);
  if (on && !wanted) flush();
  if (on) sound_state = SOUND_ASKING;
  wanted = on;
  lock_out(&lk);
  SetEvent(wake);
}
void sound_start(void)
{
  lock_init(&lk);
  wake = CreateEventW(0, 0, 0, 0);
  thread_start("sound", sound_thread, 0, 0, 235);
}
