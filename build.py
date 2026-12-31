#!/usr/bin/env python3
"""Build NordJar for the Sensus head unit.

  python build.py package    build/pkg: the app folder as it sits on the unit
  python build.py package --fake    for the emulator (tests/): build-fake/, with a stand-in for the video plane
  --films with any of these: Rulla, the package for films, with the values of films.conf (build-films/, build-fake-films/)
  python build.py car [XX]   the same, then build/car: a VBF for a USB stick; XX = version letters, higher than those of the one that is
                             in the car. Left out: those of the release, which follow from Version in app.conf

Needs Python 3.9 or later and `pip install ziglang` (zig is the compiler, linker and archiver)."""
import glob
import os
import re
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ihu"))
import manifest  # noqa: E402
import toolchain  # noqa: E402

FAKE = "--fake" in sys.argv                         # for the tests: the video plane is a stand-in
if FAKE: sys.argv.remove("--fake")
FILMS = "--films" in sys.argv
if FILMS: sys.argv.remove("--films")
SDK, SRC, CORE = os.path.join(HERE, "ihu", "openihu"), os.path.join(HERE, "src"), os.path.join(HERE, "core")
OUT = os.path.join(HERE, ("build-fake" if FAKE else "build") + ("-films" if FILMS else ""))
CONF = manifest.read_conf(os.path.join(HERE, "app.conf"))
if FILMS: CONF.update(manifest.read_conf(os.path.join(HERE, "films.conf")))
LICENCES = [("openihu", os.path.join("ihu", "openihu", "LICENSE"))]


