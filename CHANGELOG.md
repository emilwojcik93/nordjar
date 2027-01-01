# Changes

## 0.9.1 (Rulla 0.3.1)

- The button "Close app" is gone. In a car the display stopped after an app had ended itself. Only the car closes the app now.
- When another app has the sound, the page says how to get it back: open another app, then open this one again. Homebrew and Android Auto+ do not count.
- Not tried in a car.

## 0.9.0 (Rulla 0.3.0)

- The whole interface is in English.
- The first log line has the app, version, build, run number and a 4-character id of this install.
- The car tells the phone its id (`car_id`) and logs the id of the phone (`phone_id`).
- New setting `log_detail`: one line of numbers each second, and the settings.
- The lines from before a crash are in the log before the crash lines.
- Each release has a symbols file for the addresses of a crash line.

## 0.8.8 (Rulla 0.2.4)

- NordJar offers only picture sizes of the shape 7:8. It still shows a stream of another size. Rulla offers the sizes as before.
- `film_buffer` can change during a stream. Before, the sound stayed silent after 0 and back.
- With a film buffer of 200 ms or less, the delay after a silence of the link does not stay.
- NordJar writes a line when the link is silent for more than 150 ms during a stream.
- Rulla: a film that opens in the small window has its full size in the full view.
- Hidden music connects again when the link breaks. It gives up after 10 minutes.
- The sound is heard when the car gives it after it has refused it.
- The start of another of these apps does not take the picture away from a running one.
- The phone sees at once that the app ended.

## 0.8.7 (Rulla 0.2.3)

- A hidden app never ends itself. When it had done so, the display of a car could stand black for 30 s to 60 s.
- When another app has the sound for 8 s, the hidden app closes only its connection.
- For music in Android Auto+ after this app: close Android Auto+ and open it again.

## 0.8.6 (Rulla 0.2.2)

- Rulla: a held "next" or "previous" winds the film, and so does a finger on the left or right third of the film.
- Each end of the app tells the car that the sound is free.
- New setting `fit_small`: the film in the small window without bars.
- The log has a line for each press of a button of the car.

## 0.8.5 (Rulla 0.2.1)

- When another app takes the sound and keeps it, the page says so after 10 s and has a button that closes the app.

## 0.8.4 (Rulla 0.2.0)

- Rulla draws the controls of a film: title, play and pause, jumps, slider, chapters, subtitles, speed, like.
- The buttons of the car act on the film.
- The place around the film can show the light of its edges, the film blurred, or one colour.
- The film plays also in the small window. With `background` the sound goes on when the app is hidden.
- Title and author are on the driver display.
- Not tried in a car.

## 0.8.3 (Rulla 0.1.2)

- NordJar, Rulla and other apps can be open at the same time. Install all apps again and restart the unit once.

## 0.8.2

- Picture and sound no longer stand still each few seconds: another thread reads and writes files.
- Sound with 3 to 6 channels is mixed to two channels.
- Rulla, a second app for films. `sound_moving`. Film mode (`film_buffer`).

## 0.8.0

- The app is only a display of the phone. The phone sends the settings.
- The car tests its screen once and tells the phone what it can do.
- Sound with 1 to 8 channels. Touch. Text lines under the picture. Numbers in one log.

## 0.5.0

- New name: NordJar.

## 0.2.0 to 0.4.1

- A streaming client with pairing, picture, sound and touch. Version 0.8.0 removed it.
