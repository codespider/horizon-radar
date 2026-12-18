# scheduled-scan Specification

## Purpose

Run the scanner as a scheduled AWS Lambda invocation that fetches, scores and stores stories, and reports success or failure to the scheduler.

## Requirements

### Requirement: One invocation runs one scan
The Lambda handler SHALL run one scan per invocation using the same scan logic as `radar scan` (fetch configured sources, skip stories already stored, score new ones through the provider chain, store each scored story) and SHALL return a JSON summary containing the counts of stories scored, skipped as already scored, and above the score threshold, and the models used. The event contents SHALL NOT change what is scanned.

#### Scenario: Scheduled run stores new stories
- **WHEN** the handler is invoked by the schedule and the sources return 2 unseen stories
- **THEN** both are scored and stored and the returned summary reports 2 scored

#### Scenario: Re-run skips stored stories
- **WHEN** the handler is invoked again and every fetched story is already stored
- **THEN** no model call is made and the summary reports them as skipped

#### Scenario: Overlapping or retried runs are safe
- **WHEN** an invocation is retried or two overlap
- **THEN** no duplicate rows result, because stories are unique on `(source, external_id)`

### Requirement: No report file on Lambda
The Lambda invocation SHALL NOT write the markdown report and SHALL NOT require a writable output directory; the database is its output.

#### Scenario: Read-only filesystem
- **WHEN** the handler runs where only `/tmp` is writable
- **THEN** the scan completes and nothing is written outside `/tmp`

### Requirement: Failures fail the invocation
When the scan cannot run or fails systemically, the handler SHALL raise an error so the invocation is reported as failed. This covers: no database configured, database unreachable, a missing API key, a provider or source host outside the egress allowlist, and every provider failing on the first story that needs scoring. A single story that fails to score SHALL NOT fail the invocation.

#### Scenario: Database not configured
- **WHEN** neither a database URL nor a DSQL endpoint is configured
- **THEN** the invocation fails before any network call to a source or provider

#### Scenario: Systemic provider failure
- **WHEN** every candidate model fails on the first story that needs scoring
- **THEN** the invocation fails

#### Scenario: One flaky story
- **WHEN** scoring fails for a later story but succeeded earlier
- **THEN** the invocation succeeds, nothing is stored for that story, and a later run retries it

### Requirement: Dry run validates configuration only
When the event contains `"dry_run": true`, the handler SHALL check that a database is configured, settings and the prompt file load, and both API keys are present, then return a summary marked as a dry run. It SHALL NOT open a database connection, call a source or provider, or write anything.

#### Scenario: Valid configuration
- **WHEN** the handler receives `{"dry_run": true}` with complete configuration
- **THEN** it returns a dry-run summary and makes no source or provider call and no database connection

#### Scenario: Missing key
- **WHEN** the handler receives `{"dry_run": true}` and an API key is not set
- **THEN** the invocation fails with an error that names the missing setting and does not print any key value

### Requirement: Dry run can verify database access
With `"dry_run": true` and `"check_db": true`, the handler SHALL also connect to the database and verify, without changing data, that the role can read, insert into and update the stories table. Without `check_db`, a dry run SHALL NOT connect to the database. Neither form SHALL call a source or provider.

#### Scenario: Writer role
- **WHEN** the role has SELECT, INSERT and UPDATE on the table
- **THEN** the handler returns a dry-run summary with `db_checked` true and no row has changed

#### Scenario: Read-only role
- **WHEN** the role lacks INSERT or UPDATE on the table
- **THEN** the invocation fails naming the database error type and the privileges needed

#### Scenario: Unreachable database
- **WHEN** the database cannot be reached
- **THEN** the invocation fails with a message that contains no host, user, password or token

### Requirement: API keys can come from SSM Parameter Store
When `RADAR_SSM_PREFIX` is set, the handler SHALL read each API key that is not already set as an environment variable from the SecureString parameters `<prefix>/openrouter-api-key` and `<prefix>/nvidia-api-key` (decrypted) at the start of the invocation, in one request, before any source, provider or database call. An environment variable SHALL take precedence over its parameter. When the prefix is not set, no SSM call SHALL be made.

#### Scenario: Keys fetched from SSM
- **WHEN** `RADAR_SSM_PREFIX` is set and neither key is an environment variable
- **THEN** both parameters are read with decryption and used as the API keys

#### Scenario: Environment variable wins
- **WHEN** `OPENROUTER_API_KEY` is set and `RADAR_SSM_PREFIX` is set
- **THEN** only the NVIDIA parameter is requested

#### Scenario: No prefix, no SSM
- **WHEN** `RADAR_SSM_PREFIX` is not set
- **THEN** no SSM request is made

#### Scenario: Parameter missing or unreadable
- **WHEN** a parameter does not exist or access is denied
- **THEN** the invocation fails with an error naming the parameter or the error code, containing no key value, before any source, provider or database call

### Requirement: Secrets are never logged or returned
The handler SHALL NOT include API keys, database credentials or IAM tokens in logs, error messages or the returned summary.

#### Scenario: Error paths stay clean
- **WHEN** the invocation fails because the database is unreachable
- **THEN** the error and logs contain no password, token, or API key

### Requirement: Configuration works inside the Lambda package
Radar settings SHALL load when the package is installed outside the monorepo layout (as in a Lambda zip), reading non-secret config and the prompt from a config directory shipped in the zip. The config directory SHALL be overridable by an environment variable, and secrets SHALL NOT be read from files in the zip (API keys come from environment variables or SSM Parameter Store, database access from IAM).

#### Scenario: Import in the zip layout
- **WHEN** `radar` is imported from a directory with no repository layout above it
- **THEN** it imports without error and finds `config/settings.toml` shipped beside the package

#### Scenario: Override
- **WHEN** the config directory environment variable is set
- **THEN** settings and prompt are read from that directory
