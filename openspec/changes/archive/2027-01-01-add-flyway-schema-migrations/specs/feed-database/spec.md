# Spec Delta

## REMOVED Requirements

### Requirement: Single DDL file for both databases
**Reason**: The schema is now defined by versioned Flyway migrations (see `schema-migrations`), which run unchanged on local Postgres and Aurora DSQL and are tracked by migration history instead of being re-run.
**Migration**: Use `just db migrate` (or `just db-schema`). The migrations keep the no-foreign-key, no-sequence, no-trigger rules for Aurora DSQL.

### Requirement: Column additions ship as migrations
**Reason**: Column additions are now ordinary new versioned migrations; the separate full DDL file and its dated catch-up scripts no longer exist.
**Migration**: Add a new `V<n>__*.sql` file. A new column is still nullable without a default so it can be added to a live Aurora DSQL table.

## ADDED Requirements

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
