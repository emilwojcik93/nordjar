"""tools/phone.py against a pretend car, on this computer. python tests/phone_test.py   SPDX-License-Identifier: GPL-3.0-or-later"""
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = 0


def check(what, ok, detail=""):
    global fails
    print(("ok    " if ok else "FAIL  ") + what + ("" if ok else "  -> %s" % (detail,)))
    fails += not ok


printed = []
phone = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "tools", "phone.py"), "--port", "0", "--channels", "6", "--overlay", "a line", "--touch", "--log"], stdout=subprocess.PIPE, text=True)
try:
    port = int(re.search(r"port (\d+)", phone.stdout.readline())[1])
    c = socket.create_connection(("127.0.0.1", port), 5); c.settimeout(5); f = c.makefile("rb")
    say = lambda t, p=b"": c.sendall(struct.pack(">BBHI", t, 0, 0, len(p)) + p)
    got = []

    def read(until, seconds=5):
        end = time.time() + seconds
        while time.time() < end and not until():
            h = f.read(8); t, flags, _, n = struct.unpack(">BBHI", h); got.append((t, flags, f.read(n), time.time()))
        return until()
    of = lambda t: [g for g in got if g[0] == t]

    say(1, b"IHUC" + struct.pack(">HHHBB", 1, 748, 856, 60, 69) + bytes(16) + b"Volvo NordJar")
    check("READY with width 0, then SETTINGS and STATE", read(lambda: of(16) and of(40) and of(43)) and struct.unpack(">BB", of(16)[0][2][:2]) == (1, 0) and of(16)[0][2][2:6] == bytes(4) and b"touch=1" in of(40)[0][2] and b"overlay=1" in of(40)[0][2] and b"log=1" in of(40)[0][2] and b"if_unknown=ask\nafter_crash=ask" in of(40)[0][2] and of(43)[0][2][0] == 0, got)
    say(32, b"app=0.8.0\nplace=748x856\n"); say(5, b"1234")
    check("PONG", read(lambda: of(19)) and of(19)[0][2] == b"1234", of(19))
    check("after CAPS: a stream", read(lambda: len(of(16)) > 1) and struct.unpack(">2H", of(16)[-1][2][2:6]) == (896, 1024), of(16))
    check("sound does not wait for START", read(lambda: of(42)) and of(42)[0][2][4] == 6 and len(of(42)[0][2]) == 8 + 480 * 6 * 2 and not of(18), [g[0] for g in got])
    say(36, b"one\ntwo")
    for _ in range(40):
        printed.append(phone.stdout.readline().rstrip())
        if printed[-1] == "LOG two": break
    check("--log: the lines of the car are printed", printed[-2:] == ["LOG one", "LOG two"], printed)
    say(7)
    check("CONFIG, then pictures from a key frame", read(lambda: len(of(18)) >= 30) and of(17) and of(18)[0][1] & 1 and of(18)[0][2][:4] == struct.pack(">I", 1) and b"\0\0\1\x67" in of(17)[0][2], [g[:2] for g in got][:20])
    d = of(18)[29][3] - of(18)[0][3]; check("about 60 a second", 0.3 < d < 0.8, d)
    check("OVERLAY", of(41) and of(41)[0][2] == b"a line", of(41))
    say(35, struct.pack(">2H", 896, 1024) + b"no")
    check("CANNOT: the next size of the clips", read(lambda: struct.unpack(">2H", of(16)[-1][2][2:6]) == (1280, 720)), of(16))
    say(33, b"shown=58\nsound=on\n"); say(34, struct.pack(">BBHH", 0, 0, 100, 200))
    time.sleep(.3); c.close()
    c = socket.create_connection(("127.0.0.1", port), 5); c.settimeout(5); f = c.makefile("rb"); got.clear()
    say(1, b"IHUC" + struct.pack(">HHHBB", 1, 748, 856, 60, 69) + bytes(16) + b"Volvo NordJar")
    check("the car comes again", read(lambda: of(16)), got)
    c.close()
finally:
    phone.kill()
    out = "\n".join(printed) + "\n" + phone.stdout.read()
# a film: time stamps on one clock, holes of 0.3, 0.6 and 1.0 s with nothing lost, FLUSH
film = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "tools", "phone.py"), "--port", "0", "--fps", "30", "--film", "1500", "--sound-moving", "--holes", "0.3,0.6,1.0", "--flush", "11.5"], stdout=subprocess.PIPE, text=True)
try:
    port = int(re.search(r"port (\d+)", film.stdout.readline())[1])
    threading.Thread(target=film.stdout.read, daemon=True).start()
    c = socket.create_connection(("127.0.0.1", port), 5); c.settimeout(5); f = c.makefile("rb")
    got.clear()
    say(1, b"IHUC" + struct.pack(">HHHBB", 1, 748, 856, 60, 69) + bytes(16) + b"Volvo Rulla")
    check("film_buffer and sound_moving in SETTINGS", read(lambda: of(40)) and b"film_buffer=1500\nsound_moving=1" in of(40)[0][2], of(40))
    say(32, b"app=0.1.0\n"); read(lambda: len(of(16)) > 1); say(7)
    end = time.time() + 13
    read(lambda: time.time() > end, 14)
    cut = next((i for i, g in enumerate(got) if g[0] == 45), len(got))
    sounds, pictures = [g for g in got[:cut] if g[0] == 42], [g for g in got[:cut] if g[0] == 18]
    st, pt = [struct.unpack(">I", g[2][:4])[0] for g in sounds], [struct.unpack(">I", g[2][4:8])[0] for g in pictures]
    check("sound without a hole in its times, also over the holes of the link", len(st) > 900 and all(9 <= b - a <= 11 for a, b in zip(st, st[1:])), (len(st), [b - a for a, b in zip(st, st[1:]) if not 9 <= b - a <= 11][:5]))
    check("pictures on the same clock", len(pt) > 250 and abs(pt[0] - st[0]) < 500 and abs(pt[-1] - st[-1]) < 100, (len(pt), pt[:1], st[:1], pt[-1:], st[-1:]))
    holes = [round(b[3] - a[3], 2) for a, b in zip(sounds, sounds[1:]) if b[3] - a[3] > .2]
    check("holes of 0.3, 0.6 and 1.0 s", len(holes) == 3 and all(abs(h - w) < .15 for h, w in zip(holes, (.3, .6, 1.0))), holes)
    after = got[cut + 1:]
    check("FLUSH, then CONFIG and a key picture", cut < len(got) and [g[0] for g in after if g[0] in (17, 18)][:2] == [17, 18] and next(g for g in after if g[0] == 18)[1] & 1, [g[0] for g in after][:10])
    c.close()
finally:
    film.kill()
for w in ("CAPS", "app=0.8.0", "REPORT", "shown=58", "TOUCH", "CANNOT 896x1024"):
    check("prints " + w, w in out, out[-900:])
sys.exit(fails != 0)
