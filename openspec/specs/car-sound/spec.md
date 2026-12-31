# car-sound Specification

## Purpose

How the sound of the phone is heard in the car: who has the sound, how short the delay stays, how many channels are played, and when it is silent.

## Requirements

### Requirement: The sound of the stream
The app SHALL ask the car for its sound when the first AUDIO comes, and SHALL play it on the speakers of the car.

#### Scenario: The stream starts
- **WHEN** AUDIO comes
- **THEN** the sound is heard after at most `sound_delay` + 60 ms

#### Scenario: Another source takes the sound
- **WHEN** the car gives its sound to another source
- **THEN** the app stops, sends `sound=taken`, and asks again only when the picture comes back or the phone starts a new stream. If the car gives the sound back by itself, it plays again

#### Scenario: The other source keeps the sound
- **WHEN** the sound is away for 10 s while the app is on the screen, and the phone has no call
- **THEN** the page says that another app has the sound, and shows a button that closes the app

### Requirement: A short delay that stays short
The app SHALL drop the oldest sound if more than `sound_delay` + 40 ms wait for one second.

#### Scenario: The network was away for a moment
- **WHEN** 300 ms of sound come at once
- **THEN** one second later not more than `sound_delay` + 40 ms wait

### Requirement: The number of channels
The app SHALL ask the sound output, without a sound, which numbers of channels it accepts, and SHALL write the answer into the log and into CAPS. It SHALL mix down what the output does not accept.

#### Scenario: Eight channels on a stereo output
- **WHEN** AUDIO has 8 channels and the output accepts 2
- **THEN** the centre, the sides and the rear are heard on both speakers without overflow

### Requirement: Silent for the navigation
With `hush=1` the app SHALL be silent while Android Auto+ speaks a direction.

#### Scenario: A direction
- **WHEN** Android Auto+ starts to speak a direction
- **THEN** the sound goes down in 100 ms and comes back after it

### Requirement: Hidden music connects again
When the sound of a hidden app goes on and the link breaks, the app SHALL connect again at growing distances, and SHALL give up after 10 minutes.

#### Scenario: The link stays away
- **WHEN** no connection comes for 10 minutes
- **THEN** the app stops the attempts and writes one line