def build_id():
    """the commit that is built, short; BUILD_ID sets another"""
    if os.environ.get("BUILD_ID"): return os.environ["BUILD_ID"]
    r = subprocess.run(["git", "-C", HERE, "rev-parse", "--short=7", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip() if not r.returncode else "unknown"


def program():
    out = os.path.join(OUT, "ihu")
    os.makedirs(out, exist_ok=True)
    tc = toolchain.Ihu(SDK, out)
    tc.imports("coredll", [os.path.join(SDK, "spec", "coredll.spec"), os.path.join(HERE, "ihu", "coredll_auto.spec")])
    tc.cxx_imports("qt", os.path.join(SRC, "qt.imports"))
    # -Wframe-larger-than: the unit hands out a stack page by page, see touch_stack in src/log.c
    flags = tc.cflags + ["-ffile-prefix-map=%s=." % HERE, "-I", os.path.join(HERE, "ihu", "libc"), '-DAPP_VERSION="%s"' % CONF["VersionName"], '-DBUILD_ID="%s"' % build_id(), "-Wall", "-Wextra"] + (["-DFAKE_PLANE"] if FAKE else []) + (["-DFILMS"] if FILMS else [])
    jobs = []
    sources = glob.glob(os.path.join(CORE, "*.c")) + [f for f in glob.glob(os.path.join(SRC, "*.c*")) if not (FAKE and f.endswith("graph30.c"))]
    for f in sorted(sources + ([os.path.join(HERE, "tests", "fake_plane.c")] if FAKE else [])):
        cmd = tc.cxx + flags + tc.cxxflags if f.endswith(".cpp") else tc.cc + flags
        jobs.append((cmd + ["-Wframe-larger-than=3900"], f, os.path.join(out, os.path.splitext(os.path.basename(f))[0] + ".o")))

    def one(j):
        r = subprocess.run(j[0] + ["-c", "-o", j[2], j[1]], capture_output=True, text=True)
        return r.returncode, r.stderr.strip()
    with ThreadPoolExecutor(min(8, os.cpu_count() or 4)) as pool:
        results = list(pool.map(one, jobs))
    for _, text in results:
        if text: print(text)
    if any(code for code, _ in results): sys.exit("FAILED")
    return tc.link(CONF["ViewProcess"], [j[2] for j in jobs], ["coredll", "qt"])


def check_qml():
    """No test on the PC runs the QML, and in a car a file with a syntax error only means that no finger arrives (NordJar 0.1.0). Its grammar takes no
    bare for, while, var or return after "onSomething:"; that needs braces. qmllint sees the rest, where there is one."""
    for f in glob.glob(os.path.join(HERE, "qml", "*.qml")):
        bad = re.findall(r"(?m)^.*\bon[A-Z]\w*[ \t]*:[ \t]*(?:for|while|do|var|let|const|return|function|throw)\b.*$", open(f, encoding="utf-8").read())
        if bad: sys.exit("%s: braces are needed: %s" % (f, bad[0].strip()))
        lint = shutil.which("qmllint-qt5") or shutil.which("qmllint")
        if lint and subprocess.run([lint, f]).returncode: sys.exit("%s: qmllint refuses it" % f)


def package():
    exe, pkg = program(), os.path.join(OUT, "pkg")
    check_qml()
    shutil.rmtree(pkg, ignore_errors=True)
    for d in ("qml", "content"): shutil.copytree(os.path.join(HERE, d), os.path.join(pkg, d), ignore=shutil.ignore_patterns("1280x720.pic"))      # that one is for tools/phone.py
    for f in glob.glob(os.path.join(HERE, "assets", "*.png")) + [exe, os.path.join(HERE, "LICENSE"), os.path.join(HERE, "THIRD-PARTY.md")]:
        shutil.copy(f, pkg)
    if FILMS:
        for f in glob.glob(os.path.join(HERE, "assets-films", "*.png")): shutil.copy(f, pkg)
    os.makedirs(os.path.join(pkg, "licenses"))             # what has to go with the program, see THIRD-PARTY.md
    for name, f in LICENCES:
        shutil.copy(os.path.join(HERE, f), os.path.join(pkg, "licenses", name + ".txt"))
    manifest.write_manifest(CONF, os.path.join(pkg, "ManifestFile.ini"))
    print("package folder %s (%d kB)" % (pkg, sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(pkg) for f in fs) // 1024))
    return pkg


def release_letters():                                   # BD for Version 3, BE for 4: what is below BA is for trying things out
    n = 26 + int(CONF["Version"])
    if n >= 26 * 26: sys.exit("no letters are left")
    return chr(65 + n // 26) + chr(65 + n % 26)


def car(letters):
    if not re.fullmatch("[A-Z]{2}", letters): sys.exit("the version letters are two capitals: AA, AB, ...")
    pkg, out, lzss = package(), os.path.join(OUT, "car"), os.path.join(OUT, "lzss")
    subprocess.check_call(toolchain.zig("cc") + ["-O2", "-w", "-o", lzss, os.path.join(HERE, "tools", "lzss.c")])
    shutil.rmtree(out, ignore_errors=True)
    subprocess.check_call([sys.executable, os.path.join(HERE, "tools", "deploy-vbf.py"), "pack", pkg, out, "--lzss", lzss,
                           "--sw-version", letters, "--app-version", CONF["VersionName"]])
    made, = glob.glob(os.path.join(out, "*.vbf"))         # deploy-vbf.py keeps eight letters of the name
    os.rename(made, os.path.join(out, "%s_v%s.vbf" % (CONF["ApplicationName"], CONF["VersionName"])))
    exe = os.path.join(OUT, "ihu", CONF["ViewProcess"])      # for the addresses of a crash line: offsets from the image's start
    with zipfile.ZipFile(os.path.join(out, "%s-%s-symbols.zip" % (CONF["ApplicationName"], CONF["VersionName"])), "w", zipfile.ZIP_DEFLATED) as z:
        for f in (exe, exe[:-4] + ".map"): z.write(f, os.path.basename(f))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["package"]: package()
    elif a[:1] == ["car"] and len(a) < 3: car(a[1] if a[1:] else release_letters())
    else: sys.exit(__doc__)
