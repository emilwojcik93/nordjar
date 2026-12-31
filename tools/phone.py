#!/usr/bin/env python3
"""A stand-in for the phone: the phone side of "The car as a display" in docs/PROTOCOL.md. For a test in a car without the Android app, and for
tests on a computer. Python 3.9 or later, nothing else to install.

  python tools/phone.py                          listens on port 47800, plays content/measure/896x1024.pic in a loop and a tone
  python tools/phone.py --size 1280x720 --channels 8 --overlay "hello" --driving --touch
  python tools/phone.py --port 47810 --film 1500 --sound-moving --holes 0.3,0.6,1.0 --flush 20     a film for Rulla, with a bad link

The car looks for a phone at the address of its gateway, so run it on the device that gives the car its network. It lets every car in: use it only
in a network that you control. SPDX-License-Identifier: GPL-3.0-or-later"""
import argparse
import array
import math
import os
import socket
import struct
import sys
import threading
import time

CLIPS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "content", "measure")
SIZES = [(748, 856), (896, 1024), (1280, 720)]           # the clips there are, the fallback order after CANNOT
HELLO, ACK, WANT_KEY, PING, START, STOP, READY, CONFIG, FRAME, PONG = 1, 3, 4, 5, 7, 8, 16, 17, 18, 19
CAPS, REPORT, TOUCH, CANNOT, LOG, SETTINGS, OVERLAY, AUDIO, STATE, FLUSH = 32, 33, 34, 35, 36, 40, 41, 42, 43, 45
EVERY = 3                                                # seconds from one hole to the next


def clip(path):
    """the pictures of a .pic file (length, access unit; the first is a key frame) and its SPS and PPS"""
    data, units, at = open(path, "rb").read(), [], 0
    while at < len(data):
        n = struct.unpack_from(">I", data, at)[0]
        units.append(data[at + 4:at + 4 + n]); at += 4 + n
    config = b"".join(b"\0\0\0\1" + u.rstrip(b"\0") for u in units[0].split(b"\0\0\1") if u and u[0] & 31 in (7, 8))
    return units, config


def tone(channels):
    """10 ms: each channel its own pitch, so that each speaker can be told"""
    return lambda at: array.array("h", (int(5000 * math.sin(2 * math.pi * (300 + 100 * c) * (at + i) / 48000)) for i in range(480) for c in range(channels))).tobytes()


