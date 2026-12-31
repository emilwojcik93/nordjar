#!/usr/bin/env python3
"""All stories of tests/emulate.py, several at a time. First: python build.py package --fake
SPDX-License-Identifier: GPL-3.0-or-later"""
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
STORIES = "wish player_hello player_hidden_lost player_refused player_taken_kept hello two_apps sublayer_taken states picture caps_first selftest_cut question question_test question_once question_passenger question_parked no_question no_question_again driving_test driving_test_moving after_crash restart camera_close car_has_screen left_alone strip_test strip_exact stop_start exact_once exact_twice sound_back driving camera leave sound_moving sound_moving_unknown film film_flush film_moving film_no_sound cannot cannot_blank touch overlay overlay_lines metrics log log_flood ten_seconds crashed guard_normal guard_leave guard_once guard_twice old_phone sound sound_pairs sound_drop sound_taken eight_to_stereo eight_channels open_fails hush slow_disk sound_other_ways no_qml crash sound_given link_silent sizes player_hidden_music player_hidden_alone game_film game_film_30 app_ends app_ends_hidden ids id_kept detail shared_log".split()
if os.environ.get("FILMS"):                    # the player of the car is in the films package
    STORIES += "player_hold player_small_fill player_page player_tall player_buttons player_glow player_small player_old_phone player_film player_background player_taken_visible player_display player_driving player_around player_subtitle player_subtitle_tight player_subtitle_film player_marks player_keys_more player_controls_ms player_stays player_moves_small player_nav player_call player_tap_in_call player_display_lost player_redraw player_no_output player_small_again".split()


def one(s): return subprocess.run([sys.executable, os.path.join(HERE, "emulate.py"), s], capture_output=True, text=True)


with ThreadPoolExecutor(int(os.environ.get("JOBS", "3"))) as pool: done = list(pool.map(one, sys.argv[1:] or STORIES))
bad = 0
for s, r in zip(sys.argv[1:] or STORIES, done):
    print("%-15s %s, %d checks passed" % (s, "FAILED" if r.returncode else "ok", r.stdout.count("ok    ")))
    if r.returncode: bad += 1; print("\n".join(l[:900] for l in r.stdout.splitlines() if not l.startswith("ok")) + "\n" + r.stderr[-900:])
if not sys.argv[1:]:                      # the QML file, which no story reads: where there is a runner for it
    runner = shutil.which("qmltestrunner-qt5") or shutil.which("qmltestrunner")
    if runner:
        r = subprocess.run([runner, "-input", os.path.join(HERE, "qml")], capture_output=True, text=True, env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"))
        print("%-15s %s" % ("qml", "FAILED" if r.returncode else "ok")); bad += r.returncode != 0
        if r.returncode: print(r.stdout[-1500:] + r.stderr[-900:])
    else: print("%-15s not run: no qmltestrunner here" % "qml")
sys.exit("%d FAILED" % bad if bad else 0)
