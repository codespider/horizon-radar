# Spec Delta

## ADDED Requirements

### Requirement: Ratings are stored in their own table
The versioned migrations SHALL also create a ratings table keyed by `(user, source, external_id)`, under the same Aurora DSQL restrictions as the stories table, and the same migration SHALL run on local Postgres and Aurora DSQL. The API role SHALL be able to read and write ratings while keeping read-only access to stories.

#### Scenario: Apply to an existing database
- **WHEN** the migration is applied to a database that already holds stories
- **THEN** the ratings table is created and the stories are untouched

#### Scenario: API role cannot change stories
- **WHEN** the API role attempts to update the stories table
- **THEN** the database refuses
