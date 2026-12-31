# car-display Specification

## Purpose

What the car app shows and does as a display of the phone: the states in words, the picture, the touches, the numbers under the picture, and the rules of safety.

## Requirements

### Requirement: No settings in the car
The car app SHALL have no page for settings, hosts, games or a PIN. It SHALL use only the SETTINGS of the phone.

#### Scenario: A new connection
- **WHEN** the connection to the phone ends and starts again
- **THEN** `driving` is 0 until the phone sends SETTINGS

### Requirement: The state in words
Without a picture the app SHALL show the state of the connection in one large line and one line of help.

#### Scenario: Connected, no stream
- **WHEN** the phone sends READY with the width 0 and STATE 0
- **THEN** the page shows "Connected to the phone" and "Start a game on the phone"

#### Scenario: Error in the phone
- **WHEN** the phone sends STATE 3 with a text
- **THEN** the page shows this text

#### Scenario: No phone
- **WHEN** the unit has no network to a phone
- **THEN** the page says to connect the cable and to switch on USB tethering

### Requirement: All text is English
Every text that a person sees, and every log line of the app, SHALL be English, in plain short words and sentence case. Text from the phone is shown as it comes.

#### Scenario: A page without a picture
- **WHEN** the app shows a state
- **THEN** its words, buttons and questions are English

### Requirement: The car tells what it can do
The app SHALL send CAPS after the first READY, and again when a value changed.

#### Scenario: First connection of a parked car
- **WHEN** the app has no result of a self-test
- **THEN** it tests 748x856 and 896x1024 at 60 pictures a second, keeps the result, and sends CAPS

#### Scenario: The self-test is cut off
- **WHEN** the car moves, the camera comes or the app is closed during the self-test
- **THEN** the app keeps no result, and tests again at the next connection

### Requirement: A size that does not work
The app SHALL send CANNOT if the decoder does not join or gives no picture in 3 seconds after the first key frame, and SHALL stay connected.

#### Scenario: 748x856 fails
- **WHEN** the decoder gives no picture for 748x856
- **THEN** the app sends CANNOT and CAPS with `exact=bad`, and waits for the next READY

### Requirement: Touches go to the phone
With `touch=1` the app SHALL send each finger on the picture as TOUCH in the coordinates of the stream, and SHALL send phase 3 for all fingers when the picture goes away.

#### Scenario: A finger beside the picture
- **WHEN** a finger goes down outside the picture
- **THEN** no TOUCH is sent

### Requirement: Numbers under the picture
With `overlay` 1 to 3 the app SHALL keep a strip of 12 + 28 x lines points under the picture and SHALL show up to that many lines of the last OVERLAY there. It SHALL write a line that is too wide smaller, or cut it at a character.

#### Scenario: The number of lines changes
- **WHEN** the phone sends another `overlay` while the picture is up
- **THEN** the picture gets its new size without a new decoder

#### Scenario: The strip goes away
- **WHEN** the phone sends `overlay=0`
- **THEN** the picture has the whole place again, without a new decoder

### Requirement: Only when parked
Without `driving=1` the picture SHALL go away when the car moves, and the sound SHALL stop.

#### Scenario: The car moves
- **WHEN** the car starts to move and `driving` is 0
- **THEN** the picture is away, the page says why, and REPORT has `picture=driving`

### Requirement: The camera has priority
The app SHALL remove the picture when the car announces the reversing camera or takes the screen, with every setting.

#### Scenario: Reverse gear
- **WHEN** the car takes the screen while `driving` is 1
- **THEN** the picture is away, and REPORT has `picture=covered`

### Requirement: A person starts the app
The package SHALL contain no service and SHALL NOT start with the car.

#### Scenario: The car starts
- **WHEN** the car starts
- **THEN** no part of the app runs

### Requirement: No repeated crash
If two runs ended with a picture up that had not been shown for 10 seconds, and no run since had a picture of 10 seconds, the app SHALL ask a person before it opens the decoder again.

#### Scenario: After two crashes
- **WHEN** the app starts after two such runs
- **THEN** it asks "Try again?" and shows no picture before "Yes"

#### Scenario: The car is switched off during a stream
- **WHEN** a picture has been shown for more than 10 seconds and the car is switched off
- **THEN** the next start asks nothing

### Requirement: Private data stays out of the log
The app MUST NOT write an address, a token, the text of STATE or OVERLAY, or a touch into a log.

#### Scenario: An error text
- **WHEN** the phone sends STATE 3 with a text
- **THEN** the page shows the text and the log does not have it

