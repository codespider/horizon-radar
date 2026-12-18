# Spec Delta

## MODIFIED Requirements

### Requirement: Scored stories are persisted
After a model returns a valid relevance score for a story, the system SHALL store one row for it in the Postgres database (source, external id, title, url, points, comments, score 0–100, reasoning, provider, model, scored-at UTC timestamp), regardless of whether the score clears the threshold. The threshold and `is_useful` SHALL NOT be stored.

#### Scenario: Below-threshold story is stored
- **WHEN** a story is scored 40 with a threshold of 80
- **THEN** the row is stored and readable with score 40

#### Scenario: Evaluation is read back intact
- **WHEN** a stored row is read
- **THEN** score, reasoning, provider, model, and scored-at match what was stored

## REMOVED Requirements

### Requirement: Dedup by user, source, and external id
**Reason**: There are no users; uniqueness is now on `(source, external_id)` (see "Dedup by source and external id").
**Migration**: None.

### Requirement: Story and evaluation are written atomically
**Reason**: Story and evaluation are one row now (see "Scored story is written atomically").
**Migration**: None.

### Requirement: Single default user
**Reason**: The store is a single flat table with no users; the system serves one reader.
**Migration**: None. Per-user scoping returns with a future multi-user change.

### Requirement: Database location and integrity
**Reason**: There is no local database file; the store is Postgres/Aurora DSQL.
**Migration**: Existing `data/radar.sqlite` files are not imported and can be deleted.

## ADDED Requirements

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
