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
When the scan cannot run or fails systemically, the handler SHALL raise an error so the invocation is reported as failed. This covers no database configured, database unreachable, no usable key for a configured provider, a provider or source host outside the egress allowlist, and every provider failing on the first story that needs scoring. A single story that fails to score SHALL NOT fail the invocation.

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
When the event contains `"dry_run": true`, the handler SHALL check that a database is configured, settings and the prompt file load, and at least one provider in the configured order has a nonblank API key. It SHALL return a dry-run summary without opening a database connection, calling a source or provider, or writing anything, unless the separate database-access check is requested.

#### Scenario: Valid configuration
- **WHEN** the handler receives `{"dry_run": true}` with a configured database, prompt and only an OpenAI key, with OpenAI in the provider order
- **THEN** it returns a dry-run summary without making a source, provider or database call

#### Scenario: Missing key
- **WHEN** the handler receives `{"dry_run": true}` with no keys for providers in the order
- **THEN** the invocation fails with a configuration error and does not print any key value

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
When `RADAR_SSM_PREFIX` is set, the handler SHALL request provider keys not already set as nonblank environment variables from SecureStrings `<prefix>/openrouter-api-key`, `<prefix>/nvidia-api-key`, `<prefix>/openai-api-key`, and `<prefix>/anthropic-api-key`. It SHALL decrypt requested values in one request before any source, provider or database call. Nonblank environment variables SHALL take precedence. Missing parameters SHALL be optional. No SSM request SHALL be made without a prefix.

#### Scenario: Keys fetched from SSM
- **WHEN** `RADAR_SSM_PREFIX` is set and none of the keys is an environment variable
- **THEN** all four parameter names are requested with decryption and the returned keys are used

#### Scenario: Environment variable wins
- **WHEN** `OPENAI_API_KEY` is set to a nonblank value and `RADAR_SSM_PREFIX` is set
- **THEN** the OpenAI parameter is not requested

#### Scenario: No prefix, no SSM
- **WHEN** `RADAR_SSM_PREFIX` is not set
- **THEN** no SSM request is made

#### Scenario: Individual parameter missing
- **WHEN** a parameter does not exist but another configured provider has a key
- **THEN** the missing parameter does not block the invocation

#### Scenario: Parameter missing or unreadable
- **WHEN** the SSM request is denied
- **THEN** the invocation fails with the error code and no key value before any source, provider or database call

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

### Requirement: Database URL can come from SSM Parameter Store
When `RADAR_SSM_PREFIX` is set and `DATABASE_URL` is unset or blank, the handler SHALL request `<prefix>/DATABASE_URL` as a decrypted SecureString in the same request as any provider keys. A nonblank environment variable SHALL take precedence. A missing or blank parameter SHALL leave the database unconfigured; the database URL is the only database setting, and a DSQL cluster URL selects IAM-token authentication.

#### Scenario: Database URL fetched from SSM
- **WHEN** `DATABASE_URL` is unset or blank and `RADAR_SSM_PREFIX` is set
- **THEN** `<prefix>/DATABASE_URL` is requested in the same decrypted call as any provider keys that need fetching, and its nonblank value configures the database URL

#### Scenario: Database URL environment variable wins
- **WHEN** `DATABASE_URL` is set to a nonblank value and `RADAR_SSM_PREFIX` is set
- **THEN** `<prefix>/DATABASE_URL` is not requested and the environment value configures the database URL

#### Scenario: Database URL names a DSQL cluster
- **WHEN** the resolved database URL is `postgresql://<role>@<id>.dsql.<region>.on.aws/postgres`
- **THEN** the handler connects with an IAM token for that role, using the Lambda execution role's credentials

#### Scenario: No database URL
- **WHEN** no nonblank database URL is configured through the environment or SSM
- **THEN** the invocation fails with a database configuration error before any source or provider call
