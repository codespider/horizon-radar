# feed-database Specification

## Purpose

Define the Postgres-compatible schema, dummy data, and connection modes (local Postgres and Aurora DSQL) the ranked-feed service relies on.

## Requirements

### Requirement: Single DDL file for both databases
The repository SHALL provide one SQL file that creates the ranked-stories table and runs unchanged on local Postgres and on Aurora DSQL. It SHALL NOT use foreign keys, sequences, triggers or other features Aurora DSQL lacks, and SHALL be safe to re-run.

#### Scenario: Re-run is harmless
- **WHEN** the DDL file is executed twice against the same database
- **THEN** the second run succeeds and the existing rows are untouched

#### Scenario: Runs on local Postgres
- **WHEN** the DDL file is executed against the local Docker Postgres
- **THEN** the table exists afterwards

### Requirement: Dummy seed data
The repository SHALL provide a SQL seed file that inserts a handful of dummy ranked stories with distinct scores, usable on both databases.

#### Scenario: Seeded feed is ranked
- **WHEN** the DDL and seed files have been applied and `GET /feed` is called
- **THEN** the seeded stories are returned in descending score order

### Requirement: Connection mode chosen by configuration
The API and the scanner SHALL connect with a plain connection URL when one is configured, and SHALL otherwise connect to the configured Aurora DSQL endpoint using a short-lived IAM auth token generated at connect time. They SHALL require TLS for DSQL and SHALL NOT store or log the token. Both SHALL use the same connection code.

#### Scenario: Local URL
- **WHEN** a database URL is configured
- **THEN** the service connects to it and no AWS call is made

#### Scenario: DSQL endpoint
- **WHEN** only a DSQL endpoint is configured
- **THEN** the service generates an IAM token and connects to that endpoint over TLS

#### Scenario: Nothing configured
- **WHEN** neither a database URL nor a DSQL endpoint is configured
- **THEN** a database request fails with a clear configuration error and no connection is attempted

#### Scenario: API startup checks configuration without connecting
- **WHEN** the API starts (server start or Lambda cold start)
- **THEN** it fails with a configuration error if neither a database URL nor a DSQL endpoint is set, and otherwise starts without opening a connection or calling AWS

### Requirement: One row per story
The ranked-stories table SHALL have `(source, external_id)` as its primary key, and writing a story whose key already exists SHALL update that row rather than add one. The table SHALL still use no foreign keys, sequences, triggers or secondary indexes.

#### Scenario: Re-writing the same story
- **WHEN** the same `(source, external_id)` is written twice
- **THEN** the table holds one row for it

#### Scenario: Same external id, different source
- **WHEN** two stories share an external id but differ in source
- **THEN** both rows exist

### Requirement: Table holds every scored story
The ranked-stories table SHALL contain every scored story regardless of score, so that "already scored" can be answered from it. Consumers SHALL apply the score threshold when reading.

#### Scenario: Low score is kept
- **WHEN** a story scored 10 is stored with a threshold of 50
- **THEN** its row exists in the table

### Requirement: Column additions ship as migrations
Because the DDL file only creates the table when it is missing, a column added later SHALL also be provided as a separate, re-runnable migration script (such as `ADD COLUMN IF NOT EXISTS`) for databases created earlier, and the DDL file SHALL include the column for new databases. A new column SHALL be nullable without a default so that it can be added to a live Aurora DSQL table.

#### Scenario: Upgrading an existing table
- **WHEN** the migration script is run against a table created before the column existed, and then run again
- **THEN** the column exists afterwards, existing rows are untouched with NULL in it, and the second run succeeds

#### Scenario: New database
- **WHEN** only the DDL file is run against an empty database
- **THEN** the table already has the column