class Car:
    def __init__(self, c, a):
        self.c, self.a, self.lock = c, a, threading.Lock()
        self.size, self.playing, self.alive, self.first = a.size, False, True, True
        self.streams = 0
        self.zero, self.waiting = time.monotonic(), []   # the one clock of FRAME and AUDIO; what a hole holds back

    def say(self, t, p=b"", flags=0):
        with self.lock: self.c.sendall(struct.pack(">BBHI", t, flags, 0, len(p)) + p)

    def ms(self, at): return int((at - self.zero) * 1000) & 0xFFFFFFFF

    def media(self, t, p, flags=0):
        """a FRAME or an AUDIO: in a hole it waits, then all goes at once, as TCP does it"""
        with self.lock:
            self.waiting.append(struct.pack(">BBHI", t, flags, 0, len(p)) + p)
            holes, since = self.a.holes, time.monotonic() - self.zero
            n = int(since // EVERY)
            if holes and n and since - n * EVERY < holes[(n - 1) % len(holes)]: return
            self.c.sendall(b"".join(self.waiting))
            self.waiting.clear()

    def seek(self):
        """as after a seek: FLUSH, then the film again from a key picture"""
        while self.alive:
            time.sleep(self.a.flush)
            try:
                with self.lock:
                    self.waiting.clear()
                    self.c.sendall(struct.pack(">BBHI", FLUSH, 0, 0, 0))
                    self.streams += 1
            except OSError: return

    def ready(self):
        w, h = self.size or (0, 0)
        self.playing = False
        self.say(READY, struct.pack(">BB6H", 1, self.a.fps, w, h, 0, w, 0, h))
        self.say(STATE, bytes([2 if w else 0]))
        self.streams += 1

    def pictures(self):
        no = 0
        try:
            while self.alive:
                if not self.playing: time.sleep(.01); continue
                run, size = self.streams, self.size
                units, config = clip(os.path.join(CLIPS, "%dx%d.pic" % size))
                self.say(CONFIG, config)
                due, k = time.monotonic(), 0
                while self.alive and self.playing and run == self.streams:
                    no += 1
                    self.media(FRAME, struct.pack(">II", no, self.ms(due)) + units[k], int(k == 0))
                    k = (k + 1) % len(units)
                    due += 1 / self.a.fps
                    time.sleep(max(0, due - time.monotonic()))
        except OSError: pass

    def sound(self):
        make, due, at = tone(self.a.channels), time.monotonic(), 0
        try:
            while self.alive:
                if self.size and self.streams > 1:       # with the stream, and it does not wait for START
                    self.media(AUDIO, struct.pack(">IBBH", self.ms(due), self.a.channels, 0, 480) + make(at))
                at += 480; due += .01
                time.sleep(max(0, due - time.monotonic()))
        except OSError: pass

    def serve(self):
        f = self.c.makefile("rb")
        try:
            while True:
                h = f.read(8)
                if len(h) < 8: break
                t, _, _, n = struct.unpack(">BBHI", h)
                p = f.read(n)
                if t == HELLO:
                    if len(p) < 28 or p[:4] != b"IHUC": break
                    w, hh, fps, wants = struct.unpack(">2HBB", p[6:12])
                    print("HELLO place %dx%d, %d a second, wants %d" % (w, hh, fps, wants))
                    self.say(READY, struct.pack(">BB6H", 1, 0, 0, 0, 0, 0, 0, 0))
                    self.streams = 1
                    a = self.a
                    self.say(SETTINGS, ("driving=%d\nhush=1\nfit=%s\nsound_delay=%d\noverlay=%d\ntouch=%d\nlog=%d\nif_unknown=%s\nafter_crash=%s\n" % (a.driving, a.fit, a.sound_delay, 0 if a.overlay is None else min(3, a.overlay.count("\\n") + 1), a.touch, a.log, "parked" if a.no_questions else "ask", "go" if a.no_questions else "ask") + "film_buffer=%d\nsound_moving=%d\n" % (a.film, a.sound_moving)).encode())
                    self.say(STATE, b"\0")
                    threading.Thread(target=self.pictures, daemon=True).start()
                    if not a.no_sound: threading.Thread(target=self.sound, daemon=True).start()
                    if a.flush: threading.Thread(target=self.seek, daemon=True).start()
                elif t == CAPS:
                    print("CAPS\n  " + p.decode("utf-8", "replace").strip().replace("\n", "\n  "))
                    if self.first:
                        self.first = False
                        self.ready()
                        if self.a.overlay is not None: self.say(OVERLAY, self.a.overlay.replace("\\n", "\n").encode()[:200])
                elif t == REPORT: print("REPORT " + " ".join(p.decode("utf-8", "replace").split()))
                elif t == LOG: print("\n".join("LOG " + l for l in p.decode("utf-8", "replace").split("\n")))
                elif t == TOUCH and n == 6: print("TOUCH finger %d phase %d at %d,%d" % struct.unpack(">BBHH", p))
                elif t == CANNOT and n >= 4:
                    size = struct.unpack(">2H", p[:4])
                    print("CANNOT %dx%d: %s" % (*size, p[4:].decode("utf-8", "replace")))
                    after = SIZES[SIZES.index(size) + 1:] if size in SIZES else []
                    self.size = after[0] if after else None
                    self.ready()
                elif t == START: self.playing = True
                elif t == STOP: self.playing = False
                elif t == PING: self.say(PONG, p)
        except OSError: pass
        self.alive = False
        self.c.close()
        print("the car is gone")


def main():
    def size(s):
        v = tuple(map(int, s.split("x")))
        if v not in SIZES: raise argparse.ArgumentTypeError("one of " + ", ".join("%dx%d" % x for x in SIZES))
        return v
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=47800)
    p.add_argument("--size", type=size, default=(896, 1024), help="the clip: 748x856, 896x1024 or 1280x720")
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--channels", type=int, default=2, choices=range(1, 9), help="of the tone")
    p.add_argument("--no-sound", action="store_true")
    p.add_argument("--overlay", help="text for the strip under the picture; up to three lines, parted by \\n")
    p.add_argument("--fit", default="whole", choices=("whole", "some", "fill", "stretch"))
    p.add_argument("--sound-delay", type=int, default=60)
    p.add_argument("--driving", action="store_true", help="the picture stays while the car moves: for a passenger only")
    p.add_argument("--film", type=int, default=0, metavar="MS", help="film mode: the car holds this much (film_buffer)")
    p.add_argument("--sound-moving", action="store_true", help="the sound goes on while the car moves (sound_moving)")
    p.add_argument("--holes", type=lambda s: [float(x) for x in s.split(",")], default=[], help="seconds of nothing, one each %d seconds, in turn" % EVERY)
    p.add_argument("--flush", type=float, default=0, metavar="S", help="each S seconds a FLUSH, as after a seek")
    p.add_argument("--touch", action="store_true", help="the car sends TOUCH")
    p.add_argument("--log", action="store_true", help="the car sends the lines of its log, and they are printed")
    p.add_argument("--no-questions", action="store_true", help="the car asks nothing: no word of the car counts as parked, and no question after a crash")
    a = p.parse_args()
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", a.port)); s.listen(1)
    print("waiting for a car on port %d" % s.getsockname()[1])
    while True:
        c, _ = s.accept()
        c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        Car(c, a).serve()                                # one car at a time


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    try: main()
    except KeyboardInterrupt: pass
