# late-pictures Specification

## Purpose

What the app does with pictures that come too late, so that a delay does not stay.

## Requirements

### Requirement: A delay does not stay
When two or more newer pictures than usual are in the decoder, the app SHALL NOT draw the picture that comes out, until one or none more than usual is left. When one more than usual is there for 20 pictures, it SHALL leave out one. It SHALL count more than one picture as usual only after 90 pictures of leaving out that did not make the number smaller.

#### Scenario: A gap in the network
- **WHEN** the network gives nothing for 300 ms and then all at once, at 60 pictures a second with a renderer of 33 ms
- **THEN** the delay is as before in about one second

#### Scenario: A steady stream that is faster than the renderer
- **WHEN** 60 pictures a second come and 30 can be drawn
- **THEN** the delay does not grow

### Requirement: The picture goes on moving
The app SHALL NOT leave out more than 30 pictures in a row, and SHALL stop to leave pictures out where that does not make the delay smaller.

#### Scenario: A decoder that always holds four pictures
- **WHEN** the number of newer pictures never goes below four
- **THEN** four count as normal after 90 pictures

### Requirement: A short buffer does not keep a delay
With `film_buffer` from 1 to 200 the car SHALL drop sound that has waited more than the buffer plus 40 ms for one second, and the pictures SHALL follow.

#### Scenario: Silence of the link
- **WHEN** nothing comes for 300 ms and then all at once
- **THEN** 2 s later picture and sound are at most 150 ms late
