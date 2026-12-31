# Spec Delta

## Purpose

Lets the single user of the feed say which stories were worth their time, and keeps those judgments for tuning the scoring.

## ADDED Requirements

### Requirement: Stories are rated on three levels
The reader SHALL be able to rate each listed story `bullseye`, `okay` or `skip` with one button press. With `okay` or `skip` the reader MAY pick one reason: `headline was enough`, `not my topic`, `thin content` or `discussion was the good part`. Any other value SHALL be rejected.

#### Scenario: Rate a story
- **WHEN** the reader presses Bullseye on a story
- **THEN** the rating is stored and the page shows it as the current rating

#### Scenario: Invalid input
- **WHEN** a request names an unknown rating or reason, or a story that is not stored
- **THEN** it is rejected and nothing is stored

### Requirement: One rating per story, changeable
The system SHALL keep at most one rating per reader and story, replacing it when the story is rated again. Each rating SHALL record the story's score, model and prompt version at the time of rating, and when it was rated. Later scans SHALL NOT change or remove ratings.

#### Scenario: Change a rating
- **WHEN** a story rated `okay` is rated `bullseye`
- **THEN** exactly one rating exists for it and it is `bullseye`

#### Scenario: Scan after rating
- **WHEN** a scan refreshes a rated story
- **THEN** the rating is unchanged

### Requirement: Skipped stories are hidden from the reader
The page SHALL omit stories rated `skip`, applying the result limit after omitting them. `?show=all` SHALL list them too, so a rating can be changed.

#### Scenario: Skip hides
- **WHEN** the reader rates a story `skip`
- **THEN** the page reloads without it and other stories fill the limit

#### Scenario: Show all
- **WHEN** the reader opens the page with `?show=all`
- **THEN** skipped stories are listed with their rating
