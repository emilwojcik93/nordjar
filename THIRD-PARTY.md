# Whose work this is

NordJar as a whole is under GPL-3.0 (`LICENSE`), as it contains parts of Android Auto+, which is under the GPL 3.0.
The files that are wholly new here have the line `GPL-3.0-or-later`: they alone can also be used under a later version.
New here: `src/screen.c`, `src/stage.*`, `src/measure.c`, `src/hush.c`, `core/page.*`, `core/settings.*`, `core/fit.*`, `core/directions.*`, `tools/phone.py`, the tests.

## Origins

Each work below was modified in 2026 by emilwojcik93.

| Work | Version that we used or compared with | Licence |
|---|---|---|
| [Android Auto+](https://github.com/aaayd/SensusAndroidAutoPlus) (aaayd) | commit [2e3ef7c](https://github.com/aaayd/SensusAndroidAutoPlus/commit/2e3ef7c) | GPL-3.0 |
| [Senstream](https://github.com/mackattack3k/senstream) (mackattack3k, gltshhh) | 0.4.0, commit [1ac1051](https://github.com/mackattack3k/senstream/commit/1ac1051) | GPL-3.0 |
| [OpenIHU](https://github.com/x119/OpenIHU) SDK (X119) | v0.1, commit 86e343f | MIT |
| [SensusCarPlay](https://github.com/klusekP/SensusCarPlay-Source) (klusekP), calls only | commit [8e266b6](https://github.com/klusekP/SensusCarPlay-Source/commit/8e266b6) | see its `LICENSE` |
| [sensus-sdk](https://github.com/sls13n/sensus-sdk) (sls13n), order of calls only | commit [ec6be7f](https://github.com/sls13n/sensus-sdk/commit/ec6be7f) | no licence file seen |

## Parts

The licence file of OpenIHU is beside its part in this repository. The package has a copy in the folder `licenses/`.

| Part | By | Licence |
|---|---|---|
| `src/sound.c`, `src/log.c`, `src/car.c`, `src/args.h`, `src/firewall.c`, `src/permit*`, `src/qt_min.h`, `src/qt.imports`, `core/util.*`, the picture part of `core/draw.c`, `ihu/` but `ihu/openihu/`, `tests/emulate.py`, `tools/deploy-vbf.py`, `tools/lzss.c` | Android Auto+ (aaayd), changed and trimmed; what came there from aaayd's Homebrew is used under Android Auto+'s GPL copy | GPL 3.0 |
| `src/graph30.*`, `src/carword.c` | Android Auto+ (aaayd), by way of NordProbe, changed: see their first comments | GPL 3.0 |
| `src/wire.*`, `src/os.c` | after Android Auto+ (aaayd) and Senstream (mackattack3k), by way of NordProbe | GPL 3.0 |
| `src/shell.cpp`, `src/main.cpp` | after Android Auto+ and aaayd's other apps; the HMI sequence follows sls13n's [sensus-sdk](https://github.com/sls13n/sensus-sdk) | here GPL 3.0 |
| `ask_otherwise` in `src/sound.c` | the calls that klusekP's [SensusCarPlay](https://github.com/klusekP/SensusCarPlay-Source) tries (`src/voice.h`), by way of a branch of Senstream | GPL-3.0 |
| `ihu/openihu/` | [OpenIHU](https://github.com/x119/OpenIHU) (X119); `crt/ihulib.c` and `include/ihu/ihu.h` modified in 2026 by emilwojcik93 | MIT, `licenses/openihu.txt` |
| `core/player.c` (controls, hold to wind, how the glow moves, the look of subtitles), `d_shade` and `d_text_scaled` in `core/draw.c`, `src/dim.c`, the car's buttons in `src/shell.cpp` | after [Senstream](https://github.com/mackattack3k/Senstream) (mackattack3k and gltshhh), by way of a branch of it; the keys of the buttons and the display calls come from aaayd's apps | GPL-3.0 |
| `content/font.bin` | drawn from [Inter](https://github.com/rsms/inter) (The Inter Project Authors) | SIL Open Font License 1.1, `content/font-license.txt` |

The source of this program is this repository. Everyone who gets the package may get the source.
No Volvo file or key is in it. The app is not affiliated with Volvo.
