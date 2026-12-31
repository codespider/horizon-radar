# Spec Delta

## MODIFIED Requirements

### Requirement: Scored stories are persisted
After a model returns a valid relevance score for a story, the system SHALL store one row for it in the Postgres database (source, external id, title, url, points, comments, score 0–100, reasoning, provider, model, prompt version, read value, content status, scored-at UTC timestamp), regardless of whether the score clears the threshold. The threshold and `is_useful` SHALL NOT be stored.

#### Scenario: Below-threshold story is stored
- **WHEN** a story is scored 40 with a threshold of 80
- **THEN** the row is stored and readable with score 40

#### Scenario: Evaluation is read back intact
- **WHEN** a stored row is read
- **THEN** score, reasoning, provider, model, prompt version, read value, content status, and scored-at match what was stored

#### Scenario: Older row
- **WHEN** a row stored before content was read is listed
- **THEN** its read value and content status are NULL and it displays normally

## ADDED Requirements

### Requirement: Text given to the model is kept
The system SHALL store the article and comment text used to score each story, separately from the story row, so the judgment can be replayed. Feed reads SHALL NOT load it.

#### Scenario: Replay
- **WHEN** a story was scored with article and comments
- **THEN** both texts can be read back by source and external id
