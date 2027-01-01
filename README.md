# NordJar

NordJar makes the screen of a car with an IHU 3.0 head unit (Volvo Sensus) a display of an Android phone. IHU is Volvo's short name for the head unit. It is for people who want the picture and sound of a phone app, for example a game, on the screen of a parked car.

> [!WARNING]
> This is an experiment. It is not from Volvo, Google, YouTube, Jellyfin or any other company. It is made for an IHU 3.0 only. Unofficial software can damage the head unit. Use it at your own risk.
> The driver must not use it while the car moves. A picture that the driver can see is dangerous, and in many countries it is against the law.

## What it does

- Shows the picture of the phone (H.264, with the decoder of the head unit) and plays its sound on the speakers of the car.
- Sends touches to the phone, if the phone asks for them.
- Takes the picture away when the car moves, and when the reversing camera comes. The phone setting `driving` keeps the picture while the car moves. It is for a passenger. The person who sets it is responsible.
- Has no settings of its own. The phone decides.

## What you need

- A car with an IHU 3.0 and [Homebrew](https://github.com/aaayd/SPAppstore).
- An Android phone with [NordJar for Android](https://github.com/emilwojcik93/nordjar-android).
- A USB cable with USB tethering, or the hotspot of the phone. The phone listens on TCP port 47800.

The phone app: install [Obtainium](https://github.com/ImranR98/Obtainium), tap **Add app**, enter `https://github.com/emilwojcik93/nordjar-android`, then tap **Install**. To remove it: Android **Settings**, **Apps**, **NordJar**, **Uninstall**.

## Install

In Homebrew: **Repositories**, **Add repository**, type `emilwojcik93/nordjar`. Then install NordJar on the **Apps** tab.

Without a network in the car: download `NordJar_v<version>.vbf` from a [release](https://github.com/emilwojcik93/nordjar/releases). Copy it into a folder `apps` on a FAT32 USB stick. Do not put it into the root of the stick: the software download of the head unit itself reads `.vbf` files there. In Homebrew, press **Repositories**, **Install from USB**.

## Use

1. Park the car.
2. Connect the phone with a USB cable and switch on USB tethering. Or connect the car to the hotspot of the phone.
3. Open the app on the phone.
4. Open NordJar in the car. It finds the phone by itself.
5. The first time, allow the car in the phone.

At the first connection the car tests its screen for about 10 s.

Without a picture the app shows one page:

| Text in the car | Meaning |
|---|---|
| No phone found | Connect the cable and switch on USB tethering. Android Auto+ can take a phone on the cable for itself |
| Phone does not answer | A phone is there, its app does not answer. Open the app on the phone |
| Reconnecting to the phone | The connection broke. Wait |
| Allow the car on the phone | The phone asks if this car can connect. Answer on the phone |
| Phone refused | The phone does not let this car connect. A reason from the phone can stand under the words |
| Connected to the phone | No picture yet. Start something on the phone |
| Phone is connecting to the PC | Wait |
| Picture is starting | Wait |
| Car is moving | The picture is away until the car stops |
| Error on the phone | The phone app reports an error. Its text stands under the words |
| Testing the car screen | About 10 s. Do not close the app |
| Car cannot show this size | The phone picks a smaller one |
| No picture until parking is confirmed | You answered **No**. Start the picture on the phone again |
| Car decoder does not answer | Restart the head unit |
| Car gives no random numbers | Restart the head unit |
| Car decoder is busy | Another program holds the video decoder. Close other picture apps completely, or restart the head unit |
| App screen did not load. Touch does not work. | A fault of the app |

The app can also ask **Is the car parked?**, with **Yes** and **No**. It asks this when the car does not tell its speed. After two runs that ended badly it asks **Last time the IHU or the app crashed with a picture on. Try again?**

> [!CAUTION]
> Some cars do not report their speed. In such a car, the answer **Yes** counts until the car closes the app. The picture does **not** go away when the car drives. Before you drive, leave NordJar with the home button. To make NordJar ask again, open another app, then open NordJar again. Homebrew and Android Auto+ do not count.

Leave the app with the home button. In a tile, the picture and the sound stop. If the car gives no sound, another app has it: open another app, then open NordJar again. Homebrew and Android Auto+ do not count.

## Logs

The log goes to the folder `NordJar` on a USB stick (make the folder first) and to the shared log folder of the head unit, `\HDD3\homebrew\logs\NordJar\`. The first line of each run names the version, the build and an id of 4 characters. The id is random, made once for each install, and tells nothing about you. The phone setting `log_detail` adds one line of numbers each second.

A release has a file `NordJar-<version>-symbols.zip` with the program and its map. The addresses in a crash line are offsets in this program.

## Take it off

In Homebrew: **Apps**, **Manage**, **Remove**. The logs stay in the shared log folder of the head unit, `\HDD3\homebrew\logs\NordJar\`. You can delete the log folder `NordJar` of a USB stick on a computer.

## Limits

- The decoder and the renderer of the head unit set the limits. A large picture shows at most about 30 times a second. See [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md).
- Nothing can be drawn over the picture.
- Not everything was tried in a car. [CHANGELOG.md](CHANGELOG.md) says what was not.
- It can run beside Android Auto+ (the app is of Category 3). This is not proved for all uses.

## Privacy and safety

- The app does not start with the car. It installs no service and no driver.
- The link to the phone has no encryption. Use the USB cable or a network that you control.
- The car makes a random token once. The phone asks you about a new token.
- The log has no address, token, title or text of the phone. With the phone setting `log` the car also sends it to the phone.

## Rulla

Rulla is a second app from this source, for films: it holds a buffer and draws the controls of the film. See [emilwojcik93/rulla](https://github.com/emilwojcik93/rulla).

## Build and test

You need Python 3.9 or newer.

    pip install -r requirements.txt
    python build.py package                  # the app folder, in build/
    python build.py car                      # the .vbf for a USB stick, in build/car/
    python build.py --films car              # Rulla, in build-films/car/

    python build.py package --fake && python build.py --films package --fake
    mkdir -p build
    python tests/run.py
    FILMS=1 python tests/run.py
    python tests/index_test.py
    python tests/phone_test.py
    cc -O1 -Wall -o build/late_test tests/late_test.c && build/late_test
    cc -Wall -o build/directions_test tests/directions_test.c core/directions.c && build/directions_test
    cc -Wall -o build/settings_test tests/settings_test.c core/settings.c core/util.c && build/settings_test
    python tests/graph30/run.py             # needs wine on Linux

The stories run the program in an ARM emulator with stand-ins for the head unit. They do not show that a head unit behaves the same way.

`tools/phone.py` is a stand-in for the phone: `python tools/phone.py --help`. Run it on the device that gives the car its network. It lets every car in.

A tag `v<version>` that fits `VersionName` in `app.conf` makes a release and writes `spappstore.json`.

## Licence

NordJar as a whole is under GPL-3.0, see [LICENSE](LICENSE). A file of our own with the line `GPL-3.0-or-later` can also be used under a later version. [THIRD-PARTY.md](THIRD-PARTY.md) names the parts of other people.
