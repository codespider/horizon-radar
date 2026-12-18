# Spec Delta

## ADDED Requirements

### Requirement: Radar Lambda package
`just` SHALL provide a recipe that builds a zip for the radar scanner Lambda containing the `radar` and `radar_db` packages, its dependencies installed for the Lambda target platform, the non-secret config (`settings.toml`) and the prompt file, independent of the developer's OS. It SHALL fail clearly if the prompt file is missing, and the zip SHALL contain no tests, `.env` files, virtualenv or credentials.

#### Scenario: Build on macOS
- **WHEN** the radar build recipe runs on a Mac
- **THEN** the zip contains Linux-compatible binary wheels for the configured architecture, `radar`, `radar_db`, `config/settings.toml`, the prompt, and the handler module, and is under 50 MB

#### Scenario: Missing prompt
- **WHEN** the prompt file does not exist
- **THEN** the recipe exits non-zero naming the missing file and builds nothing

### Requirement: Radar one-command deploy
`just` SHALL provide a recipe that builds the radar package and uploads it to the existing Lambda function named by a separate configuration variable from the API's, failing clearly if it is not set.

#### Scenario: Deploy
- **WHEN** the radar function name is configured and the radar deploy recipe runs
- **THEN** that function's code is updated with the freshly built zip and the API function is untouched

#### Scenario: Missing function name
- **WHEN** the radar deploy recipe runs without a function name
- **THEN** it exits non-zero naming the missing setting and uploads nothing

### Requirement: Built packages are smoke-tested in the Lambda image
`just` SHALL provide recipes that run each built zip (API and radar) in the AWS Lambda Python base image for the target architecture and invoke its handler with a request that needs no database connection or external network call (`GET /health` for the API, a dry-run event for radar). CI SHALL run both and fail on a non-success response.

#### Scenario: Broken package is caught
- **WHEN** a module the handler imports is missing from the zip
- **THEN** the smoke recipe fails

#### Scenario: Radar dry run
- **WHEN** the radar zip is invoked with `{"dry_run": true}` and database and key variables set to placeholders
- **THEN** the response is a dry-run summary and no network call is made
