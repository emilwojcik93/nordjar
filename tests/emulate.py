#!/usr/bin/env python3
"""Runs NordJar.exe, the very file for the unit, in an ARM emulator, with a made-up phone, car and network.

  python tests/emulate.py <story>      one of the stories below; tests/run.py runs them all. They need the build with --fake (tests/fake_plane.c)
  FILMS=1: the same story with Rulla (build with --fake --films)
  needs: pip install unicorn

From Senstream (mackattack3k, gltshhh) and Android Auto+ (aaayd), tests/emulate.py. SPDX-License-Identifier: GPL-3.0-only. Windows CE, Qt, OpenGL ES and the car are stand-ins. So this shows that the
program does what it should with them, not that the unit behaves like them. Time is made up: work takes none."""
import array
import atexit
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

from unicorn import Uc, UcError, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB
from unicorn.arm_const import *

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORY = sys.argv[1] if len(sys.argv) > 1 else "hello"
FILMS = bool(os.environ.get("FILMS"))
BUILD = os.path.join(HERE, "build-fake-films" if FILMS else "build-fake")
NAME, ID, PORT, ASK = ("Rulla", "0x000000f8", 47810, "Choose a film on the phone") if FILMS else ("NordJar", "0x000000f3", 47800, "Start a game on the phone")
PKG = os.path.join(BUILD, "pkg")
CPU = os.environ.get("CPU") or "A9"
OUT = os.path.join(HERE, "build", "emulate", CPU + ("-films-" if FILMS else "-") + STORY + os.environ.get("BESIDE", ""))      # BESIDE: the same story can run at the same time by itself
CATEGORY = int(re.search(r"ApplicationCategory\s*=\s*(\d)", open(os.path.join(PKG, "ManifestFile.ini"), encoding="utf-16").read()).group(1))      # the unit tells the app its own
UNIT = os.path.join(OUT, "unit")
MANIFEST = open(os.path.join(PKG, "ManifestFile.ini"), encoding="utf-16").read()
VERSION = re.search(r'BuildVersion = "v([^"]+)"', MANIFEST).group(1)
APP = "\\HDD3\\Qt\\%s\\app\\" % ID
DATA = os.path.join(UNIT, "HDD3", "Qt", ID, "data")
STUBS, HEAP, HEAP_SIZE, STACKS, STACK, BACK = 0x70000000, 0x20000000, 0x10000000, 0x60000000, 0x100000, 0x700FFF00
R = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
NEVER = float("inf")
SECONDS = 8
# An address of this process alone. Stories run at the same time, and one that has closed its phone still calls the old port: on a shared address
# that call can reach the phone of another story.
HERE_ONLY = "127.%d.%d.%d" % (os.getpid() >> 15 & 127, os.getpid() >> 7 & 255, 1 + (os.getpid() & 127))

shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(DATA)
shutil.copytree(PKG, os.path.join(UNIT, "HDD3", "Qt", ID, "app"))

uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
uc.ctl_set_cpu_model({"A9": UC_CPU_ARM_CORTEX_A9, "A15": UC_CPU_ARM_CORTEX_A15}[CPU])
uc.reg_write(UC_ARM_REG_C1_C0_2, uc.reg_read(UC_ARM_REG_C1_C0_2) | (0xF << 20))
uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
u32 = lambda a: struct.unpack("<I", uc.mem_read(a, 4))[0]
i32 = lambda a: struct.unpack("<i", uc.mem_read(a, 4))[0]
s32 = lambda v: v - (1 << 32) if v >> 31 else v
w32 = lambda a, *v: uc.mem_write(a, struct.pack("<%dI" % len(v), *[x & 0xFFFFFFFF for x in v]))


def cstr(a):
    b = b""
    while b"\0" not in b: b += bytes(uc.mem_read(a + len(b), 16))
    return b[:b.index(b"\0")].decode("latin-1")


def wstr(a, n=None):
    out = ""
    while n is None or len(out) < n:
        c = struct.unpack("<H", uc.mem_read(a + 2 * len(out), 2))[0]
        if n is None and not c: break
        out += chr(c)
    return out


wput = lambda a, t: uc.mem_write(a, t.encode("utf-16le") + b"\0\0")

# ---- memory ----
uc.mem_map(HEAP, HEAP_SIZE)
uc.mem_map(STUBS, 0x100000)
uc.mem_map(STACKS, 96 * STACK)
heap_at, sizes, spare = HEAP, {}, {}


def alloc(n):
    global heap_at
    n = max(8, (n + 7) & ~7)
    if spare.get(n):
        a = spare[n].pop(); uc.mem_write(a, b"\0" * n)
    else:
        a, heap_at = heap_at, heap_at + n + 16
        assert heap_at < HEAP + HEAP_SIZE, "out of memory"
        uc.mem_write(a + n, b"\xA5" * 16)                # a fence behind each block
    sizes[a] = n
    return a


def fences():
    return [hex(a) for a, n in sizes.items() if bytes(uc.mem_read(a + n, 16)) != b"\xA5" * 16]


# ---- the program ----
exe = open(os.path.join(PKG, NAME + ".exe"), "rb").read()
pe = struct.unpack_from("<I", exe, 0x3C)[0]
opt = pe + 24
entry, base = struct.unpack_from("<I", exe, opt + 16)[0], struct.unpack_from("<I", exe, opt + 28)[0]
size = (struct.unpack_from("<I", exe, opt + 56)[0] + 0xFFF) & ~0xFFF
uc.mem_map(base, size)
for i in range(struct.unpack_from("<H", exe, pe + 6)[0]):
    vs, va, rs, ro = struct.unpack_from("<4I", exe, opt + struct.unpack_from("<H", exe, pe + 20)[0] + 40 * i + 8)
    uc.mem_write(base + va, exe[ro:ro + min(rs, vs)])
names, by_name = [], {}


def stub(name):
    if name not in by_name:
        by_name[name] = STUBS + 4 * len(names)
        uc.mem_write(by_name[name], b"\x70\x47\x00\xbf")      # bx lr
        names.append(name)
    return by_name[name] | 1


o = base + struct.unpack_from("<I", exe, opt + 104)[0]
while u32(o + 12):
    ilt, iat, k = base + (u32(o) or u32(o + 16)), base + u32(o + 16), 0
    while u32(ilt + 4 * k):
        n = cstr(base + u32(ilt + 4 * k) + 2)
        w32(iat + 4 * k, alloc(32) if n.startswith("?staticMetaObject") else stub(n))
        k += 1
    o += 20

# ---- threads: one runs until it waits ----
now, stop = 1000.0, None
threads, current, stacks = [], None, list(range(96))


class Thread:
    def __init__(self, fn, args, name, reserved=0):
        self.handle = 0
        self.name, self.wake, self.on, self.then, self.reserved = name, now, None, None, reserved or 0x100000
        self.place = stacks.pop(0)
        self.low = STACKS + STACK * self.place
        self.top = self.low + STACK - 64
        uc.mem_write(self.low, b"\xCD" * (STACK - 64))
        for r in R: uc.reg_write(r, 0)
        for r, a in zip(R, args): uc.reg_write(r, a & 0xFFFFFFFF)
        sp = self.top
        for i, a in enumerate(args[4:]): w32(sp + 4 * i, a)
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, BACK | 1)
        uc.reg_write(UC_ARM_REG_PC, fn)
        self.ctx, self.pc = uc.context_save(), fn

    def used(self):
        b = bytes(uc.mem_read(self.low, STACK - 64))
        return len(b) - (len(b) - len(b.lstrip(b"\xCD")))


def run(t, result=None):
    global current, stop, again
    current, stop, again = t, None, None
    uc.context_restore(t.ctx)
    if result is not None: uc.reg_write(R[0], result & 0xFFFFFFFF)
    try: uc.emu_start(t.pc, BACK)
    except UcError as e:
        print("CRASH in", t.name, e, "pc %x lr %x sp %x" % tuple(uc.reg_read(r) for r in (UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP)))
        raise
    if stop is None:
        t.wake = NEVER
        if t in threads: threads.remove(t); stacks.append(t.place)
        ended.add(t.handle)
        return "ended"
    t.pc = again or uc.reg_read(UC_ARM_REG_LR)
    t.ctx = uc.context_save()
    return stop


def pause(why, until, on=None, then=None):
    """on: a condition that ends the wait early; then: called at its end, gives what the function returns"""
    global stop
    assert not in_call, "the GUI thread waits in " + why
    stop = why
    current.wake, current.on, current.then = until, on, then
    uc.emu_stop()


in_call = 0


def call(fn, *args):
    """calls a function of the program on the GUI thread, which waits in exec()"""
    global in_call, current
    before, current = current, gui
    uc.context_restore(gui.ctx)
    for r, v in zip(R, args): uc.reg_write(r, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, BACK | 1)
    in_call = 1
    uc.emu_start(fn, BACK)
    in_call = 0; current = before
    return uc.reg_read(R[0])


# ---- the stand-ins ----
files, events, next_handle, locks, last_error = {}, {}, 100, {}, 0
props, links, timers, full_asked, updates, tiles, next_frame = {}, {}, {}, [], 0, [], 0
layout = (0, 0, 0, 0, 0, 0, 0)
ended, again = set(), None
crash_handler = []
class Plane:
    """The unit's video plane lies ABOVE the window (seen in a car): where it is, nothing that the window draws is seen. So nothing may be
    drawn there while the picture is up; a moment's overlap while it is moved is let pass."""
    at, since, hidden = None, None, []
    given = []                                        # (when, number) of each picture that went into the decoder
def plane_up():
    if not Plane.at or any(os.path.exists(os.path.join(UNIT, "UH1", f)) for f in ("aside", "held")): return None
    return Plane.at
def under_plane():
    """boxes and letters of the last frame that lie in the picture's rectangle"""
    at = plane_up()
    if not at: return []
    x, y, w, h = at; b = b"".join(Gl.quads); found = []
    for i in boxes(b):
        v = [struct.unpack_from("<4f4B4f2f", b, i + 44 * k) for k in (0, 5)]
        x0, y0, x1, y1 = v[0][0], v[0][1], v[1][0], v[1][1]
        if v[0][7] and x0 < x + w - 2 and x1 > x + 2 and y0 < y + h - 2 and y1 > y + 2: found.append((round(x0), round(y0), round(x1), round(y1)))
    return found
def watch_plane():
    if not under_plane(): Plane.since = None
    elif Plane.since is None: Plane.since = now
    elif now - Plane.since > 150 and len(Plane.hidden) < 5: Plane.hidden.append((round(now), plane_up(), under_plane()[:4])); Plane.since = now
born, pending, wave_done, mutexes, missing = [], [], [], {}, {"btdrt.dll"} if STORY == "no_bt" else set()


class Car: disk, sound_free, listener, hu, log, writes, end, told, stands, channels, ac3, refuse, pairs, formats, rate, quit, exited = 0, True, 0, 0, [], [], 0, 0, True, {2}, False, False, False, [], (2, 48000), False, None
class Gl: calls, bound, unit, blend, tex, shown, shapes, mix, first, size, quads, base, textures = {}, {}, 0, False, {}, [], 0, None, None, None, [], 0, 10


def real(path): return os.path.join(UNIT, *[p for p in path.split("\\") if p])
def arg(i): return uc.reg_read(R[i]) if i < 4 else u32(uc.reg_read(UC_ARM_REG_SP) + 4 * (i - 4))


def handle(v):
    global next_handle
    next_handle += 4
    files[next_handle] = v
    return next_handle


def variant(a):
    kind, v = u32(a), u32(a + 4)
    return s32(v) if kind == 1 else wstr(u32(v))


def later(fn, *args): pending.append((fn, args))           # on a thread of its own, made when nothing else runs


def find_data(a, path, name):
    st = os.stat(os.path.join(path, name))
    d = os.path.isdir(os.path.join(path, name))
    uc.mem_write(a, b"\0" * 560)
    w32(a, 0x10 if d else 0x80); w32(a + 28, 0, st.st_size)
    wput(a + FIND_NAME, name)


FIND_NAME = 40                                         # Windows CE has dwOID in front of the name


class Net: socks, permits, engine, calls, cb, error, https, cut, waits, udp_form, registered, tcp_form, phone, ports = {}, set(), 0, [], 0, 0, 0, False, False, None, "", None, None, {}


def net_ready(s, write):
    """real time passes here, while the unit's stands: the server is a real one"""
    if s not in Net.socks: return True
    if write: return True                              # what is sent into the void goes out all the same
    if Net.cut: return False
    Net.waits = True
    return bool(select.select([Net.socks[s]], [], [], .001)[0])


registry = {
    "HKLM\\Drivers\\USB\\LoadClients\\Default\\Default\\8\\Mass": {"DLL": "usbmsc.dll"}, "HKLM\\Drivers\\USB\\ClientDrivers\\Mass": {"DLL": "usbmsc.dll"},
    "HKLM\\Drivers\\Active\\01": {"Name": "DSK1:", "Key": "Drivers\\BuiltIn\\Disk"}, "HKLM\\Drivers\\BuiltIn\\Disk": {"Dll": "disk.dll"},
    "HKCR\\CLSID\\{1}": {"": "H264 Decoder Filter"}, "HKCR\\CLSID\\{1}\\InprocServer32": {"": "DecoderFilterH264.dll"}, "HKCR\\CLSID\\{2}": {"": "Something"}}


# ---- what is on the screen: the letters themselves, by their places in the font's picture ----
font = open(os.path.join(HERE, "content", "font.bin"), "rb").read()
FW, FH, FN = struct.unpack_from("<3H", font, 4)
letter_at = {(g[2], g[3]): (chr(g[0]), g[1]) for g in (struct.unpack_from("<6H2hH", font, 12 + 18 * i) for i in range(FN)) if g[4]}


def boxes(b):
    """where each box or letter begins; between them there can be arrows of three corners"""
    i = 0
    while i <= len(b) - 132:
        if struct.unpack_from("<2f", b, i + 20) == (99, 99): i += 132; continue
        if i <= len(b) - 264: yield i
        i += 264


def letters():
    out, b = [], b"".join(Gl.quads)
    for i in range(0, len(b) - 263, 44):
        v = struct.unpack_from("<4f4B4f2f", b, i)
        if v[11] != 1: continue
        g = letter_at.get((round(v[12] * FW), round(v[13] * FH)))
        if g and v[7] > 100: e = struct.unpack_from("<2f", b, i + 5 * 44); out.append((g[0], g[1], (v[0] + e[0]) / 2, (v[1] + e[1]) / 2))
    return out[::1]


def screen(): return "".join(c for c, *_ in letters())
def sees(s): return s.replace(" ", "") in screen()
def where(s, last=False):
    l, s = letters(), s.replace(" ", ""); t = "".join(c for c, *_ in l); i = t.rfind(s) if last else t.find(s)
    if i < 0: raise SystemExit("FAIL  %r is not on the screen: %s" % (s, t[:600]))
    part = l[i:i + len(s)]; return sum(x[2] for x in part) / len(part), sum(x[3] for x in part) / len(part)


WFP = os.environ.get("WFP")                            # a file with the sublayers that other live programs hold, one a line, in hex; "*": all
def wfp_held(): return open(WFP).read().split() if WFP and os.path.exists(WFP) else []


