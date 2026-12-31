"""makes content/measure/WxH.pic, the pictures of the self-test (src/measure.c) and of tools/phone.py: python3 tools/make_measure.py. Needs ffmpeg with libx264.
A file: for each picture its length (4 bytes, the highest first) and the picture with its start codes. The first one is whole, so a file can begin anew.
SPDX-License-Identifier: GPL-3.0-or-later"""
import os, struct, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "..", "content", "measure"); COUNT = 60
SIZES = [(748, 856), (896, 1024), (1280, 720)]

def pictures(data):                                     # x264 puts an access unit delimiter (type 9) before each picture
    at, i = [], data.find(b"\0\0\0\1\x09")
    while i >= 0: at.append(i); i = data.find(b"\0\0\0\1\x09", i + 5)
    return [data[a:b] for a, b in zip(at, at[1:] + [len(data)])]

os.makedirs(OUT, exist_ok=True)
for w, h in SIZES:
    # as a game: all of it moves, with fine detail; one reference, no B pictures, as the phone and the computer send it
    src = "testsrc2=s=%dx%d:r=60,noise=alls=6:allf=t" % (w, h)
    rate = max(1500, w * h * 60 * 7 // 100000)          # 0.07 bit a point: 2.7 Mbit/s at 748x856 and 60 a second
    cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", src, "-frames:v", str(COUNT), "-pix_fmt", "yuv420p", "-c:v", "libx264", "-profile:v", "baseline", "-level", "4.0", "-preset", "slow",
           "-b:v", "%dk" % rate, "-maxrate", "%dk" % rate, "-bufsize", "%dk" % (rate // 3), "-x264-params", "ref=1:bframes=0:keyint=600:scenecut=0:aud=1:slices=1:repeat-headers=1", "-bsf:v", "filter_units=remove_types=6", "-f", "h264", "-"]
    got = pictures(subprocess.run(cmd, check=True, capture_output=True).stdout)
    assert len(got) == COUNT, (w, h, len(got))
    with open(os.path.join(OUT, "%dx%d.pic" % (w, h)), "wb") as f:
        for p in got: f.write(struct.pack(">I", len(p)) + p)
    print("%dx%d: %d pictures, %d kB, %d kbit/s at 60 a second, the first %d kB" % (w, h, len(got), sum(map(len, got)) // 1024, sum(map(len, got)) * 8 * 60 // COUNT // 1000, len(got[0]) // 1024))
