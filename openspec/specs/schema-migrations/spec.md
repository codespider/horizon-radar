# schema-migrations Specification

## Purpose
Defines how the database schema evolves: versioned, immutable migrations applied by Flyway to local Postgres and Aurora DSQL, with production never touched implicitly.

## Requirements

### Requirement: Versioned migrations are the only schema source
The schema SHALL be defined only by versioned migration files `V<version>__<description>.sql` under the db library, applied in version order. The repository SHALL NOT keep a second, hand-written full-schema file. Role grants and seed data SHALL stay outside the migrations.

#### Scenario: Empty local database
- **WHEN** the migrations are applied to an empty local database
- **THEN** `ranked_stories` and `story_ratings` exist with the columns, primary keys, constraints and nullability of the pre-Flyway schema

#### Scenario: No duplicate definition
- **WHEN** the repository is searched for table definitions
- **THEN** each table is created in exactly one migration file

#### Scenario: Grants and seed data are not migrations
- **WHEN** migrations are applied
- **THEN** no role grant or seed row is created by them

### Requirement: Migrations ship the history of the original tables
The initial migrations SHALL be V001 creating `ranked_stories` without `prompt_version`, V002 adding the nullable `prompt_version` column, and V003 creating `story_ratings`. Each SHALL contain one DDL statement.

#### Scenario: Upgrade keeps rows
- **GIVEN** a database at V001 holding story rows
- **WHEN** V002 and V003 are applied
- **THEN** the rows are unchanged and their `prompt_version` is NULL

#### Scenario: One statement per file
- **WHEN** any migration file is inspected
- **THEN** it contains exactly one DDL statement

### Requirement: Applied migrations are immutable
A migration that has been applied SHALL NOT be edited. Every later schema change SHALL be a new, higher-versioned file. Validation SHALL fail when an applied migration's content or name no longer matches the recorded history.

#### Scenario: Edited migration is detected
- **GIVEN** a database migrated to V003
- **WHEN** the content of V002 changes and validation runs
- **THEN** validation fails and reports a checksum mismatch

#### Scenario: Badly named file is rejected
- **WHEN** a file in the migrations directory does not match the naming pattern
- **THEN** validation fails

### Requirement: Re-running migrations changes nothing
Running migration against a database that is already up to date SHALL succeed without applying anything or changing existing rows.

#### Scenario: Second run
- **WHEN** migrate runs twice in a row against the same local database
- **THEN** the second run reports nothing to apply

### Requirement: Local is the default environment
Migration commands SHALL target the local Postgres database unless another environment is named. The only other supported environment SHALL be `production`; any other name SHALL be rejected before a connection is made.

#### Scenario: No environment named
- **WHEN** migrate runs without an environment
- **THEN** it targets the local database

#### Scenario: Unsupported environment
- **WHEN** an environment other than `local` or `production` is named
- **THEN** the command fails with the list of supported values and connects to nothing

### Requirement: Production is selected explicitly and credentials stay out of the repository
Production Aurora DSQL SHALL be targeted only when `production` is named on the command. It SHALL be reached over TLS with certificate and hostname verification, using a short-lived IAM token. The token, AWS credentials and the cluster endpoint SHALL NOT be written to any tracked file, command line or log.

#### Scenario: Implicit production run
- **WHEN** a migration command runs with no environment, or from CI or a hook
- **THEN** production is not contacted

#### Scenario: Token handling
- **WHEN** a production command runs
- **THEN** the token exists only in the migration process's environment, and neither it nor the endpoint appears in output or in tracked files

### Requirement: Destructive and implicit repair operations are disabled
Flyway's clean operation SHALL be disabled for every environment. Baselining SHALL NOT happen automatically during migrate. Failed migration history SHALL NOT be repaired automatically.

#### Scenario: Clean refused
- **WHEN** Flyway clean is attempted against any environment
- **THEN** it is refused

#### Scenario: Unbaselined database
- **WHEN** migrate runs against a non-empty database with no migration history
- **THEN** it fails and changes nothing

#### Scenario: Failed migration
- **WHEN** a migration fails part-way
- **THEN** the failure is reported and no repair is attempted until a person reviews it

### Requirement: Migrations respect Aurora DSQL
Every migration SHALL be valid on Aurora DSQL: one DDL statement per transaction, no DDL and DML mixed in a transaction, and no foreign keys, sequences, triggers or synchronous secondary indexes. Production migrations SHALL run one at a time.

#### Scenario: Same files on both databases
- **WHEN** the migrations are applied to local Postgres and to production DSQL
- **THEN** the same files are used for both

### Requirement: Production contact needs separate authorization
Local implementation and verification SHALL be completed without contacting the production cluster. Every production step, including connectivity checks, plugin trials, creating any schema there and the baseline, SHALL be authorized separately by a person, and no step SHALL be assumed harmless because it is read-only or uses a throwaway schema.

#### Scenario: Local work first
- **WHEN** the local phase is verified
- **THEN** no production connection has been made

#### Scenario: Throwaway schema in production
- **WHEN** a trial would create a schema or objects in the production cluster
- **THEN** it does not run until a person has explicitly approved that action

### Requirement: Existing production database is adopted by a separately approved baseline
Adopting the existing production database SHALL start with a read-only comparison of its tables, columns, primary keys, constraints, nullability, ownership and grants against the V003 schema. Baselining at V003 SHALL happen only after a person approves the comparison result, SHALL NOT replay migrations and SHALL NOT change application rows. If the schema differs, the work SHALL stop with a report of the differences.

#### Scenario: Schema matches
- **WHEN** the comparison finds no difference and a person approves
- **THEN** production is baselined at V003 and later migrations apply from V004

#### Scenario: Schema differs
- **WHEN** the comparison finds a difference
- **THEN** nothing in production is changed and the differences are reported

#### Scenario: Ordinary migrate never baselines
- **WHEN** `production` migrate runs on an unbaselined database
- **THEN** it does not baseline

### Requirement: The baseline uses the plugin's one-time procedure with run-scoped settings
Because standalone `flyway baseline` is not supported by the Aurora DSQL plugin, the baseline SHALL use the one-time procedure the plugin documents, with its settings given only for that single run and never stored in configuration, recipes or aliases.

#### Scenario: Baseline settings are not persistent
- **WHEN** the repository configuration is inspected after a baseline
- **THEN** no baseline setting is stored in it

#### Scenario: Standalone baseline command
- **WHEN** the baseline procedure is written down
- **THEN** it does not rely on `flyway baseline`

### Requirement: Destructive test fixtures only run against a designated local disposable database
Tests that drop and rebuild tables SHALL build the schema from the same versioned migration files, and SHALL run only against a database that is explicitly designated for tests, local to the machine and disposable. Before any destructive SQL runs, the fixture SHALL reject any target that is remote, is a DSQL or production endpoint, is not so designated, or holds Flyway migration history.

#### Scenario: Designated local test database
- **WHEN** a database test starts against the local database designated for tests
- **THEN** its tables come from the versioned migrations

#### Scenario: Remote or production target
- **WHEN** the test database URL names a non-local host or a DSQL endpoint
- **THEN** the fixture fails before executing any SQL

#### Scenario: Local but not designated
- **WHEN** the URL names the local development database rather than the designated test database
- **THEN** the fixture fails before dropping anything

#### Scenario: Managed database is protected
- **WHEN** a test fixture is pointed at a database that contains Flyway history
- **THEN** it fails before dropping anything
