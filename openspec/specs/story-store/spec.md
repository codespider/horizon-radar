# story-store Specification

## Purpose
Durable storage of scored stories and their evaluations in Postgres / Aurora DSQL, one row per story, with dedup on the source's own id, a record of which scoring prompt produced each score, and scan behavior that skips already-scored stories.

## Requirements

### Requirement: Scored stories are persisted
After a model returns a valid relevance score for a story, the system SHALL store one row for it in the Postgres database (source, external id, title, url, points, comments, score 0–100, reasoning, provider, model, prompt version, scored-at UTC timestamp), regardless of whether the score clears the threshold. The threshold and `is_useful` SHALL NOT be stored.

#### Scenario: Below-threshold story is stored
- **WHEN** a story is scored 40 with a threshold of 80
- **THEN** the row is stored and readable with score 40

#### Scenario: Evaluation is read back intact
- **WHEN** a stored row is read
- **THEN** score, reasoning, provider, model, prompt version, and scored-at match what was stored

### Requirement: Rows record the scoring prompt version
Each stored row SHALL record a prompt version: a short stable identifier derived from the scoring prompt text (the first 12 hex characters of its SHA-256). Rows stored before prompts were versioned SHALL have a NULL prompt version.

#### Scenario: Prompt version identifies the prompt
- **WHEN** two stories are scored with the same prompt text, and a third after the prompt text changed
- **THEN** the first two rows carry the same prompt version and the third carries a different one

#### Scenario: Legacy rows have no prompt version
- **WHEN** a row was stored before prompts were versioned
- **THEN** its prompt version is NULL and it is still read and listed normally

### Requirement: Failed scoring stores nothing
If every candidate model fails for a story, the system SHALL NOT store that story or any partial row, so a later scan retries it.

#### Scenario: Provider chain fails for one story
- **WHEN** scoring returns no result for a non-first story
- **THEN** nothing is stored for it and the scan continues with the next story

#### Scenario: Systemic failure on first scored story
- **WHEN** scoring fails for the first story that needs scoring
- **THEN** the scan exits with a non-zero status

### Requirement: external_id is mandatory
The system SHALL refuse to store a story whose external id is missing or blank, and SHALL NOT call a model for such a story. The system SHALL NOT derive an id from title or URL.

#### Scenario: Blank external id rejected
- **WHEN** an insert is attempted with an empty or whitespace-only external id
- **THEN** it is rejected and nothing is stored

### Requirement: Scan summary reports skips
The scan summary SHALL include the number of stories skipped as already scored.

#### Scenario: Summary on re-run
- **WHEN** a scan fetches 5 stories, 3 already scored
- **THEN** the summary reports 3 skipped

### Requirement: Dedup by source and external id
Stories SHALL be unique on `(source, external_id)`; a story key has at most one row and so at most one evaluation. A story whose key already has a row SHALL NOT be sent to a model again.

#### Scenario: Already-scored story is skipped
- **WHEN** a scan fetches a story whose key already has a row
- **THEN** no model call is made for it and the existing score is unchanged

#### Scenario: Metadata refresh on re-run
- **WHEN** an already-scored story is fetched again with different title, url, points, or comments
- **THEN** those stored fields are updated, score, reasoning, provider, model and scored-at are unchanged, and no second row is created

### Requirement: Scored story is written atomically
Storing a newly scored story SHALL be a single write; a failure SHALL leave no partial or duplicate row.

#### Scenario: Write fails midway
- **WHEN** the write of a newly scored story fails
- **THEN** no row from that attempt remains

#### Scenario: Write is repeated
- **WHEN** the same scored story is written twice
- **THEN** exactly one row exists for its key

### Requirement: Scanner stores in Postgres only
`radar scan` and `radar feed` SHALL read and write the Postgres database selected by configuration (a database URL, or an Aurora DSQL endpoint). There SHALL be no SQLite fallback. When no database is configured or the database cannot be reached, the command SHALL exit non-zero with a clear message that contains no credentials or tokens, before fetching sources or calling any model provider.

#### Scenario: No database configured
- **WHEN** `radar scan` runs with neither a database URL nor a DSQL endpoint configured
- **THEN** it exits non-zero with a configuration error and makes no source or model call

#### Scenario: Database unreachable
- **WHEN** the configured database cannot be connected to
- **THEN** the command exits non-zero with a message that shows no password or token
