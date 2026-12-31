# car-logs Specification

## Purpose

What the car app writes, where it writes it, and how the logs of car and phone go together.

## Requirements

### Requirement: The first line of a run
The app SHALL write one line with its name, version, build, run number and the id of this install.

#### Scenario: A start
- **WHEN** the app starts
- **THEN** its log has one line with `id=` and 4 characters `0-9A-F`

### Requirement: An id of the install
The app SHALL make a random id of 4 characters once, SHALL keep it, and SHALL send it in CAPS as `car_id`. It SHALL write `phone_id` of SETTINGS into the log only if it is 4 characters `0-9A-F`.

#### Scenario: Another value
- **WHEN** the phone sends `phone_id=home@net`
- **THEN** the value is not in the log

### Requirement: The shared log folder
The app SHALL write its log to the shared log folder of the unit at once, SHALL keep the runs before, and SHALL start a new file when one is larger than 512 kB, with at most 10 files.

#### Scenario: A crash
- **WHEN** the program crashes
- **THEN** the lines from before it are in the log, before the lines of the crash

### Requirement: A detailed log
With `log_detail=1` the app SHALL write one line of numbers each second and the settings. Without it the app SHALL NOT write them.

#### Scenario: The phone switches it off
- **WHEN** the phone sends `log_detail=0`
- **THEN** no more lines of numbers come each second

### Requirement: Nothing private in a log
The app MUST NOT write an address, a token, a title or a text that a person typed.

#### Scenario: A title of a film
- **WHEN** the phone sends MEDIA
- **THEN** no line of the log has the title

### Requirement: Symbols for each release
The build of the package for the car SHALL make `<name>-<version>-symbols.zip` with the program and its map.

#### Scenario: A release
- **WHEN** `build.py car` runs
- **THEN** the zip is beside the `.vbf`
