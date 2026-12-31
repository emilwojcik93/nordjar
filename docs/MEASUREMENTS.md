# Measurements in a car with an IHU 3.0

Unless a section says other, these values came from a parked car with versions 0.2.0 and 0.2.1 of the app and a measuring app. The car was on a phone hotspot or USB tethering.

## Unit

- Windows CE 7.0 on a Renesas R-Car H1 board, about 620 MB of memory free.
- Hardware decoders: H.264, MPEG-2, MPEG-4 and VC-1. The measurement found no H.265 decoder and no video encoder.
- No HID driver exists. Thus a controller on the USB port gets no driver.
- One entertainment sound source exists at a time.

## Decoder

| Stream | Delay in the decoder (median / 90th percentile) |
|---|---|
| 1280x720 at 30 | 44 / 76 ms |
| 896x1024 at 30 | 156 / 268 ms |
| 896x960 at 30, over USB tethering | 85 to 233 ms median, 90th percentile up to 279 ms |

- 1280x720 at 60 and 1920x1080 at 30 were too slow in a measuring clip.
- 1280x720, 896x1024 and 896x960 work. 748x800 and 748x856 did not start when the decoder was told the true width.
- A width of 736 columns worked with film clips.

## Renderer

A large picture takes about 33 ms to draw, so about 30 large pictures show each second. The most pictures drawn in a second:

| Stream | Shown as | Pictures each second |
|---|---|---|
| 896x1024 | 364x420 | 36 |
| 896x1024 | 700x800 | 31 |
| 1280x720 | 748x420 | 42 |

A delay goes up after each gap in the network and stays. `core/late.h` leaves out the drawing of late pictures.

In a later test at 60 pictures a second, a gap of about 100 ms left the pictures 250 to 350 ms late for 5 to 60 seconds, with about 30 shown a second. The rule of that time left out one picture of two at most, which makes good nothing at 60 in and 30 drawn, and after 60 pictures it took the backlog as normal. The rule was changed. `tests/late_test.c` checks it against a model of the unit. The new rule was not tried in a car. The time that the decoder needs for a picture that is not drawn is not known.

## Every picture, with files in the car

NordProbe 0.2.0 played files from the USB stick in a parked car, 4 seconds each, without a network. The delay is from "given to the decoder" to "taken by the renderer". The pictures were at most 748x560 large on the screen, which is not the full place.

| Stream | Shown each second | Delay (median / 90th percentile) | Lost |
|---|---|---|---|
| 748x856 at 30 | 30.0 | 12 / 13 ms | 0 |
| 896x1024 at 30 | 30.0 | 16 / 17 ms | 0 |
| 1280x720 at 30 | 29.9 | 16 / 18 ms | 0 |
| 1920x1080 at 30 | 30.0 | 147 / 148 ms | 2 |
| 736x416 at 60 | 60.0 | 17 / 18 ms | 0 |
| 1024x576 at 60 | 60.0 | 24 / 26 ms | 0 |
| 748x856 at 60 | 60.0 | 42 / 43 ms | 0 |
| 896x960 at 60 | 59.4 | 45 / 47 ms | 0 |
| 896x1024 at 60 | 58.8 | 156 / 188 ms | 9 |
| 1280x720 at 60 | 56.8 | 200 / 205 ms | 16 |
| 1920x1080 at 60 | 3.4 | 212 / 213 ms | 229 |

- Baseline, Main and High profile, one or four reference pictures, and one or four slices made no difference at 1280x720 and 30. B-frames added 4 ms.
- 40 Mbit/s added 9 ms to 2.5 Mbit/s.
- With the way of drawing 0 in place of 0 and then 5, the renderer took 60 pictures a second after 25 ms. A video of the screen shows that it was black. These numbers do not count.
- The size on the screen decides. In the full place (748x856) the self-test of version 0.8.0 showed 30 of 60 pictures a second, for 748x856 and for 896x1024: one call of the renderer takes 24 to 26 ms, more than one refresh of the display. At 664x760 on the screen, 748x856 at 60 gave 49 a second, with the stops that the next section describes. So a full-size stream has 30 pictures a second at most, and 30 is also the way with the lowest delay.

## Why picture and sound stood still

A video of the car's screen (30 pictures a second) shows the test picture with its number. With version 0.8.0, number 242 stood for 0.6 s, and then number 280 came. The sound was silent in the same moment. This came about each 4.4 s, at each size, at 30 and at 60 pictures a second, and also 0.4 to 1.0 s after another app of the unit had sent a file. NordProbe, which does not read the disk on the thread of the stream, showed a moving picture from the same phone and cable for 7 s without a stop. It is very probable, but not proved in a car, that the disk was the cause. The numbers `hole`, `loop` and `disk` of the `[car]` line will show it.

## Sound formats

The same run opened the sound output in 74 ways, and a person said what was heard. One and two channels were heard on the media output, with 16 and 24 bits, at 44100, 48000 and 96000 Hz. Six channels were accepted each time and never heard.

## Network

| Path | Round trip that the app measured |
|---|---|
| Phone hotspot, 2.4 GHz | median 127 to 141 ms, 90th percentile 247 to 301 ms |
| USB tethering of the phone | median 62 to 78 ms, 90th percentile 66 to 113 ms |

- The hotspot gave 20 Mbit/s from the phone to the car.
- The car did not see a 5 GHz hotspot.
- UDP to the phone works.

## The phone's own encoder

These values came from a later test in a parked car. The phone made the pictures with its own encoder, and sent them over USB tethering.

| Stream | Shown each second (median / most) | Delay in the decoder (median / 90th percentile) |
|---|---|---|
| 896x1024 at 30 | 26 / 31 | 26 / 53 ms |
| 896x1024 at 60 | 30 / 31 | 60 / 117 ms |
| 1280x720 at 30 | 29 / 33 | 17 / 23 ms |

- At 896x1024 and 30, the round trip was 1 ms median and 9 ms at the 90th percentile.
- A stream of a game host at 896x960 and 30, direct in the car over a phone network, gave about 50 ms in the decoder.