def on_call(_uc, at, _size, _):
    global updates, last_error
    n = names[(at - STUBS) // 4]
    r = 0
    if n == "EnterCriticalSection":
        o = locks.get(arg(0))
        assert o is None or o[0] is current, "%s waits for a lock that %s holds while it sleeps" % (current.name, o[0].name)
        locks[arg(0)] = (current, (o[1] if o else 0) + 1); return
    if n == "LeaveCriticalSection":
        o = locks[arg(0)]; assert o[0] is current
        locks[arg(0)] = (current, o[1] - 1) if o[1] > 1 else None; return
    if n == "GetTickCount": r = int(now)
    elif n == "LocalAlloc": r = alloc(arg(1))
    elif n == "LocalFree": spare.setdefault(sizes.pop(arg(0)), []).append(arg(0))
    elif n == "memcpy": uc.mem_write(arg(0), bytes(uc.mem_read(arg(1), arg(2)))); return
    elif n == "Sleep": return pause("Sleep", now + max(1, arg(0)))
    elif n == "CreateEventW": r = handle(None); events[r] = bool(arg(2))
    elif n == "EventModify": events[arg(0)] = arg(1) == 3; r = 1
    elif n == "WaitForSingleObject":
        e, ms = arg(0), arg(1)
        if e in mutexes: assert mutexes[e] is None; mutexes[e] = current; uc.reg_write(R[0], 0); return

        def end():
            if events[e]: events[e] = False; return 0
            return 258
        return pause("Wait", now + ms, lambda: events[e], end)
    elif n == "InitializeCriticalSection": pass
    elif n in ("GetSystemTime", "GetLocalTime"): uc.mem_write(arg(0), struct.pack("<8H", 2026, 12, 6, 26, 9, 5, 7, 0))
    elif n == "CreateMutexW": r = handle("mutex"); mutexes[r] = None
    elif n == "ReleaseMutex": mutexes[arg(0)] = None; r = 1
    elif n == "MoveFileW":
        a, b = real(wstr(arg(0))), real(wstr(arg(1)))
        if os.path.exists(a) and not os.path.exists(b): os.rename(a, b); r = 1
    elif n == "GetLastError": r = last_error
    elif n == "GetModuleFileNameW": wput(arg(1), APP + NAME + ".exe"); r = len(APP) + len(NAME) + 4
    # files
    elif n == "CreateFileW":
        p, w, how = real(wstr(arg(0))), arg(1) & 0x40000000, arg(4)
        if Car.disk and "AAProdigy" in p: return pause("the disk", now + Car.disk, None, lambda: handle(open(p, "rb")) if os.path.exists(p) else 0xFFFFFFFF)
        if how == 3 and not os.path.exists(p): uc.reg_write(R[0], 0xFFFFFFFF); last_error = 2; return
        try: r = handle(open(p, "rb" if not w else "r+b" if how in (3, 4) and os.path.exists(p) else "w+b"))
        except OSError: r, last_error = 0xFFFFFFFF, 2
    elif n == "ReadFile": d = files[arg(0)].read(arg(2)); uc.mem_write(arg(1), d); w32(arg(3), len(d)); r = 1
    elif n == "WriteFile": files[arg(0)].write(bytes(uc.mem_read(arg(1), arg(2)))); w32(arg(3), arg(2)); r = 1
    elif n == "SetFilePointer": files[arg(0)].seek(s32(arg(1)), arg(3)); r = files[arg(0)].tell()
    elif n == "GetFileSize": files[arg(0)].flush() if files[arg(0)].writable() else 0; r = os.fstat(files[arg(0)].fileno()).st_size
    elif n == "FlushFileBuffers": files[arg(0)].flush(); r = 1
    elif n == "CloseHandle":
        f = files.pop(arg(0), None); r = 1
        if hasattr(f, "close"): f.close()
    elif n == "DeleteFileW":
        try: os.remove(real(wstr(arg(0)))); r = 1
        except OSError: pass
    elif n == "CreateDirectoryW":
        try: os.mkdir(real(wstr(arg(0)))); r = 1
        except OSError: pass
    elif n == "GetFileAttributesW" and wstr(arg(0)).startswith("\\plane\\"):
        w = wstr(arg(0)).split("\\")[2:]; Plane.at = None if w[0] == "off" else tuple(map(int, w)); r = 0xFFFFFFFF
    elif n == "GetFileAttributesW" and wstr(arg(0)).startswith("\\pic\\"): Plane.given.append((now, int(wstr(arg(0)).split("\\")[2]))); r = 0xFFFFFFFF
    elif n == "GetFileAttributesW": p = real(wstr(arg(0))); r = 0xFFFFFFFF if not os.path.exists(p) else 0x10 if os.path.isdir(p) else 0x80
    elif n == "FindFirstFileW":
        d, _, pat = wstr(arg(0)).rpartition("\\")
        d, (a, _, z) = real(d), pat.lower().partition("*")
        got = sorted((f for f in os.listdir(d) if f.lower().startswith(a) and f.lower().endswith(z)), reverse=True) if os.path.isdir(d) else []      # a stick has no order
        if not got: r = 0xFFFFFFFF
        else: find_data(arg(1), d, got[0]); r = handle([d, got[1:]])
    elif n == "FindNextFileW":
        d, rest = files[arg(0)]
        if rest: find_data(arg(1), d, rest.pop(0)); r = 1
    elif n == "FindClose": files.pop(arg(0)); r = 1
    elif n == "wsprintfW":
        f, k, out, i = wstr(arg(1)), 2, "", 0
        while i < len(f):
            if f[i] != "%": out += f[i]; i += 1; continue
            j = i + 1
            while f[j] in "0123456789": j += 1
            out += wstr(arg(k)) if f[j] == "s" else ("%" + f[i + 1:j + 1]) % arg(k); k += 1; i = j + 1
        wput(arg(0), out); r = len(out)
    elif n == "CreateThread": r = handle(None); born.append((arg(2), arg(3), arg(1), r)); w32(arg(5), 0x500 + len(all_threads) + len(born))
    elif n == "GlobalMemoryStatus": w32(arg(0), 32, 40, 512 << 20, 300 << 20, 0, 0, 1024 << 20, 900 << 20)
    elif n == "CeGenRandom": uc.mem_write(arg(1), os.urandom(arg(0))); r = 1
    # the firewall, and the network: real sockets, but only to where the program has asked leave for
    elif n == "FwpmEngineOpen0": w32(arg(4), 0x99)
    elif n == "FwpmSubLayerAdd0":                         # a sublayer of a dynamic session belongs to that session, as long as its program runs
        key = bytes(uc.mem_read(arg(1), 16)).hex()
        if key in wfp_held() or "*" in wfp_held(): r = 0x80320009
    elif n == "FwpmFilterAdd0" and (bytes(uc.mem_read(arg(1) + 56, 16)).hex() in wfp_held() or "*" in wfp_held()): r = 0x8032000C
    elif n == "FwpmFilterAdd0":
        if WFP:
            with open(WFP + ".new", "a") as out: out.write(bytes(uc.mem_read(arg(1) + 56, 16)).hex() + "\n")      # what the next program meets
        c = u32(arg(1) + 84); assert u32(arg(1) + 80) == 2 and u32(arg(1) + 24) & 8
        Net.permits.add((u32(c + 24), u32(c + 28 + 24)))
    elif n == "WSAStartup": pass
    elif n == "WSAGetLastError": r = Net.error
    elif n == "gethostbyname":
        name = cstr(arg(0)); Net.calls.append(("name", name)); assert (17, 53) in Net.permits
        if name in ("probe.test", "github.com") and not Net.cut: a = alloc(40); w32(a, 0, 0, 2 | 4 << 16, a + 16, a + 24, 0, 0x0100007F); r = a
        else: Net.error = 11001
    elif n == "socket": r = 0x700 + 4 * len(Net.calls); Net.calls.append(("socket", arg(1))); Net.socks[r] = socket.socket(socket.AF_INET, arg(1)); Net.socks[r].setblocking(arg(1) != 2)
    elif n == "setsockopt": pass
    elif n == "sendto":
        port = int.from_bytes(bytes(uc.mem_read(arg(4) + 2, 2)), "big"); r = arg(2)
        if (17, port) in Net.permits and (Net.udp_form is None or Net.udp_form in Net.registered): Net.socks[arg(0)].sendto(bytes(uc.mem_read(arg(1), arg(2))), ("127.0.0.1", port))
    elif n == "ioctlsocket": pass
    elif n == "connect":
        port = int.from_bytes(bytes(uc.mem_read(arg(1) + 2, 2)), "big"); Net.calls.append(("connect", port)); r = 0xFFFFFFFF
        if (6, port) not in Net.permits: Net.error = 10013
        else:
            if Net.tcp_form is not None and Net.tcp_form not in Net.registered: Net.error = 10013; uc.reg_write(R[0], r); return
            try: Net.socks[arg(0)].connect((HERE_ONLY, Net.ports.get(port, port))); Net.error = 10035
            except OSError: Net.error = 10061
    elif n == "select":
        rd, wr, bad, tv = arg(1), arg(2), arg(3), arg(4); a = rd or wr; s = u32(a + 4); ms = u32(tv) * 1000 + u32(tv + 4) // 1000

        def ready():
            if net_ready(s, bool(wr)): w32(a, 1); w32(bad, 0); return 1
            return 0
        return pause("select", now + max(1, ms), lambda: net_ready(s, bool(wr)), ready)
    elif n == "recv":
        try: d = Net.socks[arg(0)].recv(arg(2)); uc.mem_write(arg(1), d); r = len(d)
        except OSError: r = 0xFFFFFFFF
    elif n == "send":
        try: Net.socks[arg(0)].sendall(bytes(uc.mem_read(arg(1), arg(2)))); r = arg(2)
        except OSError: r = 0xFFFFFFFF
    elif n == "closesocket": Net.socks.pop(arg(0)).close()
    elif n == "AddVectoredExceptionHandler": crash_handler.append(arg(1)); r = 1
    elif n == "CeSetThreadPriority": r = 1
    elif n == "LoadLibraryW": name = wstr(arg(0)); r = 0 if name in missing else handle(name); last_error = 126 if not r else 0
    elif n == "GetProcAddressW": name = wstr(arg(1)); r = 0 if name in missing else stub(name)
    # the registry: read only
    elif n == "RegOpenKeyExW":
        assert arg(3) == 0x20019, "opened for more than reading"
        path = (files[arg(0)][1:] if arg(0) in files else {0x80000000: "HKCR", 0x80000002: "HKLM"}[arg(0)]) + "\\" + wstr(arg(1)); out = u32(uc.reg_read(UC_ARM_REG_SP))
        if any(k == path or k.startswith(path + "\\") for k in registry): w32(out, handle("#" + path))
        else: r = 2
    elif n == "RegEnumKeyExW":
        path = files[arg(0)][1:] + "\\"; keys = sorted({k[len(path):].split("\\")[0] for k in registry if k.startswith(path)})
        if arg(1) < len(keys): wput(arg(2), keys[arg(1)]); w32(arg(3), len(keys[arg(1)]))
        else: r = 259
    elif n == "RegQueryValueExW":
        v = registry.get(files[arg(0)][1:], {}).get(wstr(arg(1)) if arg(1) else "")
        if v is None: r = 2
        else: w32(arg(3), 1); wput(arg(4), v)
    elif n == "RegCloseKey": files.pop(arg(0))
    elif n.startswith(("RegSet", "RegCreate", "RegDelete")): raise SystemExit("the probe writes to the registry")
    elif n == "QueryPerformanceFrequency": w32(arg(0), 13000000, 0); r = 1
    elif n == "QueryPerformanceCounter": v = int(now * 13000); w32(arg(0), v & 0xFFFFFFFF, v >> 32); r = 1
    elif n == "GetVersionExW": w32(arg(0), 276, 7, 0, 2864); r = 1
    elif n == "GetSystemInfo": w32(arg(0), 5, 4096, 0, 0, 15, 4, 2577, 65536, 7 | 0x3000 << 16)
    elif n == "CeGetTotalProcessors": r = 4
    elif n == "SystemParametersInfoW": wput(arg(2), "Test"); r = 1
    elif n == "GetSystemMetrics": r = (768, 1024)[arg(0)]
    elif n == "GetDiskFreeSpaceExW": w32(arg(1), 0, 5); w32(arg(2), 0, 9); r = 1
    elif n == "DeviceIoControl":
        assert arg(1) == 0x0022200C, "more than a question: %x" % arg(1)
        d = bytearray(0x352); struct.pack_into("<HH", d, 0x42, 0x045E, 0x02EA); d[0x48] = 0xFF; d[0x4C] = 3; d[0x252:0x260] = "SECRET1".encode("utf-16le")
        uc.mem_write(arg(4), bytes(d)); r = 1
    elif n == "BthGetHardwareStatus": w32(arg(0), 2)
    elif n == "BthReadLocalVersion": uc.mem_write(arg(2), bytes([4])); uc.mem_write(u32(uc.reg_read(UC_ARM_REG_SP)), struct.pack("<H", 10))
    elif n in ("IcmpCreateFile",): r = handle("icmp")
    elif n == "IcmpSendEcho":
        if Net.phone: w32(u32(uc.reg_read(UC_ARM_REG_SP) + 4), int.from_bytes(socket.inet_aton(Net.phone), "little"), 11013); r = 1
    elif n == "IcmpCloseHandle": files.pop(arg(0)); r = 1
    elif n == "GetAdaptersInfo": r = 232
    # Qt
    elif n == "?fromWCharArray@QString@@SA?AV1@PBGH@Z": t = wstr(arg(1), arg(2)); a = alloc(2 * len(t) + 2); wput(a, t); w32(arg(0), a); r = arg(0)
    elif n.startswith("?utf16@"): r = u32(arg(0))
    elif n.startswith("?fromLocalFile"): w32(arg(0), u32(arg(1))); r = arg(0)
    elif n.startswith("?setSource"): props["source"] = wstr(u32(arg(1)))
    elif n == "??0QVariant@@QAA@H@Z": w32(arg(0), 1, arg(1)); r = arg(0)
    elif n == "??0QVariant@@QAA@ABVQString@@@Z": s = alloc(4); w32(s, u32(arg(1))); w32(arg(0), 2, s); r = arg(0)
    elif n.startswith("?setProperty"): props[cstr(arg(1))] = variant(arg(2)); r = 1
    elif n.startswith("?rootObject"): r = 0 if STORY == "no_qml" else 0x7000F000
    elif n.startswith("?type@QEvent"): r = u32(arg(0))
    elif n.startswith("?installEventFilter@QObject"): links["events"] = arg(1)
    elif n == "?quit@QCoreApplication@@SAXXZ": Car.quit = True
    elif n == "?Initialize@QVICIFBuiltInDIM@@QAAXXZ": pass
    elif n.startswith("?RequestSetNowPlayingInfo@QVICIFBuiltInDIM"):
        props.setdefault("dim", []).append([bytes(uc.mem_read(u32(arg(j)), u32(arg(j) + 4))).rstrip(b"\0").decode() for j in range(1, 5)]); r = 1
    elif n.startswith("?key@QKeyEvent"): r = u32(arg(0) + 4)
    elif n.startswith("?isAutoRepeat@QKeyEvent"): r = u32(arg(0) + 8)
    elif n.startswith("?connect@"): links[cstr(arg(2))[1:]] = (arg(3), cstr(arg(4))[1:], arg(5)); w32(arg(0), 1); r = arg(0)
    elif n.startswith("?startTimer"): timers[len(timers) + 1] = [arg(1), now + arg(1), arg(0)]; r = len(timers)
    elif n.startswith("?killTimer"): timers[arg(1)][1] = NEVER
    elif n.startswith("?timerId"): r = u32(arg(0))
    elif n.startswith("?update@"): updates += 1
    elif n.startswith("?exec@"): return pause("exec", NEVER)
    elif n == "?getWidgetAttribute@QIVIBuiltInSystemUI@@QBA?AUSystemUI_LayoutInfo@@XZ": w32(arg(1), *layout); r = arg(1)
    elif n.startswith("?requestFullScreenView"): full_asked.append(now)
    elif n.startswith("?requestGetStartUp"): w32(arg(1), 0, CATEGORY, 0, 0); r = arg(1)
    elif n.startswith("?registerApp"): tiles.append(wstr(u32(arg(1))))
    # OpenGL ES
    elif n.startswith("gl"):
        Gl.calls[n] = Gl.calls.get(n, 0) + 1
        if n in ("glGetShaderiv", "glGetProgramiv"): w32(arg(2), 1)
        elif n == "glGetString": r = alloc(64); uc.mem_write(r, {0x1F00: b"Test GPU", 0x1F01: b"SGX", 0x1F02: b"ES 2.0", 0x8B8C: b"1.00", 0x1F03: b"GL_X GL_Y"}[arg(0)])
        elif n == "glDeleteTextures": pass
        elif n == "glGetIntegerv": w32(arg(1), 7)
        elif n == "glGetVertexAttribiv": w32(arg(2), 0)
        elif n in ("glCreateShader", "glCreateProgram"): r = Gl.calls[n]
        elif n == "glGetUniformLocation": r = {"y": 1, "c": 2, "s": 3}[cstr(arg(1))]
        elif n in ("glEnable", "glDisable") and arg(0) == 0x0BE2: Gl.blend = n == "glEnable"
        elif n == "glBlendFuncSeparate": Gl.mix = tuple(arg(i) for i in range(4))
        elif n == "glGenTextures": w32(arg(1), *range(Gl.textures + 1, Gl.textures + 1 + arg(0))); Gl.textures += arg(0)
        elif n == "glActiveTexture": Gl.unit = arg(0) - 0x84C0
        elif n == "glBindTexture": Gl.bound[Gl.unit] = arg(1)
        elif n in ("glTexImage2D", "glTexSubImage2D"):
            w, h = (arg(3), arg(4)) if n == "glTexImage2D" else (arg(4), arg(5)); Gl.tex[Gl.bound.get(Gl.unit, 0)] = (w, h, arg(6), arg(8))
        elif n == "glVertexAttribPointer" and arg(0) == 0: Gl.corners = arg(5)
        elif n == "glDrawArrays": Gl.shapes += arg(2); Gl.quads.append(bytes(uc.mem_read(Gl.corners + 44 * arg(1), 44 * arg(2))))
    # sound: played at the speed of the clock
    elif n == "waveOutOpen":
        tag, ch, rate = struct.unpack("<HHI", uc.mem_read(arg(2), 8))
        if arg(5) == 1: r = 0 if (tag in (1, 0xFFFE) and ch in Car.channels) or (tag == 0x92 and Car.ac3) else 32      # WAVE_FORMAT_QUERY
        elif Car.refuse == "all" or ch > 2 and (Car.refuse or ch not in Car.channels): r = 32
        else: w32(arg(0), 77); Car.rate, Car.end = (ch, rate), now; Car.formats.append((tag, ch, rate))
    elif n == "waveOutGetDevCaps": uc.mem_write(arg(1), struct.pack("<HHI64sIHHI", 1, 1, 1, "Test output".encode("utf-16le"), 0xFFF, 2, 0, 0)); r = 0
    elif n in ("waveOutPrepareHeader", "waveOutUnprepareHeader"): pass
    elif n == "waveOutReset": wave_done.clear(); Car.end = now
    elif n == "waveOutWrite":
        a, length = u32(arg(1)), u32(arg(1) + 4); begin = max(Car.end, now); Car.end = begin + length / 2 / Car.rate[0] / Car.rate[1] * 1000
        Car.writes.append((begin, bytes(uc.mem_read(a, length)))); wave_done.append((-(-Car.end // 20) * 20 if Car.pairs else Car.end, arg(1)))      # pairs: two buffers are done at once
    elif n == "waveOutClose": Car.log.append(("close", now))
    # QtVictoriaIF
    elif n.startswith("?GetInstance@QVICIF"): r = 0x7000F100
    elif "@QVICIFStreamCore@@" in n and not n.startswith("?GetInstance"):
        assert current is gui, "the network framework is called on another thread than the window's"
        if n.startswith("?SetOn"): assert not Net.cb; Net.cb = arg(1); r = 1
        elif n.startswith("?SetOff"): Net.cb = 0; Net.registered = ""; r = 1
        elif n.startswith("?RequestStreamConnection"): Net.calls.append(("register", bytes(uc.mem_read(u32(arg(1)), u32(arg(1) + 4))).decode())); Net.registered = Net.calls[-1][1]; r = 1
        else:
            Net.calls.append(("control", arg(1))); r = 1
            if arg(1): Net.registered = ""
            if arg(1) == 0: later(u32(u32(Net.cb) + 8), Net.cb, 0, 0, 0)
    elif n.startswith("?SetOnEventCallback"): Car.listener = arg(1); r = 1
    elif n.startswith("?AddEventCallback@QVICIFHUInfo"): Car.hu = arg(1); r = 1
    elif n.startswith("?RequestAudioOutputE"):               # it asks the listener, on the same thread, before it returns
        uc.reg_write(R[0], Car.listener); uc.reg_write(R[1], int(Car.sound_free)); uc.reg_write(UC_ARM_REG_PC, u32(u32(Car.listener) + 16)); return
    elif n.startswith("?GetWaveDeviceId"): w32(arg(2), 5); r = 1
    elif n.startswith("?ReportStoppedOut"): Car.told += 1; r = 1
    elif n.startswith("?ReleaseAudioOutputE"): r = 1
    elif n.startswith(("?RequestSetMuteStatus", "?SetOff")): r = 1
    elif n.startswith("??0"): r = arg(0)
    uc.reg_write(R[0], r & 0xFFFFFFFF)


uc.hook_add(UC_HOOK_CODE, on_call, begin=STUBS, end=STUBS + 0xEFFF)


# ---- Qt's side of the signals: the slot is found by name in the program's hand-written meta-object, as Qt does it ----
def slot_id(receiver, name):
    meta = call(u32(u32(receiver)), receiver)
    strings, data = u32(meta + 4), u32(meta + 8)
    text = lambda i: bytes(uc.mem_read(strings + 16 * i + i32(strings + 16 * i + 12), i32(strings + 16 * i + 4))).decode()
    count, at = u32(data + 16), u32(data + 20)
    for i in range(count):
        if text(u32(data + 4 * (at + 5 * i))) + "()" == name: return i, u32(meta + 12)
    raise SystemExit("no slot " + name)


ids = {}


def emit(signal, *values):
    receiver, slot, _how = links[signal]
    if signal not in ids: ids[signal] = slot_id(receiver, slot)
    a = SCRATCH
    w32(a, 0, *[a + 64 + 4 * i for i in range(len(values))])
    if values: w32(a + 64, *values)
    call(ids[signal][1], receiver, 0, ids[signal][0], a)


def advance(ms):
    """lets the unit run for this long; the screen takes a frame 60 times a second"""
    global now, updates, next_frame
    end = now + ms
    while True:
        if Car.quit is True:                           # exec returns, and main goes on
            Car.quit = 1; gui.wake, gui.on, gui.then = now, None, lambda: 0; threads.append(gui)
        if Car.exited is not None: now = end; return    # the program has ended: all its threads with it
        while pending: threads.append(Thread(*pending.pop(0), "callback"))
        while born:
            fn, a, reserve, h = born.pop(0)
            t = Thread(fn, (a,), "thread %d" % len(all_threads), reserve); t.handle = h; threads.append(t); all_threads.append(t)
        for x in [x for x in wave_done if x[0] <= now]: wave_done.remove(x); w32(x[1] + 16, u32(x[1] + 16) | 1)
        ran = False
        for t in list(threads):
            if t.wake <= now or (t.on and t.on()):
                then, t.on, t.then = t.then, None, None
                if run(t, then() if then else None) == "ended" and t is gui: Car.exited = now; threads.clear(); timers.clear(); born.clear(); return
                ran = True
        for i, t in list(timers.items()):
            if t[1] <= now: t[1] = now + t[0]; w32(SCRATCH + 128, i); call(u32(u32(t[2]) + 4 * TIMER_EVENT), t[2], SCRATCH + 128)
        if updates and now >= next_frame: updates = 0; next_frame = now + 1000 / 60; Gl.shapes = 0; Gl.quads = []; emit("afterRendering()"); emit("frameSwapped()")
        watch_plane()
        if ran and any(t.wake <= now or (t.on and t.on()) for t in threads) or born or pending: continue
        if now >= end: return
        soon = [end] + [t.wake for t in threads if t.wake > now] + [t[1] for t in timers.values() if t[1] > now] + [x[0] for x in wave_done] + ([next_frame] if updates else [])
        now = max(now + .01, min(soon) if not Net.waits else min(min(soon), now + 2)); Net.waits = False


def until(what, ms=20000):
    end = now + ms
    while now < end:
        if what(): return True
        advance(50)
    return bool(what())


def place(state):
    global layout
    layout = {2: (0, 0, 0, 0, 0, 0, 2), 3: (8, 320, 748, 576, 8, 499, 3), 4: (10, 56, 748, 856, 10, 56, 4)}[state]
    emit("notifyWillSetWidgetState()"); advance(100); emit("notifyDidSetWidgetState()"); advance(100)


# ---- the phone, the car and what the stories ask of them ----
def finger(kind, x, y, n=0): emit("finger(int,int,int,int)", kind, n, x, y)
def tap(x, y, ms=80): finger(0, x, y); advance(ms); finger(1, x, y); advance(40)
def tap_on(s): tap(*map(int, where(s)))
def car_button(code, kinds=(6, 7), repeated=0):
    """a button of the car, as the unit's Qt gives it to the window: 6 down, 7 up. What the app answers: 1, it was for us"""
    shell, r = links["events"], 0
    for kind in kinds: w32(SCRATCH + 192, kind, code, repeated); r = call(u32(u32(shell) + 4 * EVENT_FILTER), shell, 0, SCRATCH + 192) & 0xFF
    advance(40); return r


PLAY, PREV, NEXT = 0x01000086, 0x01000082, 0x01000083


def tell_car(who, slot, *a): call(u32(u32(who) + 4 * slot), who, *a)
def moves(on=1): tell_car(Car.hu, 2, 3 * on, on)


def the_log():
    d = os.path.join(DATA, "logs")
    return "".join(open(os.path.join(d, f), encoding="latin-1", newline="").read() for f in sorted(os.listdir(d)) if f.endswith(".log"))


EVENT_FILTER, TIMER_EVENT, SCRATCH, all_threads, fails = 5, 6, alloc(256), [], []


def check(what, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok else "  -> %s" % (detail,)))
    if not ok: fails.append(what)


def results(): return the_log().encode("latin-1").decode("utf-8", "replace").splitlines()
def logged(what): return any(what in l for l in results())
def flag(name, on=True):
    p = os.path.join(UNIT, "UH1", name); os.makedirs(os.path.dirname(p), exist_ok=True)
    if on: open(p, "w").close()
    elif os.path.exists(p): os.remove(p)
def data(name): 
    p = os.path.join(DATA, name)
    return open(p, "rb").read() if os.path.exists(p) else None
def keep(name, t): open(os.path.join(DATA, name), "wb").write(t)


def start(state=4, tested=True):
    """the app is opened. tested: the car has tested itself before"""
    global layout, gui
    if tested and data("selftest.txt") is None: keep("selftest.txt", b"1 1 31 44\n")
    layout = {3: (8, 320, 748, 576, 8, 499, 3), 4: (10, 56, 748, 856, 10, 56, 4)}[state]
    cmd = alloc(256); wput(cmd, '0x00000004 %s "" "" 0:3:1:0:0x0a:2' % ID)
    gui = Thread(base + entry, (1, 0, cmd), "GUI"); all_threads.append(gui)
    check("start-up reaches the event loop", run(gui) == "exec" and props["source"].endswith("\\app\\qml\\main.qml"))
    advance(1000)
    if Car.stands: tell_car(Car.hu, 2, 0, 0)


class Phone:
    """a phone app that lets the car in. ready: what it says to HELLO; None: nothing"""
    def __init__(self, ready=True, old=False):
        l = socket.socket(); l.bind((HERE_ONLY, 0)); l.listen(4); Net.ports = {PORT: l.getsockname()[1]}; Net.phone = "10.0.0.1"
        self.got, self.conns, self.ready, self.mute, self.number, self.ended = [], [], ready, False, 0, set()
        self.l = l
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try: c, _ = self.l.accept()
            except OSError: return                             # a story has closed the listener
            c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); self.conns.append(c)      # as the phone app does: or a message can wait for an ACK
            threading.Thread(target=self.read, args=(c,), daemon=True).start()

    def read(self, c):
        f = c.makefile("rb")
        while True:
            try: h = f.read(8)
            except OSError: h = b""
            if len(h) < 8: self.ended.add(c); return
            t, _, _, n = struct.unpack(">BBHI", h); p = f.read(n); self.got.append((t, p))
            if t == 1 and self.ready: self.say(16, struct.pack(">BB6H", 1, 0, 0, 0, 0, 0, 0, 0))
            if t == 5 and not self.mute: self.say(19, p)

    def say(self, t, p=b"", flags=0):
        try: self.conns[-1].sendall(struct.pack(">BBHI", t, flags, 0, len(p)) + p)
        except OSError: pass

    def of(self, t): return [p for k, p in self.got if k == t]
    def wait(self, what, ms=15000): return until(lambda: what() or time.sleep(.002), ms)
    def settle(self, ms=200):
        for _ in range(ms // 50): time.sleep(.004); advance(50)
    def settings(self, **kw): self.say(40, "".join("%s=%s\n" % kv for kv in kw.items()).encode()); self.settle()
    def state(self, code, text=""): self.say(43, bytes([code]) + text.encode()); self.settle()
    def stream(self, w, h, frames=12):
        self.say(16, struct.pack(">BB6H", 1, 60, w, h, 0, w, 0, h)); self.number = 0; self.settle(150)
        if w: self.frames(frames)
    def frames(self, n):
        for _ in range(n):
            self.number += 1; key = self.number == 1
            if key: self.say(17, b"\0\0\0\1\x67\x42\0\x1f" + b"\0\0\0\1\x68\xce\x3c\x80")
            self.say(18, struct.pack(">II", self.number, self.number * 33) + b"\0\0\0\1" + (b"\x65" if key else b"\x41") + b"\x88" * 200, int(key))
            time.sleep(.003); advance(33)
    def caps(self): c = self.of(32); return dict(l.split("=", 1) for l in c[-1].decode().splitlines()) if c else {}
    def report(self): r = self.of(33); return dict(l.split("=", 1) for l in r[-1].decode().splitlines()) if r else {}
    def touches(self): return [struct.unpack(">BBHH", p) for p in self.of(34)]
    def connected(self): return self.wait(lambda: self.of(1))

    def audio(self, ms, amps=(6000, 6000), step=True):
        """this much sound, 10 ms in each message, as fast as it is heard; amps: one value for each channel, as a square wave of 500 Hz"""
        for _ in range(ms // 10):
            one = array.array("h", [v if (i // 48) & 1 else -v for i in range(480) for v in amps]).tobytes()
            self.say(42, struct.pack(">IBBH", 0, len(amps), 0, 480) + one)
            if step: time.sleep(.002); advance(10)


class Film:
    """a film of the phone on one clock: a picture each 33 ms, and 10 ms of sound in each AUDIO, whose samples say which 10 ms they are. A hole: nothing
    goes out, and then all that has waited at once, as TCP does it"""
    def __init__(self, p, at=0, sound=True):
        self.p, self.t, self.sound, self.queue, self.times, self.number, self.key = p, at, sound, [], {}, at // 10, True
        self.at, self.sent, self.begin = at, None, None

    def play(self, ms, hole=0, each=None):
        """ms of the film, of which the first `hole` ms do not go out. The phone makes it at the speed of the clock, also while a story does something
        else: what it made meanwhile goes out with the next"""
        if self.begin is None: self.begin = now
        for step in range(ms // 10):
            while self.t - self.at <= now - self.begin:
                t = self.t
                if self.sound:
                    v = 2000 + (t // 10 % 7000) * 4
                    self.queue.append((42, struct.pack(">IBBH", t, 2, 0, 480) + array.array("h", [v] * 960).tobytes(), 0))
                if t % 100 in (0, 30, 70):
                    self.number += 1; self.times[self.number] = t
                    if self.key: self.queue.append((17, b"\0\0\0\1\x67\x42\0\x1f" + b"\0\0\0\1\x68\xce\x3c\x80", 0))
                    self.queue.append((18, struct.pack(">II", self.number, t) + b"\0\0\0\1" + (b"\x65" if self.key else b"\x41") + b"\x88" * 200, int(self.key)))
                    self.key = False
                self.t += 10
            if step * 10 >= hole:
                if self.sent is None: self.sent = now
                for m in self.queue: self.p.say(*m)
                self.queue.clear()
            time.sleep(.001); advance(10)
            if each: each()


def blocks(since=0):
    """which 10 ms of the film's sound were heard, and when each began: {time of the film: tick}"""
    out = {}
    for t, d in Car.writes:
        a, i = array.array("h", d)[::2], 0
        while i < len(a):
            j = i
            while j < len(a) and a[j] == a[i]: j += 1
            if t >= since and a[i] >= 2000 and (a[i] - 2000) % 4 == 0 and j - i >= 100: out.setdefault((a[i] - 2000) // 4 * 10, t + i / 48)
            i = j
    return out


def apart(film, since=0, until_=NEVER):
    """ms from each picture's sound to the picture (20 ms after the decoder got it): [(tick, ms)]; more than 0: the picture is late"""
    heard = blocks()
    return [(g, g + 20 - (heard[t // 10 * 10] + t % 10)) for g, k in Plane.given if since <= g < until_ and k in film.times for t in [film.times[k]] if t // 10 * 10 in heard]


def smooth(times, most): return max((b - a for a, b in zip(times, times[1:])), default=NEVER) <= most
def both(d): return "%d to %d ms (%d pictures)" % (min(x for _, x in d), max(x for _, x in d), len(d)) if d else "none"


def film_up(buffer=1500, **settings):
    p = joined(0, **dict(film_buffer=buffer, **settings)); p.say(16, struct.pack(">BB6H", 1, 30, 896, 1024, 0, 896, 0, 1024)); p.settle(200)
    return p


def story_film():
    """film mode: holes of 0.3, 0.6 and 1.0 s are neither heard nor seen, and picture and sound stay together"""
    p = film_up(); f = Film(p); f.play(1400)
    check("nothing is heard or shown while the buffer fills", not blocks() and not Plane.given, (len(blocks()), Plane.given[:3]))
    f.play(1600); first = min(blocks().values(), default=NEVER)
    check("it starts when 1500 ms wait", 1450 <= first - f.sent <= 1900, first - f.sent)
    for ms in (300, 600, 1000): f.play(ms + 2000, hole=ms)
    f.play(1000); h = blocks(); t = sorted(h)
    check("each 10 ms of the sound is heard, in order", t == list(range(0, t[-1] + 10, 10)) and t[-1] > 7000, (len(t), t[-1], sorted(set(range(0, t[-1], 10)) - set(t))[:8]))
    check("no hole is heard", smooth([h[k] for k in t], 11.5), max(h[b] - h[a] for a, b in zip(t, t[1:])))
    g = [w for w, _ in Plane.given]; check("no hole is seen", smooth(g, 55), max(b - a for a, b in zip(g, g[1:])))
    check("no gap is counted", all(b"sound_gaps=0" in r for r in p.of(33)), [r for r in p.of(33) if b"sound_gaps=0" not in r])
    d = apart(f); early, late = [x for x in d if x[0] < first + 1000], [x for x in d if x[0] > g[-1] - 1000]
    print("      picture against sound: at the start %s, at the end %s" % (both(early), both(late)))
    check("picture and sound are together, at the start and at the end", early and late and all(abs(x) <= 40 for _, x in d), both(d))
    check("and do not move apart", abs(sum(x for _, x in late) / len(late) - sum(x for _, x in early) / len(early)) <= 20, (both(early), both(late)))
    r = p.report(); check("REPORT: the buffer is what waits", r.get("sound") == "on" and r.get("picture") == "on" and 1200 <= int(r.get("sound_wait", 0)) <= 1800, r)


def story_film_flush():
    """FLUSH: what was not shown is dropped, and the buffer fills again; a pause; a hole longer than the buffer"""
    p = film_up(1000); f = Film(p); f.play(3000); n = len(p.of(4))
    t = now; p.say(45); f = Film(p, 20000); f.play(900)
    old = [k for k in blocks(t + 60) if k < 20000]; check("FLUSH: nothing of before is heard", not old, old[:5])
    check("and nothing of the new before the buffer is full", not [k for k in blocks() if k >= 20000] and not [w for w, _ in Plane.given if w > t + 40], [w - t for w, _ in Plane.given if w > t][:5])
    f.play(2000); d = apart(f, t); check("then the new one, together", d and min(k for k in blocks() if k >= 20000) == 20000 and all(abs(x) <= 40 for _, x in d), both(d))
    p.say(45); t = now; p.state(2); p.settle(12000)
    check("a pause: silent, no new picture, no key is asked for, nothing fails", not blocks(t + 80) and not [w for w, _ in Plane.given if w > t + 40] and len(p.of(4)) == n and not p.of(35) and len(p.of(1)) == 1 and shown() == (10, 56, 748, 852), (len(p.of(4)) - n, p.of(35), shown()))
    f = Film(p, 30000); f.play(2000); check("and on again", len(blocks(t + 60)) > 50, len(blocks(t + 60)))
    t = now; f.play(2500, hole=1900); h = sorted(blocks(t).values()); gap = max((b - a for a, b in zip(h, h[1:])), default=0)
    check("a hole longer than the buffer is heard once", gap > 300 and sum(b - a > 100 for a, b in zip(h, h[1:])) == 1, (gap, len(h)))
    f.play(2500); d = apart(f, now - 1500); check("then together again", d and all(abs(x) <= 40 for _, x in d), both(d))
    k = sorted(k for k in blocks(t)); check("and nothing was lost", k == list(range(k[0], k[-1] + 10, 10)), sorted(set(range(k[0], k[-1], 10)) - set(k))[:8])


def story_film_moving():
    """a film while the car moves: with sound_moving the sound goes on without a break; with driving the picture too; the camera"""
    p = film_up(1000, sound_moving=1); f = Film(p); f.play(3000); n = len(p.of(8)); t = now; moves(); f.play(300)
    check("the car moves: the picture away, STOP", shown() is None and len(p.of(8)) == n + 1, (shown(), len(p.of(8)) - n))
    m = len(Plane.given); f.play(3000); h = blocks(); k = sorted(h)
    check("the sound goes on without a break", k == list(range(0, k[-1] + 10, 10)) and smooth([h[x] for x in k], 11.5) and k[-1] > 4500, (len(k), k[-1]))
    check("and no picture goes into the decoder", len(Plane.given) == m, len(Plane.given) - m)
    n = len(p.of(7)); moves(0); f.key = True; f.play(3000); d = apart(f, now - 1000)
    check("stopped: START, the picture again, together with the sound", len(p.of(7)) > n and shown() and d and all(abs(x) <= 40 for _, x in d), (len(p.of(7)) - n, both(d)))
    p.settings(sound_moving=0, driving=1); n = len(p.of(8)); t = now; moves(); f.play(2000); h = blocks(t); d = apart(f, t)
    check("driving=1: both go on", len(p.of(8)) == n and len(h) > 150 and d and all(abs(x) <= 40 for _, x in d) and shown(), (len(h), both(d)))
    t = now; flag("held"); f.play(1500); check("the camera: the sound goes on, REPORT says covered", len(blocks(t)) > 120 and p.report().get("picture") == "covered", (len(blocks(t)), p.report()))
    flag("held", False); f.play(1500); d = apart(f, now - 1000); check("after it, together", d and all(abs(x) <= 40 for _, x in d), both(d))
    p.settings(driving=0); t = now; f.play(2000); check("both off: the car moves, nothing is heard or shown", not blocks(t + 500) and shown() is None, (len(blocks(t + 500)), shown()))
    moves(0); f.key = True; t = now; f.play(3000); d = apart(f, now - 1000); check("and both come back, together", blocks(t) and d and all(abs(x) <= 40 for _, x in d), (len(blocks(t)), both(d)))


def story_film_no_sound():
    """another source keeps the sound, or the film has none: the pictures play by the car's clock"""
    for sound in (True, False):
        Car.sound_free = not sound
        p = film_up(1000) if sound else p
        if not sound: p.say(45); p.settle()
        f = Film(p, 0 if sound else 20000, sound); t = now; f.play(5000, hole=0); f.play(1600, hole=600)
        g = [(w, f.times[k]) for w, k in Plane.given if w > t and k in f.times]; off = [w - x for w, x in g]
        check(("sound refused" if sound else "no sound in the film") + ": the pictures play, each at its time", len(g) > 100 and max(off) - min(off) <= 40 and 900 <= g[0][0] - t <= 3000 and not blocks(), (len(g), max(off, default=0) - min(off, default=0), t, g[:2]))


class Game(Film):
    """a game stream of the phone: `fps` pictures a second and 10 ms of sound in each AUDIO, on one clock. `jitter`: five times a second a message waits so long
    (and, as TCP does it, all behind it)"""
    def __init__(self, p, fps, jitter=0):
        Film.__init__(self, p); self.fps, self.jitter, self.k, self.due = fps, jitter, 0, 0

    def hole(self, ms):
        """the link is silent for ms, and then all that waited comes at once"""
        self.due = now + ms; self.play(ms)

    def play(self, ms):
        if self.begin is None: self.begin = now
        for _ in range(ms // 10):
            while self.t <= now - self.begin:
                t = self.t
                v = 2000 + (t // 10 % 7000) * 4
                self.queue.append((42, struct.pack(">IBBH", t, 2, 0, 480) + array.array("h", [v] * 960).tobytes(), 0))
                while self.k * 1000 // self.fps < t + 10:
                    self.number += 1; self.times[self.number] = self.k * 1000 // self.fps
                    if self.key: self.queue.append((17, b"\0\0\0\1\x67\x42\0\x1f" + b"\0\0\0\1\x68\xce\x3c\x80", 0))
                    self.queue.append((18, struct.pack(">II", self.number, self.times[self.number]) + b"\0\0\0\1" + (b"\x65" if self.key else b"\x41") + b"\x88" * 200, int(self.key)))
                    self.key = False; self.k += 1
                self.t += 10
                if self.jitter and t % 200 == 0: self.due = max(self.due, now + self.jitter)
            if now >= self.due:
                for m in self.queue: self.p.say(*m)
                self.queue.clear()
            time.sleep(.001); advance(10)


def sound_of(game, since, until_):
    """the sound of a game between two ticks: (the longest silence, ms from the phone's clock to the ear: median and most)"""
    h = sorted((w, t) for t, w in blocks().items() if since <= w < until_)
    silent = max((b[0] - a[0] - 10 for a, b in zip(h, h[1:])), default=NEVER)
    late = sorted(w - game.begin - t for w, t in h)
    return (round(silent), round(late[len(late) // 2]), round(late[-1])) if len(late) > 1 else "no sound"


def seen_of(game, since, until_):
    """(pictures, the longest ms between two, ms from the phone's clock to the decoder: median and most)"""
    g = [(w, game.times[k]) for w, k in Plane.given if since <= w < until_ and k in game.times]
    late = sorted(w - game.begin - t for w, t in g)
    return (len(g), round(max(b[0] - a[0] for a, b in zip(g, g[1:]))), round(late[len(late) // 2]), round(late[-1])) if len(late) > 1 else "no pictures"


def refills(): return the_log().count("[film] the buffer is empty")


def story_game_film():
    """"even pictures" for a game: film_buffer 50, switched on and off while the stream runs, at 60 and (game_film_30) at 30 pictures a second, with a
    message five times a second that is 30 ms late"""
    fps = 30 if STORY.endswith("_30") else 60
    p = joined(touch=1); g = Game(p, fps, 30); marks = []
    for on in (0, 50, 0, 50):
        p.say(40, ("film_buffer=%d\n" % on).encode()); t, r = now, refills(); g.play(5000)
        marks.append((on, t, now, refills() - r))
    for on, a, b, r in marks:
        s, v = sound_of(g, a + 1000, b), seen_of(g, a + 1000, b)
        print("      buffer %2d: sound (longest silence, late, latest) %s; pictures (number, apart, late, latest) %s; refills %d" % (on, s, v, r))
        heard_ = s != "no sound" and s[0] <= 11
        check("film_buffer %d: the sound goes on, soon" % on, heard_ and s[2] <= 120, s)
        check("film_buffer %d: each picture, even, soon" % on, v != "no pictures" and v[0] >= 4 * fps - 4 and v[1] <= 1000 // fps + (30 if on else 50) and v[3] <= 110, v)
        check("film_buffer %d: it does not fill again and again" % on, r == 0, r)
    h = sorted(blocks().values())
    gaps = [max((b - a - 10 for a, b in zip(h, h[1:]) if t - 100 <= a < t + 900), default=NEVER) for _, t, _, _ in marks[1:]]
    check("at each switch the sound waits no longer than the buffer (and one step)", all(x <= 60 for x in gaps), gaps)
    n = len(p.touches()); tap(300, 400); p.settle(100); check("a finger reaches the phone", len(p.touches()) >= n + 2, p.touches()[n:])
    g.hole(300); g.play(5000)
    s, v = sound_of(g, now - 2000, now), seen_of(g, now - 2000, now)
    print("      2 s after a silence of 300 ms: sound %s; pictures %s" % (s, v))
    check("after a silence of the link the delay does not stay", s != "no sound" and s[2] <= 150 and v != "no pictures" and v[3] <= 150, (s, v))


def joined(w=896, h=1024, tested=True, **settings):
    """the app is open, the phone is there, and a picture is on the screen"""
    p = Phone(); start(tested=tested); check("the car has connected", p.connected(), p.got); p.settle(300)
    if settings: p.settings(**settings)
    if w: p.stream(w, h); check("the picture is up", p.wait(lambda: shown() is not None, 4000), (opens(), screen()))
    return p


def opens(): return [l.split("[fake] ")[1].strip() for l in results() if "[fake] open" in l]
def shown(): advance(230); return plane_up()
def heard(since): return [array.array("h", d) for t, d in Car.writes if t >= since]
def peaks(since): return [max(map(abs, a)) for a in heard(since)]
def loud(p, v=6000): return len(p) > 0 and sum(x == v for x in p) > .8 * len(p)
def asked(): return the_log().count("asked the car for its sound")


def story_hello():
    """the car finds the phone by itself and says what it is; the token stays"""
    keep("car.id", bytes(range(16))); p = Phone(); start(); check("it connects without a touch", p.connected(), p.got)
    h = p.of(1)[0]
    check("HELLO: version 1, the place, 60 a second, picture, sound and display", h[:6] == b"IHUC\0\1" and struct.unpack(">2HBB", h[6:12]) == (748, 856, 60, 197 if FILMS else 69), h[:12])
    check("the token of before", h[12:28] == bytes(range(16)), h[12:28])
    p.conns[-1].shutdown(2); check("broken: it comes again by itself", p.wait(lambda: len(p.of(1)) > 1), len(p.of(1))); check("with the same token", p.of(1)[-1][12:28] == bytes(range(16)))
    check("no address in the log", "10.0.0" not in the_log(), the_log()[-600:])


def story_states():
    """the one page: the state in words"""
    Net.phone = None; start(); check("no phone", sees("No phone found") and sees("Connect a USB cable") and sees("tethering") and sees("Version " + VERSION) and sees(NAME), screen())
    check("no button, no list, no settings", not sees("Settings") and not sees("Computer") and not sees("Menu"), screen()); tap(384, 800); tap(100, 100); advance(500); check("a finger on it does nothing", sees("No phone found"), screen())
    Net.phone = "10.0.0.1"; Net.ports = {PORT: 1}; check("the app does not answer", until(lambda: sees("Phone does not answer") and sees("on the phone."), 30000), screen())
    p = Phone(ready=False); p.connected(); p.say(20, b"ask"); p.settle(); check("the phone asks its owner", sees("Allow the car on the phone"), screen())
    p.settle(3000); check("and the car waits", len(p.of(1)) == 1 and sees("Allow the car"), screen())
    p.say(16, struct.pack(">BB6H", 1, 0, 0, 0, 0, 0, 0, 0)); p.settle(); check("connected, no stream", sees("Connected to the phone") and sees(ASK), screen())
    check("CAPS after the first READY", p.caps().get("app") == VERSION and p.caps().get("place") == "748x856" and p.caps().get("sizes", "").startswith("896x1024,") and p.caps().get("shown") == "896x1024:31,748x856:44", p.caps())
    n = len(p.of(32)); p.settle(2000); check("and not again while nothing changes", len(p.of(32)) == n, p.of(32))
    p.state(1); check("it connects to the computer", sees("Phone is connecting to the PC"), screen())
    p.state(3, "The PC sleeps. Wake it."); check("an error of the phone, in its words", sees("Error on the phone") and sees("The PC sleeps. Wake it."), screen())
    check("which are in no log", "Obud" not in the_log().encode("latin-1").decode("utf-8", "replace"), "")
    p.state(2); check("the picture is on its way", sees("Picture is starting"), screen())
    p.state(0); check("REPORT once a second", p.wait(lambda: len(p.of(33)) >= 3) and p.report().get("picture") == "off" and p.report().get("sound") == "idle" and p.report().get("car") == "parked", p.report())
    check("PING with it", p.of(5))
    p.say(22, "Another car is connected.".encode()); p.settle(); check("refused, in the phone's words", sees("Phone refused") and sees("Another car is connected."), screen())
    check("and it tries again", p.wait(lambda: len(p.of(1)) > 1, 20000), len(p.of(1)))


def story_picture():
    """the phone's picture: from edge to edge, the numbers go to the phone, the stream ends and another begins"""
    p = joined(0); p.stream(896, 1024); check("START", p.wait(lambda: p.of(7)), [t for t, _ in p.got]); check("from edge to edge, and nothing beside it", shown() == (10, 56, 748, 852) and opens()[-1] == "open 896x1024 0 896 as 748x852", (opens(), shown()))
    check("each picture is answered for", p.of(3)); p.frames(90); r = p.report()
    check("REPORT", r.get("picture") == "on" and 25 <= int(r.get("shown", 0)) <= 32 and 25 <= int(r.get("came", 0)) <= 32 and r.get("skipped") == "0" and int(r.get("decoder", -1)) >= 15 and "rtt" in r and r.get("sound_gaps") == "0", r)
    check("no numbers of the car's own on the screen", not sees("kl./s") and not sees("decoder"), screen())
    n = len(p.of(1)); p.stream(0, 0); check("the stream ends: the picture away, the connection stays", p.wait(lambda: shown() is None, 3000) and sees("Connected to the phone") and len(p.of(1)) == n, (screen(), shown()))
    p.stream(1280, 720); check("another size: a new decoder", p.wait(lambda: shown() == (10, 56, 748, 420), 4000) and opens()[-1] == "open 1280x720 0 1280 as 748x420" and len(p.of(7)) == 2, (opens(), shown()))
    p.settings(fit="fill"); p.frames(8); check("fit=fill", p.wait(lambda: shown() == (10, 56, 748, 840), 4000) and opens()[-1] == "open 1280x720 320 640 as 748x840", (opens(), shown()))
    p.conns[-1].shutdown(2); check("broken: the picture is away", until(lambda: shown() is None, 5000)); check("no crash is remembered", data("playing.txt") == b"00", data("playing.txt"))


def story_caps_first():
    """the first connection of a parked car: it tests itself, keeps the result and tells it"""
    p = Phone(); start(tested=False); p.connected()
    check("the test is on the screen, and said", p.wait(lambda: shown() == (10, 56, 748, 856)), (opens(), screen())); t = now
    check("then CAPS", p.wait(lambda: p.of(32), 30000), screen()); c = p.caps()
    check("748x856 and 896x1024, at 60", [o.split()[1] for o in opens()] == ["748x856", "896x1024"], opens())
    advance(500); r = [l for l in results() if "shown a second" in l]; check("both measured near 60", len(r) == 2 and all(45 <= int(l.split(": ")[1].split()[0]) <= 62 for l in r), r)
    check("in about ten seconds", now - t < 13000, now - t)
    check("CAPS says so", c.get("exact") == "good" and re.fullmatch(r"896x1024:\d\d,748x856:\d\d", c.get("shown", "")) and c.get("sound_channels") == "2" and c.get("sound_ac3") == "0", c)
    check("kept on the disk", (data("selftest.txt") or b"").startswith(b"1 1 "), data("selftest.txt"))
    check("nothing was asked of the phone's picture", not p.of(7) and not p.of(35), [t for t, _ in p.got])
    n = len(opens()); p.conns[-1].shutdown(2); p.wait(lambda: len(p.of(1)) > 1); p.settle(2000); check("not tested again", len(opens()) == n and p.caps().get("exact") == "good", opens())


def story_selftest_cut():
    """a test that is cut off keeps nothing, and is made at the next connection"""
    p = Phone(); start(tested=False); p.connected()
    def again(what):
        n = len(p.of(1)); p.conns[-1].shutdown(2); check(what + ": the next connection", p.wait(lambda: len(p.of(1)) > n, 20000))
        check(what + ": tests again", p.wait(lambda: shown() == (10, 56, 748, 856), 20000), (opens(), screen()))
    def cut(what):
        check(what + ": nothing is kept", p.wait(lambda: logged("cut short"), 5000) and data("selftest.txt") is None, data("selftest.txt"))
    check("it runs", p.wait(lambda: shown() == (10, 56, 748, 856)), opens()); moves(); advance(300); check("the car moves: the picture away at once", shown() is None, shown()); cut("moves")
    check("and CAPS knows nothing", p.wait(lambda: p.of(32), 5000) and p.caps().get("exact") == "unknown" and "shown" not in p.caps(), p.caps()); moves(0)
    n = len(opens()); p.settle(2000); check("not again on the same connection", len(opens()) == n, opens())
    again("after a move"); n = the_log().count("cut short"); flag("held"); advance(600); flag("held", False); check("the camera: cut", p.wait(lambda: the_log().count("cut short") > n, 5000) and data("selftest.txt") is None, data("selftest.txt"))
    again("after the camera"); n = the_log().count("cut short"); place(2); advance(500); check("the app is left: cut", p.wait(lambda: the_log().count("cut short") > n, 5000) and data("selftest.txt") is None)
    m = len(p.of(1)); place(4); check("back: connects and tests to the end", p.wait(lambda: data("selftest.txt") is not None, 40000) and len(p.of(1)) > m, (screen(), opens()))


def story_question():
    """the car has not told whether it is parked, and driving is 0: a person is asked"""
    Car.stands = False; p = Phone(); start(); p.connected(); p.settle(600); check("nothing to show, nothing to ask", not sees("Is the car parked"), screen())
    p.stream(896, 1024, 0); check("asked", sees("Is the car parked?") and sees("YesNo"), screen()); p.audio(200); check("no picture and no sound before the answer", not opens() and not p.of(7) and not Car.writes, (opens(), len(Car.writes)))
    tap(*map(int, where("No", True))); p.settle(); check("no: no picture, and that is said", sees("No picture until parking is confirmed") and not opens(), screen())
    p.stream(0, 0); p.stream(896, 1024, 0); check("a new stream asks again", sees("Is the car parked?"), screen())
    tap_on("Yes"); check("yes: START", p.wait(lambda: p.of(7), 3000), screen()); p.frames(12); check("and the picture", shown() == (10, 56, 748, 852), shown())
    p.settings(driving=1); moves(); p.settle(); check("allowed for a passenger: it stays", shown() == (10, 56, 748, 852), screen())


def story_question_test():
    """the self-test too is only for a parked car"""
    Car.stands = False; p = Phone(); start(tested=False); p.connected(); p.settle(1000); check("asked before the test", sees("Is the car parked?") and not opens(), (screen(), opens()))
    tap_on("Yes"); check("then it tests", p.wait(lambda: data("selftest.txt") is not None, 30000), screen())


def story_question_once():
    """one "Yes" is enough until the app ends"""
    Car.stands = False; p = Phone(); start(tested=False); p.connected(); p.settle(1000); tap_on("Yes"); check("the test after one Yes", p.wait(lambda: data("selftest.txt") is not None, 30000), screen())
    p.stream(896, 1024, 0); check("the first stream asks nothing", not sees("Is the car parked") and p.wait(lambda: p.of(7), 3000), screen()); p.frames(8)
    p.stream(0, 0); p.stream(1280, 720, 0); check("nor the next one", not sees("Is the car parked") and p.wait(lambda: shown() is not None or len(p.of(7)) > 1, 3000), screen())
    n = len(p.of(1)); p.conns[-1].shutdown(2); p.wait(lambda: len(p.of(1)) > n); p.settle(800); m = len(p.of(7)); p.stream(896, 1024, 0); check("nor after a new connection", not sees("Is the car parked") and p.wait(lambda: len(p.of(7)) > m, 3000), screen())
    p.settings(driving=1); moves(); p.settings(driving=0); check("the car tells that it moves: the picture goes, and nothing is asked", p.wait(lambda: shown() is None, 3000) and not sees("Is the car parked"), screen())


def story_question_passenger():
    """with driving=1 nothing is ever asked, also not for the self-test"""
    Car.stands = False; p = Phone(); start(tested=False); p.connected(); asked_it = []
    p.say(40, b"driving=1\n"); p.wait(lambda: asked_it.append(sees("Is the car parked")) or False, 1500); p.stream(896, 1024, 0); p.wait(lambda: asked_it.append(sees("Is the car parked")) or False, 1500)
    check("never asked", not any(asked_it), sum(asked_it)); check("and the picture begins", p.wait(lambda: p.of(7), 20000), screen())


def story_question_parked():
    """the car tells that it is parked: nothing is asked"""
    p = Phone(); start(tested=False); p.connected(); seen = []
    p.wait(lambda: seen.append(sees("Is the car parked")) or data("selftest.txt") is not None, 30000); p.stream(896, 1024, 0); p.wait(lambda: seen.append(sees("Is the car parked")) or p.of(7), 3000)
    check("never asked", not any(seen) and p.of(7), (sum(seen), screen()))


def story_no_question():
    """if_unknown=parked: the self-test and the picture start without a touch; the car's word still counts; the next connection asks again"""
    Car.stands = False; p = Phone(); start(tested=False); p.connected(); p.settle(1000); check("asked at first", sees("Is the car parked?") and not opens(), screen())
    p.settings(if_unknown="parked"); check("the question goes away by itself", not sees("Is the car parked"), screen())
    check("the self-test, without a touch", p.wait(lambda: data("selftest.txt") is not None, 30000), screen())
    p.stream(896, 1024, 0); check("and the picture", p.wait(lambda: p.of(7), 3000) and not sees("Is the car parked"), screen()); p.frames(12); check("is up", shown() == (10, 56, 748, 852), shown())
    p.settings(driving=1); p.settings(driving=0); p.frames(8); check("driving on and off again: it stays", p.wait(lambda: shown() is not None, 4000) and not sees("Is the car parked"), screen())
    moves(); check("the car tells that it moves: the picture away", p.wait(lambda: shown() is None, 3000) and sees("Car is moving"), screen())
    n = len(p.of(1)); p.conns[-1].shutdown(2); p.wait(lambda: len(p.of(1)) > n)


def story_no_question_again():
    """after a new connection if_unknown is "ask" again"""
    Car.stands = False; p = Phone(); start(); p.connected(); p.settings(if_unknown="parked"); p.stream(896, 1024); check("no question", p.of(7) and not sees("Is the car parked"), screen())
    n = len(p.of(1)); p.conns[-1].shutdown(2); p.wait(lambda: len(p.of(1)) > n); p.settle(800); m = len(p.of(7)); p.stream(896, 1024, 0); check("asked", sees("Is the car parked?") and len(p.of(7)) == m, screen())
    tap(*map(int, where("No", True))); p.settle(); p.settings(if_unknown="parked"); check("the setting answers also after a No", p.wait(lambda: len(p.of(7)) > m, 3000), screen())


def story_driving_test():
    """driving=1 and no word of the car: the self-test runs without a question"""
    Car.stands = False; p = Phone(); start(tested=False); p.connected(); p.settings(driving=1)
    check("the self-test runs", p.wait(lambda: data("selftest.txt") is not None, 30000) and not sees("Is the car parked"), screen())


def story_driving_test_moving():
    """not while the car tells that it moves"""
    Car.stands = False; p = Phone(); start(tested=False); moves(); p.connected(); p.settings(driving=1); p.settle(3000)
    check("no self-test", data("selftest.txt") is None and not opens(), opens()); moves(0); check("when it stands", p.wait(lambda: data("selftest.txt") is not None, 30000), screen())


def story_after_crash():
    """after_crash=go: no question after runs that ended badly"""
    keep("playing.txt", b"11"); p = joined(0); p.stream(896, 1024, 0); check("asked", sees("Try again?") and not p.of(7), screen())
    p.settings(after_crash="go"); check("the question goes away, the picture begins", p.wait(lambda: p.of(7), 3000) and not sees("Try again"), screen())


def story_camera_close():
    """the camera has the screen and the picture is to be closed: the connection does not wait for it"""
    p = joined(); p.audio(500); flag("held"); p.frames(5); n = len(p.of(33)); m = len(p.of(8)); moves(); p.settle(3000)
    check("STOP at once, and a REPORT each second goes on", len(p.of(8)) > m and len(p.of(33)) >= n + 2 and not logged("fake] close"), (len(p.of(8)) - m, len(p.of(33)) - n))
    moves(0); k = len(opens()); p.stream(1280, 720, 0); p.settle(2000); check("no new decoder while the old one is held", len(opens()) == k, opens()[k:])
    p.stream(0, 0); check("READY 0 is heard", sees("Connected to the phone"), screen()); p.stream(1280, 720, 0); p.audio(1500); check("the sound plays meanwhile", loud(peaks(now - 300)), peaks(now - 300)[:10])
    flag("held", False); check("the camera goes: the old one is closed, then the new picture", p.wait(lambda: len(opens()) > k, 5000) and logged("fake] close"), opens()[k:])


def story_car_has_screen():
    """the car has a picture of its own up: one try each time, and the socket is read"""
    p = joined(0); flag("busy"); p.stream(896, 1024, 0); n = len(p.of(33)); t = now; p.audio(12000); ms = now - t
    check("a REPORT each second while it waits", len(p.of(33)) - n >= ms // 1000 - 2, (len(p.of(33)) - n, ms)); check("the sound is heard", sum(map(lambda x: x == 6000, peaks(t + 500))) > .9 * len(peaks(t + 500)) and len(peaks(t)) > ms // 12, (len(peaks(t)), ms))
    check("tried again every 2 s, not all the time", 4 <= len(opens()) <= 8, len(opens())); check("the picture is on its way", sees("Picture is starting"), screen())
    flag("busy", False); check("and it starts", p.wait(lambda: p.of(7), 4000), screen())


def story_left_alone():
    """the decoder is left alone: said in words"""
    p = joined(0); flag("leftopen"); p.stream(896, 1024, 0); p.settle(3000); check("said", sees("Car decoder is busy") and sees("Fully close other apps") and sees("restart the IHU") and not p.of(7), screen())
    flag("leftopen", False); check("and it starts when it is free", p.wait(lambda: p.of(7), 4000) and not sees("is busy"), screen())


def story_strip_test():
    """the self-test measures the large picture without the strip, and a stream with the strip proves nothing"""
    Car.stands = False; p = Phone(); start(tested=False); p.connected(); p.settings(overlay=3); tap_on("Yes"); check("the self-test", p.wait(lambda: data("selftest.txt") is not None, 30000), screen())
    check("in full size", [o.split(" as ")[1] for o in opens()] == ["748x856", "748x852"], opens())


def story_strip_exact():
    """exact=good from a stream only without a strip"""
    keep("selftest.txt", b"1 0 31 44\n"); p = joined(748, 856, overlay=1); p.frames(130); check("with a strip: still unknown", p.caps().get("exact") == "unknown", p.caps())
    p.settings(overlay=0); p.frames(130); check("without: good", p.caps().get("exact") == "good", p.caps())


def story_stop_start():
    """each START that is not the answer to a READY comes after a STOP"""
    p = joined(); n = len(p.got); p.settings(fit="fill"); p.frames(8)
    check("fit changes: STOP, then START", p.wait(lambda: [t for t, _ in p.got[n:] if t in (7, 8)] == [8, 7], 4000), [t for t, _ in p.got[n:] if t in (7, 8)])


def story_exact_once():
    """one failure does not say "bad" for good: tried again at the next start"""
    flag("nonarrow"); p = joined(0); p.stream(748, 856); check("CANNOT, and CAPS says bad now", p.wait(lambda: p.of(35) and p.caps().get("exact") == "bad", 8000), p.caps())
    check("not kept: the next start tests again", data("selftest.txt").split()[:2] == [b"0", b"0"], data("selftest.txt"))


def story_exact_twice():
    """the second start that fails keeps it"""
    flag("nonarrow"); keep("selftest.txt", b"0 0 31 0 1\n"); p = Phone(); start(); p.connected(); check("tested again, and it fails again", p.wait(lambda: (data("selftest.txt") or b"").split()[:2] == [b"1", b"2"], 30000), data("selftest.txt"))
    check("CAPS says bad", p.wait(lambda: p.caps().get("exact") == "bad", 3000), p.caps())


def story_sound_back():
    """the car gives the sound back after a call: it plays again, and it was not asked for meanwhile"""
    p = joined(); p.audio(1000); tell_car(Car.listener, 6, 0); p.audio(1000); n = asked(); p.audio(11000)
    check("taken, and not asked for: that would take it from who has it", p.report().get("sound") == "taken" and asked() == n, (p.report(), asked() - n))
    tell_car(Car.listener, 6, 1); p.audio(1500); check("given back: it plays", p.report().get("sound") == "on" and loud(peaks(now - 300)) and asked() == n, (p.report(), asked() - n))


def story_restart():
    """a new size during a stream is answered with START again; a picture that was cut comes back with START; WANT_KEY at most each 500 ms"""
    p = joined(); p.frames(10); n = len(p.of(7))
    for k, (w, h) in enumerate(((1280, 720), (896, 1024), (896, 960))):
        p.stream(w, h); check("READY %dx%d: START again" % (w, h), p.wait(lambda: len(p.of(7)) == n + k + 1, 4000) and opens()[-1].startswith("open %dx%d " % (w, h)), (len(p.of(7)), opens()[-1]))
    flag("busy"); n = len(p.of(7)); p.stream(1280, 720, 0); p.settle(3000); check("the decoder is busy: no START yet", len(p.of(7)) == n, len(p.of(7)) - n)
    flag("busy", False); check("START when it is free", p.wait(lambda: len(p.of(7)) == n + 1, 5000), len(p.of(7)) - n); p.number = 0; p.frames(12)
    moves(); check("cut: STOP", p.wait(lambda: p.of(8), 3000)); n = len(p.of(7)); p.stream(896, 1024, 0); check("a new size while it moves: no START", len(p.of(7)) == n, len(p.of(7)) - n)
    moves(0); check("and START when the car stands", p.wait(lambda: len(p.of(7)) == n + 1, 4000), len(p.of(7)) - n)
    flag("nokey"); p.say(18, struct.pack(">II", 1, 0) + b"\0\0\0\1\x67\x42\0\x1f", 0); p.settle(100); k = len(p.of(4)); t = now; p.settle(3000); k = len(p.of(4)) - k; ms = now - t
    check("WANT_KEY, and at most each 500 ms", 2 <= k <= ms // 500 + 1, (k, ms))


def story_driving():
    """the car moves"""
    p = joined(); p.audio(1000); check("sound", loud(peaks(now - 300)), peaks(now - 300)[:20])
    t = now; moves(); check("the picture is away at once", until(lambda: shown() is None, 1000) and now - t < 800, now - t); p.audio(300); n = len(Car.writes); p.audio(1500)
    check("the sound stops", len(Car.writes) == n, len(Car.writes) - n); check("STOP, the page says why, REPORT says it", p.of(8) and sees("Car is moving") and p.report().get("picture") == "driving" and p.report().get("car") == "moving" and p.report().get("sound") == "idle", (screen(), p.report()))
    p.stream(1280, 720, 0); check("no picture begins while it moves", shown() is None and sees("Car is moving"), screen())
    n = len(p.of(7)); moves(0); check("stopped: the picture comes back", p.wait(lambda: len(p.of(7)) > n, 4000), [t for t, _ in p.got][-9:]); p.number = 0; p.frames(12); p.audio(500); check("and the sound", loud(peaks(now - 200)) and shown() == (10, 56, 748, 420), (p.report(), peaks(now - 200)))
    p.settings(driving=1); moves(); p.frames(8); p.audio(500); check("driving=1: both stay", loud(peaks(now - 200)) and shown() == (10, 56, 748, 420), (p.report(), screen()))
    p.settings(driving=0); check("driving=0 again: away", until(lambda: shown() is None, 2000), screen())
    moves(0); p.settings(driving=1); check("back", p.wait(lambda: p.wait(lambda: p.of(7), 100), 2000))
    n = len(p.of(1)); p.conns[-1].shutdown(2); p.wait(lambda: len(p.of(1)) > n); p.settle(500); p.stream(896, 1024); moves(); p.settle(500)
    check("after a reconnect driving is 0 again", shown() is None and sees("Car is moving"), (shown(), screen()))


def story_sound_moving():
    """sound_moving=1: the car moves, the picture goes, the sound goes on; the rule for the picture is the same"""
    p = joined(sound_moving=1); p.audio(1000); n = len(p.of(8)); k = len(p.of(7)); t = now; moves()
    check("the picture is away at once", until(lambda: shown() is None, 1000) and now - t < 800, now - t); p.audio(300); t = now; p.audio(1500)
    check("the sound goes on", loud(peaks(t)) and len(peaks(t)) > 120, (len(peaks(t)), peaks(t)[:10]))
    check("STOP, and the page and REPORT say why", len(p.of(8)) == n + 1 and sees("Car is moving") and p.report().get("picture") == "driving" and p.report().get("sound") == "on", (screen(), p.report()))
    p.stream(1280, 720, 0); p.audio(500); check("no picture begins while it moves, the sound stays", loud(peaks(now - 200)) and shown() is None and len(p.of(7)) == k, (opens(), peaks(now - 200)[:10]))
    flag("held"); p.audio(500); flag("held", False); check("the camera changes nothing of the sound", loud(peaks(now - 200)), peaks(now - 200)[:10])
    moves(0); p.audio(300); check("stopped: the picture comes back", p.wait(lambda: len(p.of(7)) > k, 4000), [t for t, _ in p.got][-9:]); p.number = 0; p.frames(12); check("is up", shown() == (10, 56, 748, 420), shown())
    moves(); p.audio(500); p.settings(sound_moving=0); n = len(Car.writes); p.audio(1500); check("sound_moving=0 again: the sound stops", len(Car.writes) <= n + 8 and p.report().get("sound") == "idle", (len(Car.writes) - n, p.report()))
    p.settings(sound_moving=1); p.audio(500); check("and on again", loud(peaks(now - 200)), p.report())
    m = len(p.of(1)); p.conns[-1].shutdown(2); p.wait(lambda: len(p.of(1)) > m); p.settle(500); n = len(Car.writes); p.stream(896, 1024, 0); p.audio(800)
    check("after a reconnect it is 0 again", len(Car.writes) == n and shown() is None, len(Car.writes) - n)


def story_sound_moving_unknown():
    """sound_moving is not a yes to the question"""
    Car.stands = False; p = Phone(); start(); p.connected(); p.settings(sound_moving=1); p.stream(896, 1024, 0); p.audio(500)
    check("asked, and no sound before the answer", sees("Is the car parked?") and not Car.writes and not opens(), (screen(), len(Car.writes)))


def story_camera():
    """the camera and the car's other screens have priority"""
    p = joined(); flag("held"); p.frames(40); check("REPORT says covered", p.report().get("picture") == "covered", p.report()); flag("held", False); p.frames(40); check("and on again", p.report().get("picture") == "on", p.report())
    p.audio(1000); tell_car(Car.listener, 6, 0); flag("aside"); p.audio(1500); n = asked(); flag("aside", False); p.frames(40); p.audio(500); check("sound taken: asked again when the picture is back", asked() > n and p.report().get("sound") == "on", (asked() - n, p.report()))


def story_leave():
    """left in the ways of the car: the tile and the home button"""
    p = joined(); p.audio(500); place(3); advance(600); check("a tile: the picture and the sound end", shown() is None and sees("Full screen"), screen()); n = len(Car.writes); p.audio(1000); check("silent", len(Car.writes) <= n + 8, len(Car.writes) - n)
    tap_on("Full screen"); check("it asks for the whole screen", len(full_asked) == 1); place(4); check("back: the picture", p.wait(lambda: len(p.of(7)) > 1, 4000), [t for t, _ in p.got][-9:]); p.number = 0; p.frames(12); check("is there", shown() == (10, 56, 748, 852), (shown(), screen()))
    m = len(p.of(8)); place(2); advance(1000); check("another app: STOP, and the connection ends", p.wait(lambda: len(p.of(8)) > m, 3000) and shown() is None, [t for t, _ in p.got][-9:])
    n = len(p.of(1)); p.settle(5000); check("nothing while it is away", len(p.of(1)) == n); place(4); check("and again when it is back", p.wait(lambda: len(p.of(1)) > n, 9000))


def story_app_ends():
    """the unit ends the app during a stream: the phone sees the end of the connection at once, also under hidden music"""
    p = film_on() if FILMS else joined(); p.settings(background=int(STORY.endswith("_hidden"))); p.audio(1000)
    if STORY.endswith("_hidden"): place(2); p.audio(1000)
    c = p.conns[-1]; check("connected", c not in p.ended); Car.quit = True; advance(2000)
    check("the program has ended", Car.exited is not None)
    for _ in range(100):
        if c in p.ended: break
        time.sleep(.01)
    check("and the phone sees the end of the connection", c in p.ended)


def story_cannot():
    """748x856 fails"""
    flag("nonarrow"); p = joined(0); p.stream(748, 856); check("CANNOT", p.wait(lambda: p.of(35), 8000), [t for t, _ in p.got])
    c = p.of(35)[-1]; check("with the size and a reason", struct.unpack(">2H", c[:4]) == (748, 856) and len(c) > 4, c)
    check("CAPS says exact=bad", p.wait(lambda: p.caps().get("exact") == "bad", 3000) and "748x856" not in p.caps().get("shown", ""), p.caps())
    check("noted, and tried once more at the next start", data("selftest.txt").split()[4] == b"1", data("selftest.txt")); check("no START", not p.of(7)); check("it stays connected, and says it", len(p.of(1)) == 1 and sees("Car cannot show this size"), screen())
    p.stream(896, 1024); check("the next size works", p.wait(lambda: shown() == (10, 56, 748, 852), 4000), (opens(), shown()))


def story_cannot_blank():
    """the decoder joins and gives no picture"""
    flag("blank"); p = joined(0); p.say(16, struct.pack(">BB6H", 1, 60, 748, 856, 0, 748, 0, 856)); p.wait(lambda: p.of(7), 3000); t = now; p.number = 0; p.frames(60)
    check("nothing yet after 2 s", not p.of(35), now - t); p.frames(45); check("CANNOT 3 s after the key frame", p.wait(lambda: p.of(35), 2000) and data("selftest.txt").split()[4] == b"1", (p.of(35), data("selftest.txt")))
    flag("blank", False); flag("busy"); n = len(p.of(35)); p.say(16, struct.pack(">BB6H", 1, 60, 896, 1024, 0, 896, 0, 1024)); p.settle(8000); check("a busy decoder is no refusal of the size", len(p.of(35)) == n, p.of(35))
    flag("busy", False); check("and it starts when it is free", p.wait(lambda: len(p.of(7)) > 1, 9000), [t for t, _ in p.got][-9:])
    flag("aside"); n = len(p.of(35)); p.number = 0; p.frames(120); check("covered: no picture is expected", len(p.of(35)) == n, p.of(35))


def story_touch():
    """fingers on the picture go to the phone"""
    p = joined(); tap(384, 482); p.settle(); check("touch=0 from the start: nothing is sent", not p.of(34), p.touches()); check("and no menu", shown() == (10, 56, 748, 852) and not sees(NAME), screen())
    p.settings(touch=1); finger(0, 10, 56); advance(50); finger(2, 384, 482); advance(50); finger(1, 757, 907); p.settle(); t = p.touches()
    check("down, moved, up", [x[1] for x in t] == [0, 1, 2], t); check("in the coordinates of the stream, 0 to 65535", t[0][2:] == (0, 0) and all(abs(v - 32767) < 200 for v in t[1][2:]) and t[2][2:] == (65535, 65535), t)
    n = len(p.of(34)); finger(0, 384, 300, 7); finger(0, 500, 500, 9); advance(30); finger(1, 384, 300, 7); finger(1, 500, 500, 9); p.settle(); t = p.touches()[n:]; check("two fingers, each its own number", [x[:2] for x in t] == [(0, 0), (1, 0), (0, 2), (1, 2)], t)
    finger(0, 384, 482, 3); p.settle(); n = len(p.of(34)); p.stream(0, 0); check("the picture goes: phase 3 for each finger", [x[1] for x in p.touches()[n:]] == [3], p.touches()[n:])
    finger(1, 384, 482, 3); p.stream(1280, 720); check("a smaller picture", p.wait(lambda: shown() == (10, 56, 748, 420), 4000)); n = len(p.of(34)); tap(384, 700); p.settle(); check("a finger beside the picture: no TOUCH", len(p.of(34)) == n, p.touches()[n:])
    finger(0, 384, 266); finger(1, -1000, -1000); p.settle(); check("taken back by the unit: phase 3", [x[1] for x in p.touches()[n:]] == [0, 3], p.touches()[n:])


def story_overlay():
    """the strip under the picture"""
    p = joined(); p.say(41, b"fps 60, 20 ms"); p.settle(); check("no strip unless asked", not sees("fps 60"), screen()); n = len(opens())
    p.settings(overlay=1); p.number = 0; p.frames(8); check("the picture is smaller, without a new decoder", p.wait(lambda: shown() is not None and shown()[3] == 816, 3000) and len(opens()) == n and logged("[fake] size 716x816"), (shown(), opens()))
    check("and the line is under it", sees("fps 60, 20 ms") and where("fps 60")[1] > 56 + 816 and where("fps 60")[1] < 56 + 856, screen())
    p.say(41, b"shown 58"); p.settle(); check("the last line", sees("shown 58") and not sees("fps 60"), screen()); p.say(41, b""); p.settle(); check("empty: cleared", not sees("shown 58"), screen())
    p.settings(overlay=0); p.number = 0; p.frames(8); check("overlay=0: the whole place again, without a new decoder", shown() == (10, 56, 748, 852) and len(opens()) == n, (shown(), opens()))
    p.settings(overlay=1); p.say(41, b"x" * 200); p.stream(1280, 720); check("a picture that leaves room keeps its size", p.wait(lambda: shown() == (10, 56, 748, 420), 4000), shown())


def story_crashed():
    """the last run ended with a picture up: a person says yes first"""
    keep("playing.txt", b"11"); p = joined(0); p.stream(896, 1024, 0); check("asked", sees("Try again?") and not opens(), (screen(), opens())); tap_on("Yes"); check("then it starts", p.wait(lambda: p.of(7), 3000), screen())


def phone_lines(): return [l[l.index("[phone]"):] for l in results() if "[phone]" in l]


def story_metrics():
    """the phone's numbers go into the log as one line, and nothing else of the phone goes with them"""
    p = joined(); p.say(44, b"event=start\nsize=896x1024\nfps=60\npath=direct\ncodec=h264\napp=0.8.0\nnet=wifi\n"); p.settle()
    check("one line, in the order it came", phone_lines() == ["[phone] event=start size=896x1024 fps=60 path=direct codec=h264 app=0.8.0 net=wifi"], phone_lines())
    p.say(44, b""); p.say(44, b"\n\n=\n=5\nfps=\nfps\n"); p.settle(); check("empty, or no pair at all: no line", len(phone_lines()) == 1, phone_lines())
    p.say(44, b"event=run\r\nqueue=3\nhost=desktop\nssid=home\nrtt=John Doe\nrtt=5 ms\ncode=10.0.0.1\nby=aa:bb:cc\nlost=1=2\ndropped=\x00x\nkeys=\xc5\x82\nQueue=1\n[phone] x=1\ntemp=2\rERROR\nbattery=80\x1b[31m\nseconds=" + b"7" * 17 + b"\nPICTURES=1\ndelay=12\n")
    p.settle(); l = phone_lines()
    check("hostile bytes, names, addresses and line ends are left out", len(l) == 2 and l[1] == "[phone] event=run queue=3 delay=12", l)
    check("no trace of them anywhere in the log", not any(w in the_log() for w in ("Doe", "desktop", "home", "10.0.0", "aa:bb", "ERROR\r", "\x1b", "Queue", "77777")), [x for x in results() if "[phone]" in x])
    p.say(44, b"queue=1234567890123456\n" * 40); p.settle(); l = phone_lines()[-1]; check("at most 400 characters, cut between pairs", 370 < len(l) <= 400 and l.endswith("queue=1234567890123456"), (len(l), l[-40:]))
    n = len(phone_lines()); p.say(44, b"fps=60\n" + b"x" * 5000 + b"\nrtt=1\n"); p.say(44, b"a" * 990 + b"\nkbps=123456789\n"); p.settle()
    check("what lies after 1000 bytes is not read, nor a line cut there", phone_lines()[n:] == ["[phone] fps=60"], phone_lines()[n:])
    check("the connection stays", len(p.of(1)) == 1 and shown() is not None)


def car_lines(): return [dict(x.split("=", 1) for x in l[l.index("[car] shown="):][6:].split()) for l in results() if "[car] shown=" in l]


def story_ten_seconds():
    """each ten seconds of a picture one line with the car's numbers, and none for each second"""
    p = joined(); p.audio(200); n = 0
    while now < 60000 and not car_lines(): p.frames(30); n += 1
    l = car_lines(); check("a line after ten seconds", len(l) == 1 and 8 <= n <= 12, (n, l))
    check("with the keys of REPORT and the size", list(l[0]) == "shown came skipped decoder decoder_most rtt sound sound_wait sound_gaps hole loop disk picture size".split() and l[0]["size"] == "896x1024" and l[0]["picture"] == "on", l)
    check("sums over ten seconds", 250 <= int(l[0]["shown"]) <= 320 and 250 <= int(l[0]["came"]) <= 320 and 15 <= int(l[0]["decoder"]) <= 100, l)
    check("no line for each second", not any("pictures shown," in x for x in results()), [x for x in results() if "pictures shown," in x][:3])
    p.stream(0, 0); p.settle(15000); check("no picture, no line", len(car_lines()) == 1, car_lines())


def story_overlay_lines():
    """a strip of up to three lines, in letters that can be read from the seat"""
    p = joined(); n = len(opens()); foot = lambda h: 56 + h
    for lines, h in ((1, 816), (2, 788), (3, 760), (2, 788)):
        p.settings(overlay=lines); p.number = 0; p.frames(8)
        check("%d lines: the picture is %d high, without a new decoder" % (lines, h), p.wait(lambda: shown() is not None and shown()[3] == h, 3000) and len(opens()) == n, (shown(), opens()))
    p.settings(overlay=3); p.number = 0; p.frames(8); p.say(41, b"one 111\ntwo 222\nthree 333\nfour 444"); p.settle(); advance(300)
    y = [where(w)[1] for w in ("one 111", "two 222", "three 333")]
    check("three lines, one under the other, and no fourth", foot(760) < y[0] < y[1] < y[2] < foot(760) + 96 and abs(y[1] - y[0] - 28) < 3 and abs(y[2] - y[1] - 28) < 3 and not sees("four"), (y, screen()))
    wide = lambda text: (lambda l, t: l[t.index(text) + len(text) - 1][2] - l[t.index(text)][2])(letters(), screen())
    a = wide("one111"); p.say(41, b"one 111 " + b"m" * 33); p.settle(); advance(300); b = wide("one111")
    check("a line too wide is made smaller", b < a * .9 and sees("m" * 33), (a, b, screen()))
    p.say(41, ("\u0141" * 100).encode()); p.settle(); advance(300); l = letters()
    check("and cut at a character if that is not enough", sees("\u0141" * 20) and not sees("\u0141" * 80) and sees("\u2026") and max(q[2] for q in l) <= 10 + 748, (screen()[:120], max(q[2] for q in l)))
    p.settings(overlay=4); check("4 is no number of lines: nothing changes", shown()[3] == 760, shown())
    p.settings(overlay=0); p.number = 0; p.frames(8); check("0: the whole place", shown() == (10, 56, 748, 852) and len(opens()) == n, (shown(), opens()))


def mark(): return data("playing.txt")


def story_guard_normal():
    """the car is switched off during a stream that runs well: nothing is asked at the next start"""
    p = joined(); check("marked while the picture is new", mark() == b"10", mark())
    p.frames(200); check("still after 7 s", mark() == b"10", mark())
    p.frames(140); check("taken back after some seconds of frames", mark() == b"00", mark())
    flag("held"); p.frames(10); flag("held", False); p.frames(10); check("and stays so", mark() == b"00", mark())


def story_guard_leave():
    """the home button, a tile, the end of the stream: each is a normal end"""
    keep("playing.txt", b"01"); p = joined(); check("marked", mark() == b"11", mark())
    place(3); advance(1000); check("a tile", mark() == b"01", mark()); place(4); check("back", p.wait(lambda: mark() == b"11", 5000), mark())
    p.number = 0; p.frames(12); place(2); advance(1000); check("the home button", mark() == b"01", mark())


def story_guard_once():
    """one run that ended with a picture up asks nothing; it is counted"""
    keep("playing.txt", b"10"); p = joined(); check("no question", not sees("Try again") and p.of(7), screen()); check("counted", mark() == b"11", mark())
    p.frames(340); check("a run that goes well clears the count", mark() == b"00", mark())


def story_guard_twice():
    """two in a row ask"""
    keep("playing.txt", b"11"); p = joined(0); p.stream(896, 1024, 0); check("asked", sees("Try again?") and not opens() and mark() == b"02", (screen(), mark()))
    tap(*map(int, where("No", True))); p.settle(); check("no: no picture, and it asks again next time", not opens() and mark() == b"02", (opens(), mark()))


def log_messages(p, since=0): return [m.decode("utf-8", "replace") for m in p.of(36)[since:]]
def log_lines(p, since=0): return [l for m in log_messages(p, since) for l in m.split("\n")]


def story_log():
    """the car's log goes to the phone while the phone asks for it"""
    p = joined(); p.settle(1500); check("not asked, not sent", not p.of(36), log_messages(p)[:1])
    for i in range(150): p.say(44, b"seconds=%d" % i)
    p.settle(500); p.settings(log=1); p.settle(3000); l = log_lines(p)
    check("first the last 100 lines from before", "seconds=149" in "".join(l) and "[phone] seconds=40" not in l and not any(x.endswith(" seconds=40") for x in l) and any(x.endswith("seconds=60") for x in l), (len(l), l[:3]))
    check("whole lines, at most 8000 bytes a message", all(len(m.encode()) <= 8000 for m in log_messages(p)) and all(re.match(r" *\d+\.\d{3} ", x) for x in l), [len(m) for m in log_messages(p)])
    n = len(p.of(36)); p.say(44, b"seconds=777"); p.settle(2500); new = log_lines(p, n)
    check("then each new line, once", sum(x.endswith("[phone] seconds=777") for x in new) == 1 and not any(x.endswith("seconds=149") for x in new), new)
    n = len(p.of(36)); p.settle(5000); check("nothing but new lines: none about LOG itself", all("[car]" in x or "the link was silent" in x for x in log_lines(p, n)), log_messages(p, n))
    p.settings(log=0); n = len(p.of(36)); p.say(44, b"seconds=778"); p.settle(2500); check("log=0: nothing", len(p.of(36)) == n, log_messages(p, n))
    p.settings(log=1); p.settle(3000); check("asked again: the lines from before again", any(x.endswith("seconds=778") for x in log_lines(p, n)) and any(x.endswith("seconds=149") for x in log_lines(p, n)), log_lines(p, n)[:3])
    k = len(p.of(1)); p.conns[-1].shutdown(2); p.wait(lambda: len(p.of(1)) > k); p.settle(500); n = len(p.of(36)); p.settle(2500); check("a new connection: log is 0 again", len(p.of(36)) == n, log_messages(p, n)[:1])


def shared(n=""): return os.path.join(UNIT, "HDD3", "homebrew", "logs", "Rulla" if FILMS else "NordJar", "view%s.log" % n)
def shared_text(n=""): return open(shared(n), encoding="latin-1").read() if os.path.exists(shared(n)) else ""


def story_ids():
    """the first line says which program, which build and which install; the phone's id is beside it"""
    p = joined(); p.settle(500); car = p.caps().get("car_id", "")
    check("CAPS has the id of this install", re.fullmatch("[0-9A-F]{4}", car), p.caps())
    first = [l for l in results() if "[log] " in l][:1]
    check("the first line: app, version, build, run and id", first and re.search(r"\[log\] %s \d+\.\d+\.\d+ build \w+, run \d+, id=%s\b" % ("Rulla" if FILMS else "NordJar", car), first[0]), first)
    check("the id is kept", open(os.path.join(DATA, "id.txt"), "rb").read() == car.encode())
    p.settings(phone_id="BEEF"); p.settle(500); check("the phone's id is written", logged("phone id=BEEF"), the_log()[-600:])
    p.settings(phone_id="home@net"); p.settle(500); check("and only an id", "home@net" not in the_log())


def story_id_kept():
    """an install keeps its id"""
    keep("id.txt", b"3F9A"); p = joined(); p.settle(500); check("the one of before", p.caps().get("car_id") == "3F9A" and logged("id=3F9A"), p.caps())


def story_detail():
    """log_detail: one line of numbers each second, and the settings"""
    def detail(): return [l for l in results() if "[detail] came=" in l]
    p = joined(); p.frames(60); p.settle(2000); check("not asked, not written", not detail(), detail()[:2])
    p.settings(log_detail=1)
    for i in range(3): p.frames(30)
    p.settle(1500); d = detail()
    check("one line each second", len(d) >= 3 and all(k in d[-1] for k in ("came=", "decoded=", "drawn=", "left_out=", "decoder=", "hole=", "loop=", "film_wait=", "sound_wait=", "picture=")), d[-2:])
    check("pictures are counted", any(int(re.search(r"drawn=(\d+)", l)[1]) > 0 for l in d), d)
    check("the settings are written", logged("[detail] settings driving=0"), the_log()[-600:])
    p.settings(log_detail=0); p.settle(1500); n = len(detail()); p.settle(3000); check("off again: nothing", len(detail()) == n, detail()[n:])


def story_shared_log():
    """the log in the folder that all apps share: there at once, the last lines before a crash in it, a new file for each run and when one is full"""
    os.makedirs(os.path.dirname(shared()), exist_ok=True); open(shared(), "w").write("==== the run before\n")
    p = joined(); p.settle(100)
    check("there at once, and the run before is kept", shared_text().startswith("==== ") and "[log] " in shared_text() and "the run before" in shared_text(".1"), shared_text()[:300])
    p.settle(1000); p.say(44, b"seconds=4242"); advance(20)
    rec, ctx, stack, ptr = alloc(64), alloc(128), alloc(4096), alloc(8)
    uc.mem_write(rec, struct.pack("<7I", 0xC0000005, 0, 0, base + entry, 0, 0, 0)); uc.mem_write(ctx, struct.pack("<18I", 0, *([0] * 13), stack, 0, base + entry, 0))
    uc.mem_write(ptr, struct.pack("<2I", rec, ctx)); call(crash_handler[0], ptr)
    t = shared_text()
    check("the lines before a crash are in it, then the crash", "seconds=4242" in t and "[crash]" in t and t.index("seconds=4242") < t.index("[crash]"), t[-500:])
    i = 0
    while os.path.getsize(shared()) < 500 * 1024 and i < 3000:
        p.say(44, b"queue=1234567890123456\n" * 15); i += 1
        if i % 20 == 0: p.settle(300)
    for _ in range(200): p.say(44, b"queue=1234567890123456\n" * 15)
    p.settle(3000)
    check("a full file goes on in a new one", os.path.getsize(shared()) < 512 * 1024 + 17000 and "seconds=4242" in shared_text(".1"), (os.path.getsize(shared()), os.path.exists(shared(".1"))))
    check("not more than ten files", not os.path.exists(shared(".10")))


def story_log_flood():
    """more lines than can be sent: the oldest are dropped and counted, and the picture goes on"""
    p = joined(); p.settings(log=1); p.settle(2000); n = len(p.of(36))
    for i in range(600):
        p.say(44, b"queue=1234567890123456\n" * 15 + b"seconds=%d" % i)
        if i % 40 == 39: p.frames(3)
    p.frames(30); check("the picture goes on", shown() == (10, 56, 748, 852) and p.report().get("picture") == "on" and int(p.report()["shown"]) >= 25 and len(p.of(1)) == 1, p.report())
    p.settle(12000); l = log_lines(p, n); got = [int(x.rsplit("=", 1)[1]) for x in l if re.search(r"seconds=\d+$", x)]
    d = [int(x.split()[1]) for x in l if x.startswith("[log] ")]
    check("the oldest are dropped, and that is counted in one line each time", d and sum(d) > 200 and got and got[-1] == 599 and len(got) < 400 and got == sorted(got), (d, len(got), got[-3:]))
    check("none is lost without being counted", len(got) + sum(d) >= 600 and all(len(m.encode()) <= 8000 for m in log_messages(p, n)), (len(got), sum(d)))


def story_old_phone():
    """a phone app that does not know "display": READY with a picture, SOUND, and nothing else"""
    p = Phone(ready=False); start(); p.connected(); p.stream(896, 1024); check("the picture", p.wait(lambda: shown() == (10, 56, 748, 852), 4000), (shown(), screen()))
    one = array.array("h", [6000 if (i // 96) & 1 else -6000 for i in range(960)]).tobytes()
    for _ in range(100): p.say(24, struct.pack(">I", 0) + one); time.sleep(.002); advance(10)
    check("and the sound", loud(peaks(now - 300)), peaks(now - 300)[:20]); p.frames(30); check("both go on", shown() is not None)


def story_sound():
    """the sound of the stream, soon and without clicks"""
    p = joined(); n = asked(); p.settle(1000); check("the car's sound is asked for when the first AUDIO comes, not before", n == 0 and asked() == 0)
    t = now; p.audio(100); check("heard after at most sound_delay + 60 ms", any(v > 3000 for v in peaks(t)) and next(w for w, d in Car.writes if max(map(abs, array.array("h", d))) > 3000) - t <= 120, [(int(w - t), max(map(abs, array.array("h", d)))) for w, d in Car.writes[:14]])
    first = next(array.array("h", d) for w, d in Car.writes if any(array.array("h", d))); check("it starts with a ramp", abs(first[[i for i, v in enumerate(first) if v][0]]) < 600, first[:20])
    check("opened as stereo, 48 kHz", Car.formats[-1][1:] == (2, 48000), Car.formats)
    p.audio(3000); r = p.report(); check("REPORT: on, little waits, no gaps", r.get("sound") == "on" and int(r["sound_wait"]) <= 100 and r["sound_gaps"] == "0", r)
    w = len(Car.writes); p.settle(500); a = [array.array("h", d)[::2] for _, d in Car.writes[w - 10:]]; flat = [v for x in a for v in x]
    check("the sound ends with a ramp, not a step", max(abs(b - c) for b, c in zip(flat, flat[1:]) if not (abs(b) == abs(c) == 6000)) < 600, max(abs(b - c) for b, c in zip(flat, flat[1:])))
    p.settle(1500); check("that was one gap", sum(int(dict(l.split("=") for l in x.decode().split())["sound_gaps"]) for x in p.of(33)[-3:]) == 1, [x for x in p.of(33)[-3:]])
    p.stream(0, 0); n = len(Car.writes); p.settle(1000); check("the stream ends: the sound stops", len(Car.writes) <= n + 8 and p.report().get("sound") == "idle", (len(Car.writes) - n, p.report()))


def story_sound_pairs():
    """the output takes two buffers of 10 ms at once: that is no gap"""
    Car.pairs = True; p = joined(); p.audio(4000); check("no gaps are counted", all(b"sound_gaps=0" in x for x in p.of(33)) and loud(peaks(now - 300)), [x.split(b"sound_gaps=")[1][:3] for x in p.of(33)])


def story_sound_drop():
    """300 ms come at once"""
    p = joined(); p.audio(1000); p.audio(300, step=False); t = now; p.audio(800); check("nothing is dropped before a second has gone", not logged("the oldest is dropped"), now - t)
    p.audio(400); w = [int(l.split("[sound] ")[1].split()[0]) for l in results() if "the oldest is dropped" in l]; check("they waited, and the oldest goes after a second", len(w) == 1 and w[0] > 200, w)
    p.audio(1000); p.audio(1000); r = p.report(); check("a second later not more than sound_delay + 40", int(r["sound_wait"]) <= 100 and logged("the oldest is dropped"), r)
    p.settings(sound_delay=200); p.audio(150, step=False); p.audio(2500); r = p.report(); check("sound_delay=200 lets more wait", int(r["sound_wait"]) > 100, r)


def story_sound_taken():
    """the car gives its sound to another source"""
    p = joined(); p.audio(1000); tell_car(Car.listener, 6, 0); p.audio(1500); n = asked(); w = len(Car.writes); p.audio(2000)
    check("stopped, and the car is told", len(Car.writes) == w and Car.told >= 1, (len(Car.writes) - w, Car.told)); check("sound=taken", p.report().get("sound") == "taken", p.report()); check("not asked again by itself", asked() == n, asked() - n)
    p.stream(1280, 720); p.audio(1500); check("a new stream asks again", asked() > n and p.report().get("sound") == "on", p.report())


def frame_of(d, ch, at=300): return list(array.array("h", d)[at * ch:(at + 1) * ch])


def story_eight_to_stereo():
    """8 channels on the unit's output: it also accepts 6, but nothing is heard then"""
    Car.channels = {2, 6}; p = joined(); p.audio(800, (1000, 2000, 3000, 9999, 500, 700, 100, 200))
    f = [abs(v) for v in frame_of(Car.writes[-1][1], 2)]; k = 23170 / 32768
    check("centre, sides and rear on both speakers at -3 dB, no low-frequency channel", abs(f[0] - (1000 + k * (3000 + 500 + 100))) <= 3 and abs(f[1] - (2000 + k * (3000 + 700 + 200))) <= 3, f)
    p.audio(800, (32767,) * 8); d = array.array("h", Car.writes[-1][1]); check("no overflow", all(abs(v) >= 32767 for v in d), sorted(set(d))[:6])
    p.audio(800, (100, 100, 4000, 0, 0, 0)); f = [abs(v) for v in frame_of(Car.writes[-1][1], 2)]; check("6 channels too", abs(f[0] - (100 + k * 4000)) <= 3 and f[0] == f[1], f)
    check("CAPS: 2 channels, no AC-3", p.caps().get("sound_channels") == "2" and p.caps().get("sound_ac3") == "0", p.caps())


def story_eight_channels():
    """an output that takes 6 and 8 channels and AC-3"""
    Car.channels, Car.ac3 = {2, 6, 8}, True; p = joined(); check("asked without a sound, the answer in CAPS", p.caps().get("sound_channels") == "8" and p.caps().get("sound_ac3") == "1" and logged("query 8 channels: extensible 0, plain 0") and logged("query AC-3 over S/PDIF: 0"), p.caps())
    check("and the device's own word in the log", logged('device 5: "Test output", 2 channels'), "")
    check("nothing was opened for it", not Car.formats, Car.formats)
    p.audio(800, (1000, 2000, 3000, 400, 500, 600, 700, 800)); check("opened with 8", Car.formats[-1] == (0xFFFE, 8, 48000), Car.formats); check("each in its place", [abs(v) for v in frame_of(Car.writes[-1][1], 8)] == [1000, 2000, 3000, 400, 500, 600, 700, 800], frame_of(Car.writes[-1][1], 8))
    p.audio(800, (1000, 2000, 3000, 400, 500, 600)); check("6 channels: opened with 6", Car.formats[-1][1] == 6 and [abs(v) for v in frame_of(Car.writes[-1][1], 6)] == [1000, 2000, 3000, 400, 500, 600], Car.formats)


def story_open_fails():
    """the query says yes to many channels and the open says no"""
    Car.channels, Car.refuse = {2, 6, 8}, True; p = joined(); p.audio(1500, (6000,) * 8); check("stereo instead", Car.formats[-1][1] == 2 and max(peaks(now - 300)) > 6000, (Car.formats, peaks(now - 100)))
    check("and CAPS is corrected", p.wait(lambda: p.caps().get("sound_channels") == "2", 3000), p.caps())


def aa_says(line):
    log = os.path.join(UNIT, "HDD3", "homebrew", "logs", "AAProdigy", "view.log"); os.makedirs(os.path.dirname(log), exist_ok=True); open(log, "a", newline="").write("  1.000 %s\r\n" % line)


def story_hush():
    """Android Auto+ speaks a direction: our sound is nothing, with a ramp down and up"""
    aa_says("[sound] directions starts"); p = joined(); p.audio(1000); check("what was in the log before is old", loud(peaks(now - 500)), peaks(now - 500)[:20])
    t = now; aa_says("[sound] directions starts"); p.audio(2000); x = peaks(t)
    check("a ramp down", any(0 < v < 6000 for v in x[:40]), x[:40]); check("then silent, and the samples are taken as ever", len(peaks(t + 600)) > 50 and not any(peaks(t + 600)), peaks(t + 600)[:20]); check("REPORT says hushed", p.report().get("sound") == "hushed" and int(p.report()["sound_wait"]) <= 100, p.report())
    aa_says("[sound] directions stops"); p.audio(2500); check("back after it", loud(peaks(now - 500)) and logged("back after the navigation"), peaks(now - 500)[:20])
    aa_says("[sound] directions starts"); p.audio(1000); p.settings(hush=0); p.audio(1000); check("hush=0: our sound is back", loud(peaks(now - 500)), peaks(now - 500)[:20])


def story_slow_disk():
    """the log of Android Auto+ takes 0.6 s to open, as the disk of a car did: picture and sound do not wait for it"""
    aa_says("[sound] directions starts"); p = joined(); p.audio(1000); Car.disk = 600; t = now
    for i in range(90): p.audio(40 if i % 3 == 0 else 30, step=False); p.frames(1)      # 100 ms of sound with each three pictures
    check("no hole in the sound", loud(peaks(t + 200)) and all(b"sound_gaps=0" in x for x in p.of(33)[-2:]), p.of(33)[-2:])
    for i in range(230): p.audio(40 if i % 3 == 0 else 30, step=False); p.frames(1)
    l = [x for x in the_log().splitlines() if "[car] shown=" in x]; n = {k: int(re.search(r" %s=(\d+)" % k, l[-1])[1]) for k in ("hole", "loop", "disk")} if l else {}
    check("the numbers say who waited: the disk, not the network and not the stream", l and n["disk"] >= 600 and n["hole"] < 250 and n["loop"] < 500, l[-1:])
    aa_says("[sound] directions starts"); p.audio(2500); check("a direction is still heard of", not any(peaks(now - 300)), peaks(now - 300)[:20])


def story_sound_other_ways():
    """Category 3: an app that is refused the sound asks in other ways"""
    Car.sound_free = False; p = joined(); p.audio(6000)
    check("three other ways, then it is said", logged("way 1, we say that we have stopped") and logged("way 2, given back") and logged("way 3, listening anew") and p.report().get("sound") == "refused", (p.report(), the_log()[-900:]))


def story_no_qml():
    """the QML does not load: said on the page"""
    Net.phone = None; start(); check("said", sees("Touch does not work"), screen())


def story_crash():
    """the crash log has no word that could be a key or an address: only places in the program"""
    start(); check("the handler is there", len(crash_handler) == 1)
    rec, ctx, stack, ptr = alloc(64), alloc(128), alloc(4096), alloc(8)
    code = base + entry
    uc.mem_write(rec, struct.pack("<7I", 0xC0000005, 0, 0, code, 2, 0, 0x5EC12E7A))
    vs, va = struct.unpack_from("<2I", exe, opt + struct.unpack_from("<H", exe, pe + 20)[0] + 8)          # the first section: the code
    last = base + va + vs - 8
    words = [0x13572468, code + 4, 0x0100000A, 0xC0FFEE11, last]
    uc.mem_write(stack, struct.pack("<5I", *words) + bytes(64 * 4))
    uc.mem_write(ctx, struct.pack("<18I", 0, *([0x5EC12E7A] * 13), stack, code + 8, code + 12, 0))
    uc.mem_write(ptr, struct.pack("<2I", rec, ctx)); call(crash_handler[0], ptr); advance(500)
    l = [x for x in results() if "[crash]" in x or "in this program" in x or "stack:" in x]; t = " ".join(l).lower()
    check("written", "c0000005" in t and "stack:" in t and t.count("+") >= 4, l); check("up to the end of the code", "+%x " % (last - base) in t, (hex(last - base), l))
    check("and nothing but places in the program", not any(w in t for w in ("5ec12e7a", "13572468", "100000a", "c0ffee11")), l)


# the sublayer of the versions up to these, which all apps had: one of them can be alive still
OLD_SUBLAYER = "467c0b5de193584ab7214a454c4c59e8"


def story_two_apps():
    """the other package of this source was opened and lives on: this one reaches its phone all the same (build both with --fake)"""
    global WFP
    WFP = os.path.join(OUT, "wfp.txt")
    r = subprocess.run([sys.executable, os.path.abspath(__file__), "hello"], capture_output=True, text=True, env=dict(os.environ, FILMS="" if FILMS else "1", WFP=WFP, BESIDE="-beside"))
    held = open(WFP + ".new").read().split() if os.path.exists(WFP + ".new") else []
    check("the other package has run and has its rule", not r.returncode and held, (r.stdout[-600:], r.stderr[-600:]))
    open(WFP, "w").write("\n".join(held + [OLD_SUBLAYER]))
    p = Phone(); start(); check("this one connects beside it", p.connected(), (p.got, the_log()[-600:]))


def story_sublayer_taken():
    """the rule is refused because another program holds the sublayer: the log says it in words"""
    global WFP
    WFP = os.path.join(OUT, "wfp.txt"); open(WFP, "w").write("*")
    Phone(); start(); check("said", until(lambda: "another program holds" in the_log() and "restart the unit" in the_log(), 10000), the_log()[-900:])


# ---- the player of the car: MEDIA, GLOW, COMMAND (docs/PROTOCOL.md, "The player of the car") ----
TITLE, AUTHOR = "Åñç Über ąćęłńóśźż", "Test channel"      # letters of several languages, for the font
MEDIA = dict(title=TITLE, author=AUTHOR, playing=1, loading=0, position=60000, duration=600000, live=0, next=1, previous=1)


def media(p, **kw):
    p.say(46, "".join("%s=%s\n" % kv for kv in dict(MEDIA, **kw).items() if kv[1] is not None).encode()); p.settle(150)


def commands(p, since=0): return [dict(l.split("=", 1) for l in c.decode().splitlines()) for c in p.of(37)[since:]]
def film_on(w=748, h=420, **kw):
    """a film of its own shape is up, and the phone has said what it is"""
    p = joined(w, h); media(p, **kw); return p


def show(p, at=None):
    """a tap on the film brings the controls"""
    x, y, w, h = plane_up() or (10, 56, 748, 856)
    tap(*(at or (x + w // 2, y + h // 2))); p.settle(100)


def story_player_hello():
    """the car says in HELLO that it draws the controls; NordJar does not"""
    p = joined(0); wants = p.of(1)[0][11]; check("wants is %d" % (197 if FILMS else 69), wants == (197 if FILMS else 69), wants)


def story_player_page():
    """the controls of a film: a tap, a second tap or 5 s, each button, the slider, the hold that winds"""
    p = joined(748, 420); check("before MEDIA: the picture at the top, as ever", shown() == (10, 56, 748, 420), shown())
    tap(384, 260); p.settle(100); check("and a tap does nothing", not sees("-10 s") and not p.of(37), screen())
    media(p); check("with MEDIA the film is in the middle", p.wait(lambda: shown() == (10, 272, 748, 420), 3000), shown())
    check("no controls yet", not sees("-10 s") and not sees(TITLE), screen())
    p.settings(touch=1); show(p)
    check("a tap on the film: title, author, buttons, times", sees(TITLE) and sees(AUTHOR) and sees("-10 s") and sees("+30 s") and (sees("1:00") or sees("1:01")) and sees("10:00"), screen())
    check("title above the film, buttons below it, and the film has not moved", where(TITLE)[1] < 272 and where("-10 s")[1] > 692 and shown() == (10, 272, 748, 420), (where(TITLE), where("-10 s"), shown()))
    check("no TOUCH goes to the phone", not p.of(34), p.of(34))
    tap(60, 700); p.settle(100); check("a second tap, beside the buttons: hidden", not sees("-10 s") and not p.of(37), screen())
    show(p); p.settle(1000); tap(*map(int, where("-10 s"))); p.settle(100); t = now
    c = commands(p); check("-10 s: one seek, by touch", len(c) == 1 and c[0]["do"] == "seek" and c[0]["by"] == "touch" and 49000 <= int(c[0]["position"]) <= 53500, c)
    check("the new place is shown at once", sees("0:5"), screen())
    n = len(p.of(37)); tap(*map(int, where("+30 s"))); p.settle(100); c = commands(p, n); check("+30 s", len(c) == 1 and c[0]["do"] == "seek" and 80000 <= int(c[0]["position"]) <= 85000, c)
    p.settle(4000); check("still there 4 s after the last touch", sees("-10 s"), screen()); p.settle(1500); check("gone after 5 s", not sees("-10 s"), screen())
    media(p, position=100000, next=0, previous=0); show(p, (384, 130)); y = where("-10 s")[1]
    n = len(p.of(37)); tap(384, int(y)); p.settle(100); c = commands(p, n); check("play/pause in the middle", c == [{"do": "toggle", "by": "touch"}], c)
    p.settle(2500); check("paused: the time stands at once", sees("1:40"), screen())
    n = len(p.of(37)); tap(624, int(y)); tap(144, int(y)); p.settle(100); check("previous and next are not there unless MEDIA says so", not commands(p, n), commands(p, n))
    media(p, position=100000); show(p, (384, 130)) if not sees("-10 s") else None; y = int(where("-10 s")[1])
    n = len(p.of(37)); tap(624, y); p.settle(60); tap(144, y); p.settle(100); check("next, previous", [c["do"] for c in commands(p, n)] == ["next", "previous"], commands(p, n))
    n = len(p.of(37)); bar = int(where("10:00")[1]) - 7; finger(0, 120, bar); advance(100); finger(2, 300, bar); advance(100); finger(2, 384, bar); advance(100); p.settle(100)
    check("a drag on the slider: nothing is sent while the finger is down", not commands(p, n) and sees("5:00"), (commands(p, n), screen()))
    finger(1, 384, bar); p.settle(100); c = commands(p, n); check("let go: one seek there", len(c) == 1 and c[0]["do"] == "seek" and abs(int(c[0]["position"]) - 300000) < 3000, c)
    n = len(p.of(37)); finger(0, *map(int, where("+30 s"))); p.settle(1500); check("held: it winds, nothing is sent yet", not commands(p, n), commands(p, n))
    finger(1, *map(int, where("+30 s"))); p.settle(100); c = commands(p, n); check("let go: one seek, well ahead", len(c) == 1 and c[0]["do"] == "seek" and 305000 < int(c[0]["position"]) < 330000, c)
    n = len(p.of(37)); finger(0, *map(int, where("-10 s"))); p.settle(100); finger(1, -1000, -1000); p.settle(100); check("taken back by the unit: nothing", not commands(p, n), commands(p, n))
    media(p, live=1, duration=0); show(p, (384, 130)) if not sees("Test") else None
    check("live: no slider and no skip", not sees("-10 s") and not sees("10:00") and sees(TITLE), screen())
    media(p, position=30000, playing=1); show(p, (384, 130)) if not sees("-10 s") else None
    a = screen(); p.settle(2000); check("the time runs on between two MEDIA", sees("0:32") or sees("0:33"), (a, screen()))
    media(p, title="", author=""); check("an empty title: no film, no controls, the picture at the top", not sees("-10 s") and p.wait(lambda: shown() == (10, 56, 748, 420), 3000), (shown(), screen()))
    check("no title and no author in the log", not any(w in the_log() for w in ("Testowy", "Za\xc5\xbc", TITLE)), [l for l in results() if "Testowy" in l])


def story_player_tall():
    """a film that leaves no room: smaller in the full view, the whole time"""
    p = film_on(480, 856); check("between the rows of the title and of the buttons", p.wait(lambda: film_rect() == (226, 152, 312, 560), 3000), film_rect())
    show(p); check("the same with the controls", sees("-10 s") and film_rect() == (226, 152, 312, 560), film_rect())
    p.settle(5500); check("and after them", not sees("-10 s") and film_rect() == (226, 152, 312, 560), film_rect())
    check("without a new decoder", len(opens()) == 1, opens())


def story_player_buttons():
    """the buttons of the car: one press, one command"""
    p = joined(748, 420); check("no film: the buttons are not ours", car_button(PLAY) == 0 and not p.of(37))
    media(p); n = 0
    def got(what):
        p.settle(100); c = commands(p, n); return c == [{"do": x, "by": "button"} for x in what]
    check("press and release", car_button(PLAY) == 1 and got(["toggle"]), commands(p, n))
    n = len(p.of(37)); car_button(NEXT); check("next counts when it is let go", got(["next"]), commands(p, n))
    n = len(p.of(37)); car_button(PLAY, (6,)); check("play: a press with no release", got(["toggle"]), commands(p, n))
    p.settle(1000); n = len(p.of(37)); car_button(PLAY, (6,)); check("and the next one counts", got(["toggle"]), commands(p, n))
    p.settle(1000); n = len(p.of(37)); car_button(PREV, (7,)); check("only the release is told", got(["previous"]), commands(p, n))
    p.settle(1000); n = len(p.of(37)); car_button(PLAY, (6,)); car_button(PLAY, (6,), 1); car_button(PLAY, (6,), 1); car_button(PLAY, (7,)); check("a held one that repeats", got(["toggle"]), commands(p, n))
    p.settle(1000); n = len(p.of(37)); [car_button(NEXT, (6,)) for _ in range(5)]; car_button(NEXT, (7,)); check("told again and again without a mark", got(["next"]), commands(p, n))
    n = len(p.of(37)); car_button(NEXT); car_button(NEXT); check("two presses, two commands", got(["next", "next"]), commands(p, n))
    check("another key is not for the app", car_button(0x01000013) == 0)


def story_player_hold():
    """held, next and previous wind the film, as in Senstream: the buttons of the car, those of the page, and a finger on a side of the film"""
    p = film_on(); media(p, position=300000, playing=0); p.settle(200)
    def held(down, up, ms, forward, by, what):
        media(p, position=300000, playing=0); p.settle(100); n = len(p.of(37)); down(); p.settle(ms); a = commands(p, n), sees("-10 s"); up(); p.settle(100); c = commands(p, n)
        ok = len(c) == 1 and c[0]["do"] == "seek" and c[0]["by"] == by
        check(what + ": nothing is sent before it is let go, and the controls are there", not a[0] and a[1], a)
        check(what + ": then one seek", ok and ((302000 < int(c[0]["position"]) < 320000) if forward else (280000 < int(c[0]["position"]) < 298000)), c)
    held(lambda: car_button(NEXT, (6,)), lambda: car_button(NEXT, (7,)), 1200, 1, "button", "the car's next")
    held(lambda: car_button(PREV, (6,)), lambda: car_button(PREV, (7,)), 1200, 0, "button", "the car's previous")
    held(lambda: [car_button(NEXT, (6,)) for _ in range(4)], lambda: car_button(NEXT, (7,)), 1100, 1, "button", "told again and again while it is held")
    show(p) if not sees("-10 s") else None; y = int(where("-10 s")[1])
    held(lambda: finger(0, 624, y), lambda: finger(1, 624, y), 1200, 1, "touch", "the page's next")
    show(p) if not sees("-10 s") else None
    held(lambda: finger(0, 144, y), lambda: finger(1, 144, y), 1200, 0, "touch", "the page's previous")
    show(p) if not sees("-10 s") else None
    n = len(p.of(37)); tap(624, y); p.settle(60); tap(144, y); p.settle(100); check("a tap still changes the film", [c["do"] for c in commands(p, n)] == ["next", "previous"], commands(p, n))
    p.settle(6000); check("the controls go", not sees("-10 s"), screen())
    held(lambda: finger(0, 700, 480), lambda: finger(1, 700, 480), 1200, 1, "touch", "a finger on the right of the film")
    p.settle(6000); held(lambda: finger(0, 60, 480), lambda: finger(1, 60, 480), 1200, 0, "touch", "a finger on the left of the film")
    p.settle(6000); n = len(p.of(37)); finger(0, 384, 480); p.settle(1200); finger(1, 384, 480); p.settle(100); check("in the middle it does not wind", not commands(p, n) and sees("-10 s"), commands(p, n))
    n = len(p.of(37)); finger(0, 700, 480); p.settle(800); finger(1, -1000, -1000); p.settle(300); check("taken back by the unit: the film stays", not commands(p, n), commands(p, n))
    n = len(p.of(37)); car_button(NEXT, (6,)); p.settle(800); media(p, title="Inny film", position=0); p.settle(200); car_button(NEXT, (7,)); p.settle(100); check("another film meanwhile: no seek in it", not [c for c in commands(p, n) if c["do"] == "seek"], commands(p, n))
    media(p, position=300000, playing=0); n = len(p.of(37)); car_button(NEXT, (6,)); p.settle(21000); check("a release that never comes: over after 20 s", len(commands(p, n)) == 1, commands(p, n))
    media(p, live=1, duration=0); p.settle(100); n = len(p.of(37)); car_button(NEXT, (6,)); p.settle(100); check("live: at once, as there is nothing to wind", [c["do"] for c in commands(p, n)] == ["next"], commands(p, n)); car_button(NEXT, (7,)); p.settle(100); check("and once", len(commands(p, n)) == 1, commands(p, n))


def shades():
    """the boxes with a colour at each corner: (x0, y0, x1, y1, brightest)"""
    out, b = [], b"".join(Gl.quads)
    i = 0
    while i + 264 <= len(b):
        v = [struct.unpack_from("<4f4B4f2f", b, i + 44 * k) for k in range(6)]
        if (v[0][8], v[0][9]) == (99, 99) and v[2][:2] == v[3][:2] and v[1][:2] == v[4][:2] and v[0][1] == v[1][1] and v[0][0] == v[2][0]:
            out.append((v[0][0], v[0][1], v[1][0], v[2][1], max(max(c[4:7]) for c in v))); i += 264
        else: i += 44
    return out


def glow(p, rgb=(200, 80, 20), cols=16, rows=9, time_=0):
    p.say(47, struct.pack(">IBB", time_, cols, rows) + bytes(rgb) * (cols * rows)); p.settle(800)


def on_film():
    at = plane_up()
    if not at: return []
    x, y, w, h = at
    return [s for s in shades() if s[4] and s[0] < x + w - 2 and s[2] > x + 2 and s[1] < y + h - 2 and s[3] > y + 2]


def story_player_glow():
    """the colours of the film in the empty place"""
    p = film_on(); check("black where there is no GLOW", not shades(), len(shades()))
    glow(p); s = shades(); check("GLOW: colour above and below the film", s and any(x[3] <= 274 for x in s) and any(x[1] >= 690 for x in s) and max(x[4] for x in s) > 80, (len(s), s[:3]))
    check("darker than the film, and dark at the edges of the app", max(x[4] for x in s) <= 135 and max(x[4] for x in s if x[1] <= 57) < 40, (max(x[4] for x in s), [x[4] for x in s if x[1] <= 57]))
    check("nothing of it on the film", not on_film(), on_film()[:3])
    n = len(s); check("a small number of boxes", n <= 200, n)
    glow(p, (0, 0, 0)); check("black colours: nothing", not shades(), len(shades()))


def story_player_small():
    """the small window: the film plays there, with its controls and a button for the full screen"""
    p = film_on(); place(3); p.wait(lambda: len(p.of(7)) > 1, 4000); p.number = 0; p.frames(12)
    check("the film is in the small window, as large as the free rows", p.wait(lambda: shown() == (28, 499, 704, 396), 3000), shown())
    show(p); check("the same controls, and the film smaller", sees("-10 s") and sees(TITLE) and p.wait(lambda: shown() is not None and shown()[3] == 196, 3000), (shown(), screen()))
    x, y, w, h = plane_up(); check("between title and buttons", y >= 499 + 64 and y + h <= 896 - 136, (x, y, w, h))
    n = len(p.of(37)); tap(*map(int, where("+30 s"))); p.settle(100); check("they work", commands(p, n) and commands(p, n)[0]["do"] == "seek", commands(p, n))
    p.audio(500); check("with sound", loud(peaks(now - 300)), peaks(now - 300)[:10])
    show(p) if not sees("-10 s") else None; tap(714, 531); p.settle(100); check("the button for the full screen", len(full_asked) == 1, (len(full_asked), screen()))
    n = len(p.of(7)); place(4); p.wait(lambda: len(p.of(7)) > n, 4000); p.number = 0; p.frames(12); check("full again", p.wait(lambda: shown() is not None and shown()[2] == 748, 3000), shown())


def story_player_small_fill():
    """fit_small: the film without bars at its sides in the small window"""
    p = film_on(); place(3); check("whole: bars at the sides", p.wait(lambda: shown() == (28, 499, 704, 396), 3000), shown())
    p.settings(fit_small="fill"); check("fill: as wide as the window, at once", p.wait(lambda: shown() == (8, 499, 748, 396), 3000), shown()); n, o = len(p.of(7)), len(opens())
    show(p, (384, 700)); check("beside the controls: the same shape", p.wait(lambda: shown() is not None and shown()[3] == 196 and shown()[2] in (364, 368, 372), 3000), shown())
    p.settle(6000); check("and after them", shown() == (8, 499, 748, 396), shown())
    place(4); check("the full view is as ever", p.wait(lambda: shown() == (10, 272, 748, 420), 3000), shown())
    place(3); check("small again", p.wait(lambda: shown() == (8, 499, 748, 396), 3000), shown()); check("without a new START or decoder", len(p.of(7)) == n and len(opens()) == o, (len(p.of(7)) - n, opens()))
    p.settings(fit_small="whole"); check("and whole again", p.wait(lambda: shown() == (28, 499, 704, 396), 3000), shown())


def story_player_old_phone():
    """a phone that sends no MEDIA: everything as before"""
    p = joined(); glow(p); tap(384, 482); p.settle(200)
    check("the picture where it was, no controls, no glow", shown() == (10, 56, 748, 852) and not sees("-10 s") and not shades() and not p.of(37), (shown(), screen()))
    check("the buttons of the car are not ours", car_button(PLAY) == 0)
    place(3); advance(600); check("the small window as before: no picture", shown() is None and sees("Full screen"), (shown(), screen()))


def story_player_film():
    """film mode: the time that is shown is what is seen, and the colours wait for their picture"""
    p = film_up(1000); f = Film(p); f.play(3000)
    p.say(46, ("title=T\nplaying=1\nposition=%d\nduration=600000\n" % (f.t + 100000)).encode()); f.play(200)
    tap(384, 482); f.play(300); seen = f.t + 100000 - 1000
    check("the buffer is taken off the position", sees("%d:%02d" % (seen // 60000, seen // 1000 % 60)) or sees("%d:%02d" % ((seen - 1000) // 60000, (seen - 1000) // 1000 % 60)), (seen, screen()))
    p.say(47, struct.pack(">IBB", f.t + 200, 1, 1) + bytes((200, 80, 20))); f.play(500); check("GLOW waits for its time", not shades(), len(shades()))
    f.play(1500); check("then it is there", shades(), len(shades()))


def story_player_background():
    """background=1: the tile is hidden, the picture goes, the sound goes on"""
    p = film_on(); p.settings(background=1); p.audio(1000); n = len(p.of(8)); c = len(p.conns); place(2)
    check("STOP for the picture", p.wait(lambda: len(p.of(8)) > n, 3000) and shown() is None, len(p.of(8)) - n)
    t = now; p.audio(3000); check("AUDIO goes on", loud(peaks(t + 500)) and len(peaks(t)) > 250 and len(p.conns) == c, (len(peaks(t)), peaks(t + 500)[:10]))
    check("REPORT goes on", p.report().get("sound") == "on" and p.report().get("picture") == "off", p.report())
    n = len(p.of(7)); place(4); check("back: the picture again", p.wait(lambda: len(p.of(7)) > n, 4000), [t for t, _ in p.got][-9:]); p.number = 0; p.frames(12); check("is up", shown() is not None)
    place(2); p.audio(500); t = now; tell_car(Car.listener, 6, 0); p.settle(1000); check("another app takes the sound while hidden: not at once", Car.exited is None, Car.exited)
    check("the connection is closed after about 8 s", until(lambda: logged("the connection is over: 1"), 12000) and 7900 <= now - t <= 10000, (now - t, the_log()[-600:]))
    p.settle(20000); check("the program stays: hidden, it never ends by itself", Car.exited is None and mark() == b"00" and shown() is None, (Car.exited, mark(), the_log()[-600:]))


REFUSED = "[sound] asked the car for its sound: 1, it is another's"
def story_wish():
    """hidden, and Android Auto+ is refused the sound that it wants for its music: this program stays, and its sound goes on. In a car the display stood still
    each time after it had ended itself, and Android Auto+ did not get the sound"""
    p = film_on() if FILMS else joined(); p.settings(background=1); p.audio(1000); place(2); p.audio(1000)
    for _ in range(3): aa_says(REFUSED); p.audio(2000)
    check("the sound goes on", Car.exited is None and loud(peaks(now - 300)), (Car.exited, peaks(now - 300)[:9]))
    n = len(p.of(7)); place(4); check("back: the picture again", p.wait(lambda: len(p.of(7)) > n, 4000), [t for t, _ in p.got][-9:])


def story_player_hidden_lost():
    """background=0, or NordJar: hidden, and another app takes the sound"""
    p = film_on() if FILMS else joined(); p.audio(1000); place(2); p.settle(500); n = len(p.of(8)); p.settle(4000); check("hidden with the sound still ours: it stays", Car.exited is None and n >= 1, Car.exited)
    tell_car(Car.listener, 6, 0); p.settle(30000); check("another's, for 30 s: it stays", Car.exited is None, the_log()[-600:]); check("nothing left open", mark() == b"00" and shown() is None, mark())
    n, a, c = len(p.of(7)), asked(), len(p.conns); place(4); check("opened again: the phone is asked anew", p.wait(lambda: len(p.conns) > c, 5000), len(p.conns) - c)
    p.settle(300); p.stream(748, 420); p.audio(1000); check("the picture and the sound are there again", len(p.of(7)) > n and asked() > a and loud(peaks(now - 300)), (len(p.of(7)) - n, asked() - a, peaks(now - 300)[:9]))


def story_player_taken_visible():
    """on the screen nothing ends by itself"""
    p = film_on(); p.audio(1000); tell_car(Car.listener, 6, 0); p.settle(5000); check("it stays", Car.exited is None and shown() is not None, Car.exited)


def says_what_to_do():
    return sees("Open another app, then open this one again.") and sees("Homebrew and Android Auto+ do not count.") and not sees("Close app")


def ends_nothing(p, first="No car sound"):
    """a touch where the button was, and one on the words: the app runs on and the picture stays"""
    x, y = where(first); n = len(p.of(8)); tap(int(x), int(y) + 85); p.settle(300)
    check("a touch where the button was ends nothing", Car.exited is None and len(p.of(8)) == n, (Car.exited, the_log()[-900:]))
    tap_on("Open another app"); p.settle(300)
    check("nor does one on the words, and the picture stays", Car.exited is None and len(p.of(8)) == n and plane_up() and plane_up()[3] > 300, (Car.exited, the_log()[-900:]))


def story_player_taken_kept():
    """another app takes the sound on the screen and keeps it: after 10 s the page says so; a short word of the navigation shows nothing"""
    p = film_on() if FILMS else joined(); p.audio(1000); tell_car(Car.listener, 6, 0); p.audio(7000); check("7 s: no words", p.report().get("sound") == "taken" and not sees("No car sound"), (p.report(), screen()))
    p.audio(5000); p.settle(300); check("12 s: said, with what to do, and the picture goes on", sees("No car sound") and says_what_to_do() and plane_up()[3] > 300, (p.report(), screen()))
    ends_nothing(p)
    if FILMS:
        p.settings(call="1"); p.audio(1000); check("not in a call of the phone", not sees("No car sound"), screen())
        p.settings(call="0"); p.audio(11000); check("and again after it", sees("No car sound"), screen())
    n = asked(); p.stream(748, 420); p.audio(3000); check("a new stream asks anew, and the words go", asked() > n and not sees("No car sound"), (asked() - n, p.report(), screen()))


def story_player_refused():
    """the car refuses its sound: words, and no button"""
    Car.sound_free = False; p = film_on() if FILMS else joined(); p.audio(5000); p.settle(1000)
    check("said, with what to do", sees("No car sound") and says_what_to_do(), (p.report(), screen()))
    x, y, w, h = plane_up(); check("the picture goes on, above the words", h > 300 and where("No car sound")[1] > y + h, (x, y, w, h, where("No car sound")))
    check("nothing by itself", Car.exited is None)
    ends_nothing(p)


def story_player_display():
    """title and author on the driver display"""
    p = film_on(); p.settle(1500); d = props.get("dim", [])
    check("told", d and d[-1] == ["Rulla", AUTHOR, "", TITLE], d[-2:])
    media(p, title="", author=""); p.settle(5000); check("and taken away", props["dim"][-1] == ["", "", "", ""], props["dim"][-2:])
    check("not in the log", "Testowy" not in the_log())


def story_player_driving():
    """the rules of a moving car stand"""
    p = film_on(); show(p); moves(); check("the picture away, the page says why, no controls", p.wait(lambda: shown() is None, 2000) and p.wait(lambda: sees("Car is moving") and not sees("-10 s"), 1000), screen())
    n = len(p.of(37)); car_button(PLAY); p.settle(100); check("the button of the car still pauses", commands(p, n) == [{"do": "toggle", "by": "button"}], commands(p, n))
    k = len(Car.writes); p.audio(1000); check("silent", len(Car.writes) <= k + 8, len(Car.writes) - k)
    moves(0); check("back", p.wait(lambda: len(p.of(7)) > 1, 4000)); p.number = 0; p.frames(12); flag("held"); p.frames(40); check("the camera: covered", p.report().get("picture") == "covered", p.report()); flag("held", False)


# ---- part 2: around the film, subtitles, chapters and sponsor parts, speed and like ----
SAID = "First caption çé"


def film_rect(): advance(230); return plane_up()


def say_line(p, text=SAID, begin=0, end=600000):
    p.say(48, struct.pack(">II", begin, end) + text.encode()); p.settle(300)


def colours():
    """all colours of the shaded boxes, as (r, g, b)"""
    b = b"".join(Gl.quads)
    return [tuple(struct.unpack_from("<4B", b, i + 16)[:3]) for i in range(0, len(b) - 43, 44) if struct.unpack_from("<2f", b, i + 20) == (99, 99)]


def story_player_around():
    """black, the light at the edges, the whole grid behind the film, one colour; how bright"""
    p = film_on(); glow(p); best = lambda: max((x[4] for x in shades()), default=0)
    check("before SETTINGS: the light at the edges", best() > 80, best()); edges = shades(); normal = best()
    p.settings(around="black"); check("black: nothing", p.wait(lambda: not shades(), 2000), len(shades())); glow(p); check("and GLOW is not taken", not shades(), len(shades()))
    p.settings(around="edges"); glow(p); p.settings(around_light=20); check("less light", p.wait(lambda: 0 < best() < normal * .5, 2000), (normal, best()))
    p.settings(around_light=0); check("none at 0", p.wait(lambda: not best(), 2000), best())
    p.settings(around="film", around_light=60); glow(p)
    far = lambda: max((x[4] for x in shades() if x[1] <= 57), default=0)
    check("film: the grid behind the film, as bright at the edge of the app", p.wait(lambda: far() > 50, 3000) and best() <= 100, (far(), best()))
    check("never on the film", not on_film(), on_film()[:3])
    p.settings(around="colour", around_colour="804020", around_light=50); check("one dark colour", p.wait(lambda: set(colours()) == {(64, 32, 16)}, 2000), set(colours()))
    check("all around the film", not on_film() and any(x[3] <= 274 for x in shades()) and any(x[1] >= 690 for x in shades()), shades()[:4])
    p.settings(around_colour="nonsense", around="other"); check("what is not a value changes nothing", set(colours()) == {(64, 32, 16)}, set(colours()))


def inks(text):
    """where the letters of a text are, the last time it is written: the ones on top of their edge"""
    return where(text, last=True)


def story_player_subtitle():
    """the text stands under or above the film, never on it, and the film does not jump with each line"""
    p = film_on(); check("in the middle", film_rect() == (10, 272, 748, 420), film_rect())
    media(p, subtitles=2); check("subtitles on: the one other place, the full width", film_rect() == (10, 184, 748, 420), film_rect())
    say_line(p); check("under the film", sees("First caption") and 604 < inks("First caption")[1] < 672, (screen(), film_rect()))
    say_line(p, "another line\nbelow the first"); a, b = inks("another line"), inks("below the")
    check("two lines, and the one before is gone", not sees("caption") and 604 < a[1] < b[1] and film_rect() == (10, 184, 748, 420), (a, b, screen()))
    say_line(p, ""); check("an empty text: nothing, and the film stays", not sees("another") and film_rect() == (10, 184, 748, 420), (screen(), film_rect()))
    say_line(p); show(p); check("the controls have the place first, the text stands above them", sees("-10 s") and sees("First caption") and inks("First caption")[1] < where("-10 s")[1] - 50, (screen(), film_rect()))
    x, y, w, h = film_rect(); check("and under the film", y + h < inks("First caption")[1], (y, h, inks("First caption")))
    p.settle(5500); p.settings(sub_place="above"); say_line(p); check("sub_place=above", inks("First caption")[1] < film_rect()[1], (inks("First caption"), film_rect()))
    p.settings(sub_place="under", sub_size=3, sub_colour="FFFF00", sub_back=2, sub_edge=2)
    say_line(p, "big shapes ñ " * 12); b = b"".join(Gl.quads)
    check("very large and yellow", any(struct.unpack_from("<4B", b, i + 16)[:3] == (255, 255, 0) for i in range(0, len(b) - 43, 44)) and not on_film(), screen()[:200])
    x, y, w, h = film_rect(); check("three rows at most, all under the film", all(c[3] > y + h for c in letters() if c[0] in "ñ") and where("shapes", True)[1] < 912, (y + h, where("shapes", True)))
    p.say(45); p.settle(300); check("FLUSH: the line goes", not sees("shapes"), screen()[:200])
    say_line(p); media(p, subtitles=1); check("subtitles off: the line goes", not sees("caption"), screen())
    check("no text of a subtitle in the log", not any(w in the_log() for w in ("caption", "shapes", "another")), [l for l in results() if "caption" in l])


def story_player_subtitle_tight():
    """no free row: the film is smaller, but only while subtitles are on, and not up and down"""
    p = film_on(480, 856); check("between the rows of the controls", film_rect() == (226, 152, 312, 560), film_rect())
    media(p, subtitles=2); a = film_rect(); check("smaller by the rows of the text", a[3] < 560 and a[3] >= 440, a)
    sizes_ = []
    for text in ("one", "", "two\nthree\nfour", "five"):
        say_line(p, text); sizes_.append(film_rect())
    check("the same with each line", set(sizes_) == {a}, sizes_)
    media(p, subtitles=1); check("off: large again", film_rect() == (226, 152, 312, 560), film_rect())
    media(p, position=1000, subtitles=2); p.wait(lambda: film_rect()[3] < 560, 2000); media(p, title="", author=""); media(p)
    check("another film without them", film_rect()[3] == 560, film_rect())
    media(p, subtitles=2); place(3); p.wait(lambda: len(p.of(7)) > 1, 4000); p.number = 0; p.frames(12); say_line(p, "in the small window")
    x, y, w, h = film_rect(); check("the small window too", y >= 499 and h < 397 and sees("in the small window") and inks("in the small window")[1] > y + h, (x, y, w, h, screen()))
    show(p); x, y, w, h = film_rect(); check("with the controls the text waits, and the film keeps what it can", h >= 150 and not sees("in the small") and sees("+30 s"), (x, y, w, h))


def story_player_subtitle_film():
    """film mode: a line waits for its time, and goes at its end"""
    p = film_up(1000); f = Film(p); f.play(3000)
    p.say(46, b"title=T\nplaying=1\nsubtitles=2\n"); p.say(48, struct.pack(">II", f.t, f.t + 1500) + SAID.encode()); f.play(500)
    check("not before its time", not sees("caption"), screen()); f.play(1000); check("then it is there", sees("First caption"), screen())
    f.play(1800); check("and goes at its end", not sees("caption"), screen())


def story_player_marks():
    """chapters and sponsor parts in the slider, and the name of the chapter"""
    marks = "c 0 About the matter\nc 120000 Second part\ns 300000 360000 sponsor\nc 400000 The end\nrubbish\ns 9 3 intro\n"
    p = film_on(); p.say(49, marks.encode()); p.settle(200); show(p)
    check("the name of the present chapter near the title", sees("About the matter") and where("About")[1] < 272 and not sees("Second"), screen())
    media(p, position=130000); check("the next one when its time comes", sees("Second part") and not sees("About"), screen())
    def lines():
        b = b"".join(Gl.quads); out = []
        for i in boxes(b):
            v0, v1 = struct.unpack_from("<4f4B", b, i), struct.unpack_from("<4f4B", b, i + 5 * 44)
            out.append((v0[0], v0[1], v1[0] - v0[0], v1[1] - v0[1], v0[4:7]))
        return out
    bar = int(where("10:00")[1]) - 7
    green = [l for l in lines() if l[4] == (34, 197, 94)]; check("the sponsor part, green, at its place", len(green) == 1 and abs(green[0][0] - (120 + 528 * .5)) < 6 and abs(green[0][2] - 528 * .1) < 6, green)
    ticks = [l for l in lines() if abs(l[2] - 3) < .5 and abs(l[1] - bar) < 6]; check("a line at each later chapter", len(ticks) == 2, (bar, ticks))
    p.say(49); p.settle(200); check("empty MARKS: none", not sees("Second") and not [l for l in lines() if l[4] == (34, 197, 94)], screen())
    check("no title of a chapter in the log", not any(w in the_log() for w in ("matter", "Second", "The end")), [l for l in results() if "Second" in l])


def story_player_keys_more():
    """the small buttons for subtitles, speed and like, and the speed in the running time"""
    p = film_on(); show(p); check("none unless MEDIA has the key", not sees("Subtitles") and not sees("Like") and not sees("1x"), screen())
    media(p, speed=100, subtitles=0, like=0, position=60000); show(p, (384, 130)) if not sees("-10 s") else None
    check("speed and like; no subtitles when the film has none", sees("1x") and sees("Like") and not sees("Subtitles"), screen())
    media(p, speed=100, subtitles=1, like=0, playing=0); show(p, (384, 130)) if not sees("-10 s") else None
    n = len(p.of(37)); tap_on("Subtitles"); p.settle(100); check("subtitles", commands(p, n) == [{"do": "subtitles", "by": "touch"}], commands(p, n))
    n = len(p.of(37)); tap_on("Like"); p.settle(100); check("like", commands(p, n) == [{"do": "like", "by": "touch"}], commands(p, n))
    n = len(p.of(37)); tap_on("1x"); p.settle(100); check("speed: the next one, shown at once", commands(p, n) == [{"do": "speed", "by": "touch"}] and sees("1.25x"), (commands(p, n), screen()))
    for want in ("1.5x", "2x", "0.75x", "1x"):
        tap_on({"1.5x": "1.25x", "2x": "1.5x", "0.75x": "2x", "1x": "0.75x"}[want]); p.settle(50); check("then " + want, sees(want), screen())
    media(p, speed=200, position=60000, playing=1); show(p, (384, 130)) if not sees("-10 s") else None
    p.settle(3000); check("the time runs on twice as fast", sees("1:06") or sees("1:07"), screen())


def story_player_controls_ms():
    """how long the controls stay"""
    p = film_on(); p.settings(controls_ms=3000); show(p); p.settle(2500); check("there after 2.5 s", sees("-10 s"), screen()); p.settle(900); check("gone after 3 s", not sees("-10 s"), screen())
    p.settings(controls_ms=10000); show(p); p.settle(9000); check("there after 9 s", sees("-10 s"), screen()); p.settle(1500); check("gone after 10 s", not sees("-10 s"), screen())
    p.settings(controls_ms=77); show(p); p.settle(9000); check("no other value", sees("-10 s"), screen())


# ---- part 3: the place of the film stays, no key picture for a change of place, a call, a short loss of the sound ----
def places(): return [l for l in results() if "[fake] place" in l or "[fake] size" in l or "[fake] lift" in l]


def story_player_stays():
    """in the full view the controls come and go and the film does not move at all; subtitles give one other place"""
    for w, h, want in ((748, 420, (10, 272, 748, 420)), (748, 312, (10, 328, 748, 312)), (748, 560, (10, 152, 748, 560))):
        if w == 748 and h == 420: p = film_on(); check("16:9 in the middle", film_rect() == want, film_rect())
        else: p.stream(w, h); check("%dx%d: the full width" % (w, h), p.wait(lambda: film_rect() == want, 3000), film_rect())
        n = len(places())
        for _ in range(3): show(p); seen_it = sees("-10 s") and film_rect() == want; tap(40, 862); p.settle(100)
        check("%dx%d: controls three times, the film does not move once" % (w, h), seen_it and film_rect() == want and len(places()) == n, (film_rect(), places()[n:]))
    p.stream(748, 420); media(p, subtitles=2); a = film_rect(); n = len(places())
    check("subtitles on: one other place, still the full width", a[2:] == (748, 420) and a != (10, 272, 748, 420), a)
    show(p); say_line(p); p.settle(5500); say_line(p, "a\nb\nc"); check("and it stays there with the controls and the lines", film_rect() == a and len(places()) == n, (film_rect(), places()[n:]))
    for size in (0, 2, 3):
        p.settings(sub_size=size); check("size %d: the full width" % size, film_rect()[2:] == (748, 420), film_rect())


def story_player_moves_small():
    """the small window: the controls ten times, playing and paused: the picture is back each time without a new picture of the phone"""
    p = film_on(); place(3); p.wait(lambda: len(p.of(7)) > 0 and shown() is not None, 4000); p.number = max(p.number, 1); p.frames(6)
    n, k, o = len(p.of(7)), len(p.of(4)), len(opens()); check("in the small window, and the decoder is the same one", shown() is not None and shown()[1] >= 499 and o == 1, (shown(), opens()))
    for playing in (1, 0):
        media(p, playing=playing); gone_ = []
        for i in range(5):
            show(p, (384, 700)) if playing else show(p)
            if not p.wait(lambda: shown() is not None and shown()[3] < 250, 2000): gone_.append(("small", i, shown()))
            tap(40, 700); 
            if not p.wait(lambda: shown() is not None and shown()[3] > 250, 2000): gone_.append(("large", i, shown()))
            if playing: p.frames(3)
        check(("playing" if playing else "paused") + ": the picture is there after each change", not gone_, gone_[:4])
    check("no key picture was asked of the phone, no new START, no new decoder", len(p.of(4)) == k and len(p.of(7)) == n and len(opens()) == o, (len(p.of(4)) - k, len(p.of(7)) - n, opens()))
    place(4); check("and full again, without a new picture", p.wait(lambda: shown() == (10, 272, 748, 420), 3000), shown())


def story_player_nav():
    """background=1: a prompt of the navigation takes the sound while the tile is hidden"""
    p = film_on(); p.settings(background=1); p.audio(1000); place(2); p.audio(1000); c = len(p.conns); n = asked()
    tell_car(Car.listener, 6, 0); p.audio(3000); check("lost for 3 s: the connection stays, the app too", Car.exited is None and len(p.conns) == c and p.report().get("car") == "parked", (Car.exited, len(p.conns)))
    check("and the sound is not asked for: that would take it away", asked() == n, asked() - n)
    tell_car(Car.listener, 6, 1); p.audio(1500); t = now; p.audio(1500); check("given back: it plays again", loud(peaks(t)) and len(peaks(t)) > 100 and len(p.conns) == c, (len(peaks(t)), p.report()))
    p.settle(8000); check("and nothing ends later", Car.exited is None)
    tell_car(Car.listener, 6, 0); t = now; p.settle(7000); check("lost for good: not before 8 s", not logged("the connection is over")); check("then the connection is closed, and the app stays", until(lambda: logged("the connection is over: 1"), 5000) and now - t >= 7900 and Car.exited is None, (now - t, Car.exited))


def story_player_call():
    """a call: while it lasts and 10 s after it the hidden tile stays"""
    p = film_on(); p.settings(background=1); p.audio(1000); place(2); p.settle(500); p.settings(call=1); tell_car(Car.listener, 6, 0); p.settle(20000)
    check("a call of 20 s: the connection stays", not logged("the connection is over"), the_log()[-300:])
    p.settings(call=0); t = now; p.settle(8500); check("and 10 s after it", not logged("the connection is over"), the_log()[-300:])
    check("then, still without the sound, it is closed, and the app stays", until(lambda: logged("the connection is over: 1"), 5000) and now - t >= 9500 and Car.exited is None, (now - t, Car.exited))


def story_player_tap_in_call():
    """a tap while another has the sound does not take it back"""
    p = film_on(); p.audio(1000); tell_car(Car.listener, 6, 0); p.audio(500); n = asked()
    for i in range(3): show(p); p.settle(200); tap(40, 862); p.settle(200)
    media(p, subtitles=2); p.settle(500); media(p, subtitles=1); p.audio(500)
    check("not asked for again", asked() == n and p.report().get("sound") == "taken", (asked() - n, p.report()))


def story_player_display_lost():
    """another source has the sound: the driver display is its own"""
    p = film_on(); p.audio(1000); p.settle(1500); tell_car(Car.listener, 6, 0); p.settle(500); n = len(props.get("dim", [])); media(p, title="", author=""); p.settle(4000); p.conns[-1].shutdown(2); p.settle(4000)
    check("no empty text to the driver display", not [d for d in props["dim"][n:] if not d[3]], props["dim"][n:])


def frames_drawn(p, ms=2000):
    n, last = 0, Gl.quads
    for _ in range(ms // 20):
        time.sleep(.001); advance(20)
        if Gl.quads is not last: n, last = n + 1, Gl.quads
    return n


def story_player_redraw():
    """the small window with a refused sound, and the controls: the page is not drawn without stop"""
    Car.sound_free = False; p = film_on(); place(3); p.wait(lambda: shown() is not None, 4000); p.frames(6); p.audio(5000); p.settle(1000)
    check("the small window has both lines", sees("Open another app, then open this one again.") and sees("Homebrew and Android Auto+ do not count."), screen())
    show(p); p.settle(300); n = frames_drawn(p); check("at most a few pictures of the page in 2 s", n <= 12, n)


def story_player_no_output():
    """the output cannot be opened: that is not another app's doing"""
    Car.refuse = "all"; p = film_on(); p.audio(3000); p.settle(1000)
    check("its own words", sees("Could not open the sound output") and not sees("another app has it") and says_what_to_do(), screen())
    ends_nothing(p, "Could not open")
    check("and it is not a lost sound", Car.exited is None); place(2); p.settle(12000); check("hidden: it does not end itself", Car.exited is None, Car.exited)


def story_player_small_again():
    """the link breaks while the app is in the small window: it connects again there, and a film that opens there has its full size in the full view"""
    p = film_on(); place(3); p.settle(1000); n = len(p.of(1)); p.conns[-1].shutdown(2); check("a new connection", p.wait(lambda: len(p.of(1)) > n, 9000), len(p.of(1)) - n)
    h = p.of(1)[-1]; check("HELLO with the place of the full view", struct.unpack(">2H", h[6:10]) == (748, 856), h[:12])
    p.settle(500); check("CAPS with it too", p.caps().get("place") == "748x856", p.caps()); p.stream(748, 420, 0); media(p); p.number = 0; p.frames(12)
    check("and the film plays in the small window", p.wait(lambda: shown() is not None and shown()[1] >= 499, 4000), (shown(), screen()))
    place(4); p.frames(12); check("in the full view it is as large as ever", p.wait(lambda: shown() is not None and shown()[2:] == (748, 420), 4000), (shown(), opens()[-1]))


def cut(p):
    try: p.conns[-1].shutdown(2)
    except OSError: pass                               # the car has closed it


def story_player_hidden_music():
    """the link breaks under hidden music: it connects again and plays on. Not once the sound is another's"""
    p = film_on() if FILMS else joined(); p.settings(background=1); p.audio(1000); place(2); p.audio(1000)
    n = len(p.of(1)); cut(p); check("hidden, the link breaks: a new connection", p.wait(lambda: len(p.of(1)) > n, 9000), len(p.of(1)) - n)
    h = p.of(1)[-1]; check("HELLO with the place of the full view", struct.unpack(">2H", h[6:10]) == (748, 856), h[:12])
    p.settle(500); p.settings(background=1); w = len(Car.writes); p.audio(1500); check("and the music is heard", loud(peaks(now - 300)) and len(Car.writes) > w + 50, (len(Car.writes) - w, p.report()))
    n = len(p.of(1)); cut(p); p.wait(lambda: len(p.of(1)) > n, 9000); p.settle(500); n = len(p.of(1)); cut(p)
    check("broken again before the phone has said a word: once more", p.wait(lambda: len(p.of(1)) > n, 9000), len(p.of(1)) - n)
    p.settle(500); p.settings(background=1); p.audio(500); tell_car(Car.listener, 6, 0); p.settle(500); n = len(p.of(1)); cut(p); p.settle(10000)
    check("the sound is another's: no new connection", len(p.of(1)) == n, len(p.of(1)) - n); check("and the app stays", Car.exited is None)


def story_player_hidden_alone():
    """the phone is gone under hidden music: tries at growing distances, the networks said once, and after 10 minutes no more"""
    p = film_on() if FILMS else joined(); p.settings(background=1); p.audio(1000); place(2); p.audio(1000)
    tries = lambda: sum(c[0] == "connect" for c in Net.calls)
    p.l.shutdown(2); p.l.close(); n = tries(); cut(p); advance(60000); k = tries() - n
    check("a minute: a few tries, not thirty", 3 <= k <= 6, k)
    advance(600000); n = tries(); advance(120000); check("after 10 minutes it is given up", tries() == n and logged("it is given up"), tries() - n)
    w = sum("[net] network of kind" in l for l in results()); check("the networks are not written at each try", w <= 4, w)
    check("and the app stays", Car.exited is None)


def story_sound_given():
    """the car refuses its sound, and gives it later"""
    Car.sound_free = False; p = film_on() if FILMS else joined(); p.audio(3000); p.settle(500); n = asked(); w = len(Car.writes)
    check("refused: silent", not Car.writes and p.report().get("sound") == "refused", p.report())
    Car.sound_free = True; tell_car(Car.listener, 6, 1); p.audio(1500); check("the car gives it: heard, and not asked for again", len(Car.writes) > 50 and loud(peaks(now - 300)) and p.report().get("sound") == "on" and asked() == n, (len(Car.writes), p.report(), asked() - n))


def story_link_silent():
    """one line for each silence of the link above 150 ms while a stream runs, at most one a second"""
    lines = lambda: [l for l in results() if "the link was silent" in l]
    if FILMS:                                          # a paused film is silent: games only
        p = film_on(); advance(600); p.frames(5); check("films: no line", not lines(), lines()); return
    p = joined(); p.frames(60); n = len(lines()); p.frames(60); check("no line for a stream that runs", len(lines()) == n, lines())
    advance(250); p.frames(10); check("a silence of 250 ms is said, with its length", len(lines()) == n + 1 and 240 <= int(lines()[-1].split("silent for ")[1].split()[0]) <= 400, lines())
    advance(250); p.frames(5); check("a second one within a second is not", len(lines()) == n + 1, lines())
    p.frames(60); advance(250); p.frames(5); check("a later one is, with the time since the last", len(lines()) == n + 2 and 2000 <= int(lines()[-1].split(", ")[1].split()[0]) <= 6000, lines())
    p.stream(0, 0); advance(600); p.settle(200); check("no stream: no line", len(lines()) == n + 2, lines())


def story_sizes():
    """the sizes that CAPS offers, each on the video plane; and one that only an older phone sends"""
    p = joined(); p.settle(300); c = p.caps().get("sizes", "")
    if FILMS:
        check("films: the sizes are as before", c == "896x1024,896x960,1280x720,1280x640,960x540,736x416", c); return
    check("only the shape 7:8, the largest first", c == "896x1024,784x896,748x856,672x768,560x640,448x512", c)
    for size in c.split(",") + ["1280x720"]:
        w, h = map(int, size.split("x")); p.stream(w, h)
        check(size + ": on the screen", p.wait(lambda: shown() is not None, 4000) and opens()[-1].startswith("open " + size + " ") and not p.of(35), (opens()[-1], shown(), p.of(35)))




globals()["story_" + STORY.replace("app_ends_hidden", "app_ends").replace("game_film_30", "game_film")]()
check("nothing is drawn where the picture hides it", not Plane.hidden, Plane.hidden)
check("no error of the program's own", (STORY in ("crash", "shared_log") or "[crash]" not in the_log()) and "lines lost" not in the_log())
sys.exit("%d checks failed" % len(fails) if fails else 0)
