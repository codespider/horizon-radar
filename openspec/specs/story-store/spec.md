# story-store Specification

## Purpose
Durable local storage of scored stories and their evaluations, with per-user scoping, dedup on the source's own id, and scan behavior that skips already-scored stories.

## Requirements

### Requirement: Scored stories are persisted
After a model returns a valid relevance score for a story, the system SHALL store the story (source, external id, title, url, points, comments) and its evaluation (score 0–100, reasoning, provider, model, scored-at UTC timestamp) in a local SQLite database, regardless of whether the score clears the threshold. The threshold and `is_useful` SHALL NOT be stored.

#### Scenario: Below-threshold story is stored
- **WHEN** a story is scored 40 with a threshold of 80
- **THEN** the story and its evaluation are stored and readable with score 40

#### Scenario: Evaluation is read back intact
- **WHEN** a stored evaluation is read
- **THEN** score, reasoning, provider, model, and scored-at match what was stored

### Requirement: Failed scoring stores nothing
If every candidate model fails for a story, the system SHALL NOT store that story or any partial row, so a later scan retries it.

#### Scenario: Provider chain fails for one story
- **WHEN** scoring returns no result for a non-first story
- **THEN** nothing is stored for it and the scan continues with the next story

#### Scenario: Systemic failure on first scored story
- **WHEN** scoring fails for the first story that needs scoring
- **THEN** the scan exits with a non-zero status

### Requirement: Dedup by user, source, and external id
Stories SHALL be unique on `(user, source, external_id)`, and each story SHALL have at most one evaluation. A story that already has an evaluation SHALL NOT be sent to a model again.

#### Scenario: Already-scored story is skipped
- **WHEN** a scan fetches a story whose key already has an evaluation
- **THEN** no model call is made for it and the existing score is unchanged

#### Scenario: Metadata refresh on re-run
- **WHEN** an already-scored story is fetched again with different title, url, points, or comments
- **THEN** the stored story fields are updated and no second story or evaluation is created

#### Scenario: Previously stored but unscored story
- **WHEN** a story row exists without an evaluation and the story is fetched again
- **THEN** the story is scored and the existing story row is reused

### Requirement: Story and evaluation are written atomically
Storing a newly scored story SHALL write the story and its evaluation in one transaction; a failure SHALL leave neither a new evaluation without its story nor a scored story without its evaluation.

#### Scenario: Write fails midway
- **WHEN** inserting the evaluation fails
- **THEN** no new story or evaluation from that attempt remains

### Requirement: external_id is mandatory
The system SHALL refuse to store a story whose external id is missing or blank, and SHALL NOT call a model for such a story. The system SHALL NOT derive an id from title or URL.

#### Scenario: Blank external id rejected
- **WHEN** an insert is attempted with an empty or whitespace-only external id
- **THEN** it is rejected and nothing is stored

### Requirement: Single default user
Every story SHALL belong to a user. On first open the system SHALL seed one user named `default` if no users exist; the CLI SHALL NOT accept a user option.

#### Scenario: Seed is idempotent
- **WHEN** the database is opened twice
- **THEN** exactly one `default` user exists

### Requirement: Database location and integrity
The database path SHALL default to `data/radar.sqlite` relative to the working directory, be overridable in settings, and be created (with schema) if missing. An unreadable or corrupt database file SHALL fail the command with an error and SHALL NOT be recreated. The database file SHALL be gitignored.

#### Scenario: First run creates the database
- **WHEN** `radar scan` runs and the database file does not exist
- **THEN** the file and schema are created

#### Scenario: Corrupt file
- **WHEN** the database path points to a non-SQLite file
- **THEN** the command exits with an error and the file is unchanged

### Requirement: Scan summary reports skips
The scan summary SHALL include the number of stories skipped as already scored.

#### Scenario: Summary on re-run
- **WHEN** a scan fetches 5 stories, 3 already scored
- **THEN** the summary reports 3 skipped
