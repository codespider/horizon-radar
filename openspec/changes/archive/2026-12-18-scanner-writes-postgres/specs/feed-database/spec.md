# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
