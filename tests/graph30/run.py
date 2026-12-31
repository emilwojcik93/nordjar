#!/usr/bin/env python3
"""graph30.c, the picture on the unit's video plane, built for the PC and run against stand-ins for the unit's filters and its display.
Needs ziglang and, not on Windows, wine. With wine the three checks in WINE fail with any version of the file; on Windows they pass. They are
accepted under wine only. Not two at the same time on one Windows: the events have names.
python run.py [graph30.c ...]     without names: src/graph30.c of this repository"""
import os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
T = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(os.path.dirname(T))
files = [os.path.abspath(f) for f in sys.argv[1:]] or [os.path.join(REPO, "src", "graph30.c")]
WINE = set() if os.name == "nt" else {"the number of the newest picture shown", "the camera has the display: held, and the mode is left alone",
                                      "the display is back: what was left is hidden, and it is free"}
tmp = tempfile.mkdtemp()


def build(i):
    exe = os.path.join(tmp, "t%d.exe" % i)
    subprocess.check_call([sys.executable, "-m", "ziglang", "cc", "-target", "x86-windows-gnu", "-O1", "-w", "-I", os.path.join(T, "host30"), "-I", os.path.dirname(files[i]),
                           "-I", os.path.join(os.path.dirname(os.path.dirname(files[i])), "core"), '-DAPP_VERSION="test"', '-DSUBJECT="%s"' % files[i], "-DOPEN_H=%d" % (840 if "int dw, int dh)" in open(files[i]).read() else 856), os.path.join(T, "graph30_test.c"), "-o", exe] + (["-DTOLD_WIDTH"] if "told_for" in open(files[i]).read() else []))
    return exe


def run(job):
    exe, part = job                                    # each with a Windows of its own: the events have names, and two runs side by side would hear each other
    env = dict(os.environ, WINEDEBUG="-all", WINEPREFIX=os.path.join(tmp, "windows-" + os.path.basename(exe) + "".join(part)))
    if os.name != "nt": subprocess.run(["wine", "wineboot", "-i"], env=env, capture_output=True)
    return subprocess.run(([] if os.name == "nt" else ["wine"]) + [exe] + part, env=env, capture_output=True, text=True)


# OPEN_H: graph30_open here takes the size on the screen (dw, dh). Another copy takes the place, 748x856, and makes 748x840 of it.
exes = [build(i) for i in range(len(files))]
jobs = [(e, p) for e in exes for p in ([], ["camera"])]; bad = 0
with ThreadPoolExecutor(1 if os.name == "nt" else 6) as pool:
    for (e, p), r in zip(jobs, pool.map(run, jobs)):
        out = r.stdout.splitlines(); fails = [l for l in out if l.startswith("FAIL")]; n = sum(l.startswith("ok") for l in out)
        new = [l for l in fails if l[4:].strip() not in WINE]
        whole = any(re.fullmatch(r"\d+ checks, %d failed" % len(fails), l) for l in out)      # no summary: it died on the way
        bad += bool(new) or not n or not whole or r.returncode != bool(fails)
        print("%s %-6s ok %d, failed %d (%d known under wine), exit %d" % (os.path.relpath(files[exes.index(e)], REPO), (p or ["all"])[0], n, len(fails), len(fails) - len(new), r.returncode)); print("".join("  " + l + "\n" for l in fails), end="")
        if not whole: print("  it did not get to its end\n" + r.stdout[-600:] + r.stderr[-600:])
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(bad != 0)
