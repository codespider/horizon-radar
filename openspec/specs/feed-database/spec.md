# feed-database Specification

## Purpose

Define the Postgres-compatible schema, dummy data, and connection modes (local Postgres and Aurora DSQL) the ranked-feed service relies on.

## Requirements

### Requirement: Dummy seed data
The repository SHALL provide a SQL seed file that inserts a handful of dummy ranked stories with distinct scores, usable on both databases.

#### Scenario: Seeded feed is ranked
- **WHEN** the DDL and seed files have been applied and `GET /feed` is called
- **THEN** the seeded stories are returned in descending score order

### Requirement: One database URL selects the connection mode
The API and the scanner SHALL be configured with a single setting, the database URL. A URL whose host is an Aurora DSQL cluster endpoint (`<id>.dsql.<region>.on.aws`, matched in full with a nonempty cluster label) SHALL connect with a short-lived IAM auth token generated at connect time for the role named in the URL, over TLS, ignoring any password in the URL, with the region taken from the host and the schema defaulting to `radar`; the `admin` role SHALL use the admin token. Any other URL SHALL be used as a plain Postgres connection URL, with the schema defaulting to `public`. The token SHALL NOT be stored or logged. Both services SHALL use the same connection code. A blank or whitespace-only URL SHALL count as not configured.

#### Scenario: Local URL
- **WHEN** a database URL that is not a DSQL cluster is configured
- **THEN** the service connects to it and no AWS call is made

#### Scenario: DSQL URL
- **WHEN** the database URL is `postgresql://<role>@<id>.dsql.<region>.on.aws/postgres`
- **THEN** the service generates an IAM token for that role and region, connects over TLS and uses schema `radar`

#### Scenario: DSQL URL without a role
- **WHEN** the database URL names a DSQL cluster but no role
- **THEN** connecting fails with a configuration error that does not echo the URL

#### Scenario: Nothing configured or blank
- **WHEN** no database URL is configured, or it is blank or whitespace only
- **THEN** a database request fails with a clear configuration error and no connection is attempted

#### Scenario: API startup checks configuration without connecting
- **WHEN** the API starts (server start or Lambda cold start)
- **THEN** it fails with a configuration error if no database URL is set, and otherwise starts without opening a connection or calling AWS, logging the DSQL host (never the URL) when the URL is a DSQL cluster

#### Scenario: Connect failure is diagnosable
- **WHEN** a DSQL connection fails
- **THEN** the log names the host, database, role, region and signing AWS identity and the database error, and never the token or any password

### Requirement: API database URL can come from SSM Parameter Store
When `RADAR_SSM_PREFIX` is set and `DATABASE_URL` is unset or blank, the API SHALL read `<prefix>/DATABASE_URL` as a decrypted SecureString, once per process. A nonblank environment variable SHALL take precedence. A missing or blank parameter SHALL leave the database unconfigured, and an SSM error SHALL be reported by its AWS error code only.

#### Scenario: Read from SSM
- **WHEN** `RADAR_SSM_PREFIX` is set and `DATABASE_URL` is unset or blank
- **THEN** the API requests `<prefix>/DATABASE_URL` with decryption and uses its nonblank value

#### Scenario: Environment wins
- **WHEN** `DATABASE_URL` is set to a nonblank value
- **THEN** SSM is not called

#### Scenario: SSM denied
- **WHEN** SSM rejects the request
- **THEN** startup fails with a configuration error naming only the AWS error code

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

### Requirement: Schema comes from versioned migrations
The ranked-stories table SHALL be created and changed only by versioned migrations that run unchanged on local Postgres and Aurora DSQL. They SHALL NOT use foreign keys, sequences, triggers or other features Aurora DSQL lacks, and a column added later SHALL be nullable without a default.

#### Scenario: Runs on local Postgres
- **WHEN** the migrations are applied to the local Postgres
- **THEN** the ranked-stories table exists afterwards

#### Scenario: New column on a live table
- **WHEN** a later migration adds a column to `ranked_stories`
- **THEN** existing rows are untouched with NULL in it

### Requirement: Seed data is loaded only on request
Seed data SHALL be applied only by an explicit command and SHALL never be part of migrations, so development data is not applied to production by a migration run.

#### Scenario: Migration run
- **WHEN** migrations are applied to a fresh database
- **THEN** `ranked_stories` is empty
