# car-player Specification

## Purpose

The controls of a film that Rulla draws, its subtitles, and the sound of a hidden app.

## Requirements

### Requirement: Controls of a film
While a film is loaded, Rulla SHALL show its controls after a tap on the screen and SHALL hide them after a second tap or 5 s without a touch. No control SHALL lie on the rows of the film.

#### Scenario: The full view
- **WHEN** the controls come or go in the full view
- **THEN** the film does not move and keeps its size

#### Scenario: The small window, paused
- **WHEN** the controls come in the small window while the film is paused
- **THEN** the film is smaller and is seen again without a new picture from the phone

### Requirement: One press, one command
The app SHALL send one COMMAND for each press of a button of the car, also when the unit tells only the press or only the release, or repeats the press.

#### Scenario: A button that is held
- **WHEN** the unit tells the press of play/pause again and again
- **THEN** one COMMAND `toggle` is sent

### Requirement: The sound of the car
The app SHALL NOT end itself while its tile is hidden. When another app has had the sound for 8 s without a break, with no call of the phone in the last 10 s, the hidden app SHALL close the picture, the decoder, the sound output and the connection, and wait until the tile is opened.

#### Scenario: Another app keeps the sound
- **WHEN** the tile is hidden and another app has had the sound for 8 s
- **THEN** the connection is closed, and the app runs on

#### Scenario: Android Auto+ wants the sound
- **WHEN** the tile is hidden, `background` is 1 and the car refuses Android Auto+ the sound for its music
- **THEN** the app runs on, and its sound goes on

#### Scenario: A prompt of the navigation
- **WHEN** the sound is another's for 3 s while the tile is hidden
- **THEN** the app stays, and with `background` 1 the sound goes on after it

### Requirement: Subtitles beside the film
The car SHALL draw a subtitle under or above the film, never on it, and SHALL NOT move the film from one line to the next.

#### Scenario: No free row
- **WHEN** subtitles are on and the film leaves no room
- **THEN** the film is smaller by the rows of the text for as long as they are on

### Requirement: No title in a log
The app SHALL NOT write the title or the author of a film, a subtitle or the name of a chapter into a log.

#### Scenario: A film is loaded
- **WHEN** MEDIA comes
- **THEN** no line of the log has its title or author

### Requirement: A held button winds
When a finger stays on -10 s or +30 s, or on the left or right third of the film, or "next" or "previous" is held, Rulla SHALL wind the film, and SHALL go there when it is let go. A tap on "next" or "previous" SHALL change the film.

#### Scenario: Hold "next"
- **WHEN** "next" is held
- **THEN** the film winds forward, and one seek is sent at the release
