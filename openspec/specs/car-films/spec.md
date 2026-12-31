# car-films Specification

## Purpose

The second package for films, the film mode and the sound while the car moves.

## Requirements

### Requirement: Two packages from one source
The build SHALL make a second package with its own name, icons, package ID, part number, program name, folders, port and phone app. The package NordJar SHALL NOT change because of it.

#### Scenario: Both installed
- **WHEN** both packages are installed
- **THEN** each has its own tile, settings and log, and each looks for its phone app on its own port

### Requirement: Film mode
With `film_buffer` above 0 the car SHALL wait until that much sound or picture is there, then SHALL play both by their times, with the sound card as the clock. With `film_buffer` 0 the car SHALL do as before.

#### Scenario: Hole in the link
- **WHEN** nothing comes for 1.0 s and `film_buffer` is 1500
- **THEN** no hole is heard or seen, and picture and sound stay together

#### Scenario: Seek
- **WHEN** FLUSH comes
- **THEN** nothing from before it is shown or heard, the last picture stays, and the buffer fills again

#### Scenario: Pause
- **WHEN** FLUSH comes and then no picture and no sound
- **THEN** the car asks for no key picture and does not end the stream or the connection

### Requirement: The sound goes on
With `sound_moving=1` and `driving=0` the car SHALL take the picture away at once when it moves, and SHALL go on with the sound. The rules for the picture and for the reversing camera SHALL NOT change.

#### Scenario: The car starts to move
- **WHEN** the car moves during a film
- **THEN** the picture is away at once, the car sends STOP, and the sound goes on

#### Scenario: Nobody knows if the car moves
- **WHEN** the car did not tell and nobody answered the question
- **THEN** there is no sound, as before
