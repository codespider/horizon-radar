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
The service SHALL connect with a plain connection URL when one is configured, and SHALL otherwise connect to the configured Aurora DSQL endpoint using a short-lived IAM auth token generated at connect time. It SHALL require TLS for DSQL and SHALL NOT store or log the token.

#### Scenario: Local URL
- **WHEN** a database URL is configured
- **THEN** the service connects to it and no AWS call is made

#### Scenario: DSQL endpoint
- **WHEN** only a DSQL endpoint is configured
- **THEN** the service generates an IAM token and connects to that endpoint over TLS

#### Scenario: Nothing configured
- **WHEN** neither a database URL nor a DSQL endpoint is configured
- **THEN** a database request fails with a clear configuration error and no connection is attempted
