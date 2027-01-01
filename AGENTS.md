# Context for an AI agent

## Goal

NordJar is a display of an Android phone for the IHU 3.0 head unit: Windows CE 7, ARM, Qt 5.1, 768x1024 portrait. It shows the picture, plays the sound, sends touches and tells what the car can do. The phone decides everything. C, built with zig. `build.py --films` makes Rulla, a second app for films, from the same source.

## Map

| Place | Content |
|---|---|
| `src/screen.c`, `src/wire.c` | connection to the phone, the states |
| `src/stage.c`, `src/graph30.c`, `src/carword.c` | picture on the video plane, camera priority |
| `src/film.c` | film mode: pictures that wait, the clock |
| `src/sound.c`, `src/hush.c`, `core/directions.c` | sound, silence while Android Auto+ speaks |
| `src/measure.c` | self-test of the screen |
| `core/` | page, touches, settings, fit, controls of a film. No calls of the unit |
| `ihu/` | tools for the unit |
| `app.conf`, `films.conf` | package ID, names, versions |
| `ci/index.py` | writes `spappstore.json` |
| `tools/phone.py` | stand-in for the phone |
| `tests/` | stories in an ARM emulator (`emulate.py`), C tests, `graph30/`, `qml/` |
| `docs/PROTOCOL.md` | the contract with the phone. This copy leads |

## Commands

The commands for build and test are in `README.md`. `.github/workflows/build.yml` runs them.

`rulla` builds this source at the tag in its file `nordjar.version`. A change of Rulla needs a tag here first.

## Facts that the code does not show

- The video plane lies above the window. Nothing can be drawn on the picture.
- The unit refused narrow and tall pictures (748x856) with the true width. It is told 960 for them. This is not verified in a car.
- A large picture takes about 33 ms to draw, so late pictures are not drawn (`core/late.h`).
- In film mode the pictures wait in `film.c`, not in `graph30.c`, and the sound waits in the ring of `sound.c`. `core/util.h` has what differs between the two apps.
- CAPS `exact` comes from a finished self-test, a stream of more than 90 pictures, or a CANNOT. A cut-off test changes nothing.
- A CANNOT must be about the size. A busy decoder or a covered screen is not a reason.
- The camera takes the display and tells the app nothing. Watch `graph30_held()` and the picture state. The thread of the socket never waits for it: `stage_closing()`.
- A request for the sound takes it from the app that has it. The car does not tell why it took the sound away. Never ask again on a timer.
- The app never ends itself, hidden or on the screen. In a car the display then stood black or stopped. Only the car closes it.
- The car is often switched off during a stream. `playing.txt` thus counts runs (`src/stage.c`).
- `link_next` gives one message each turn. LOG goes only in a turn with no message.
- The sound output takes two buffers of 10 ms at once. One finished buffer says nothing about a gap.
- The unit gives stack pages one by one. See `touch_stack`.
- It is not known which of the other ways to ask for the sound helps (`ask_otherwise`).

## Rules

- Each new setting of `core/settings.c` needs a row in `docs/PROTOCOL.md`. All text on the screen is English.
- Never add code that writes the registry, starts at boot, installs a driver or changes the firewall in a new way.
- A picture is for a parked car, unless the phone sent `driving=1`. Never weaken `car_stops()` or `may()` in `src/screen.c`.
- The car keeps no SETTINGS. `driving` and `log` are 0 again after each connection.
- The reversing camera has priority with every setting.
- Never write an address, a token or a text of the phone into a log. Other apps read the log folder. Only `metrics()` in `src/screen.c` writes METRICS; a new key needs its name there.
- An old phone app must work with a new car app, and the other way round.
- Do not copy code of Homebrew (`aaayd/SPAppstore`). Its licence does not permit it.

## Method

- Make small steps, with one check for each. Write the test first where possible, see it fail, then see it pass.
- Think first and state each assumption. Write the least code. Change only what is necessary.
- For large work, give the parts to agents with roles (search, build, break, review). Two agents never write to the same files.
- An agent that did not write the code reviews it.
- Write all text in English in the style of ASD-STE100: short sentences, active voice, one term for one thing.
- Use skills and MCP servers where they help.