### Requirement: The numbers of the phone in the log
The app SHALL write each METRICS as one line `[phone] key=value ...` of at most 400 characters. It SHALL write only the keys that `docs/PROTOCOL.md` names, with values of at most 16 of the characters that the protocol allows, and no value that could be an address.

#### Scenario: A message with other content
- **WHEN** a METRICS message has a name, an address, a control character or a line that is too long
- **THEN** that pair is not written, and the other pairs are

### Requirement: The numbers of the car in the log
Each 10 seconds of a picture the app SHALL write one line `[car] ...` with the keys of REPORT and `size`, as sums or means over these 10 seconds. Without `log_detail=1` it SHALL write no line for each second.

#### Scenario: A stream of one minute
- **WHEN** a picture is up for 60 seconds
- **THEN** the log has 6 lines `[car]`

### Requirement: START after each size
The app SHALL answer each READY with a size with START or CANNOT, when it can show the picture. It SHALL send START again for a picture that was cut, and WANT_KEY at most each 500 ms.

#### Scenario: Another size during a stream
- **WHEN** READY with another size comes
- **THEN** the app makes a new decoder and sends START

### Requirement: The log goes to the phone
With `log=1` the app SHALL send the lines of its own log as LOG, at most once a second and only when nothing waits to be read: first the last 100 lines from before, then each new one, whole lines, at most 8000 bytes a message. It SHALL keep at most 64 kB, drop the oldest, and say how many it dropped. It SHALL write no line about LOG itself.

#### Scenario: More lines than can be sent
- **WHEN** lines come faster than 8000 bytes a second
- **THEN** the oldest are dropped and counted, and the picture goes on

### Requirement: Few questions
If the car has not told whether it is parked and `driving` is 0, the app SHALL ask "Is the car parked?". After one "Yes" it SHALL NOT ask again until the app ends. Each question of the car app SHALL have a setting in the phone that answers it: with `driving=1` or `if_unknown=parked` the app SHALL NOT ask "Is the car parked?", and with `after_crash=go` it SHALL NOT ask after runs that ended badly. When the car has told its speed, it SHALL NOT ask. The reversing camera has priority with every setting.

#### Scenario: A second stream
- **WHEN** the person said "Yes" and the phone starts another stream
- **THEN** the picture begins without a question

#### Scenario: The car does not tell its speed, no questions
- **WHEN** the phone sends `driving=0` and `if_unknown=parked`, and the car has told nothing
- **THEN** the self-test and the picture start without a question

#### Scenario: The car starts to move
- **WHEN** `driving` is 0, `if_unknown` is `parked`, and the car tells that it moves
- **THEN** the picture goes away

### Requirement: The connection does not wait for the camera
While the reversing camera or another screen of the car holds the picture, the app SHALL go on reading and writing the connection. It SHALL let the old picture go after that, and SHALL open no new one before.

#### Scenario: The car moves while the camera is up
- **WHEN** the picture is to be closed and the camera holds it
- **THEN** STOP, REPORT and the sound go on, and the next picture comes after the camera

### Requirement: STOP before a new START
The app SHALL send STOP before each START that does not answer a READY.

#### Scenario: Another fit
- **WHEN** the phone sends another `fit` while the picture is up
- **THEN** the app sends STOP, and then START

### Requirement: "bad" needs two starts
The app SHALL keep `exact=bad` on the disk only after 748x856 failed at two starts of the app. It SHALL measure without a strip, and SHALL take `exact=good` from a stream only without a strip.

#### Scenario: One failure
- **WHEN** 748x856 fails once
- **THEN** CAPS says `bad` for this run, and the next start tests again

### Requirement: A decoder that is left alone is named
If another program has the decoder, or one ended with it open, the page SHALL say so.

#### Scenario: Left open
- **WHEN** the phone starts a stream
- **THEN** the page shows "Car decoder is busy", not "Picture is starting"

### Requirement: Sizes of the shape of the place
NordJar SHALL offer only sizes of the shape 7:8, the largest first, and SHALL show a stream of another size that a phone sends.

#### Scenario: An older phone app
- **WHEN** the phone sends 1280x720
- **THEN** the car shows it

### Requirement: A silence of the link is written down
While a stream runs, NordJar SHALL write how long a silence of more than 150 ms was and the time since the last such line, at most one line a second.

#### Scenario: A gap
- **WHEN** nothing comes for 250 ms
- **THEN** the log has one line with the length
