# lambda-deployment Specification

## Purpose

Package the API so it runs on AWS Lambda and let the developer ship a new version to an existing function with one command.

## Requirements

### Requirement: Lambda-compatible package
`just` SHALL provide a recipe that builds a zip containing the API and its dependencies installed for the Lambda target platform (Linux, matching the function's architecture and Python runtime), independent of the developer's OS.

#### Scenario: Build on macOS
- **WHEN** the build recipe runs on a Mac
- **THEN** the zip contains Linux-compatible binary wheels for the configured architecture and the Lambda handler module

#### Scenario: No dev-only content
- **WHEN** the zip is inspected
- **THEN** it contains no tests, `.env` files, virtualenv or credentials

### Requirement: One-command deploy
`just` SHALL provide a recipe that builds the package and uploads it to the existing Lambda function named by configuration, using the developer's AWS credentials. It SHALL fail clearly if the function name is not configured.

#### Scenario: Deploy
- **WHEN** the function name is configured and the deploy recipe runs
- **THEN** the function code is updated with the freshly built zip

#### Scenario: Missing function name
- **WHEN** the deploy recipe runs without a function name
- **THEN** it exits non-zero with a message naming the missing setting and uploads nothing

### Requirement: Same app locally and on Lambda
The Lambda entrypoint SHALL expose the same application that the local dev server runs, so no endpoint exists in only one environment.

#### Scenario: Lambda invocation
- **WHEN** the handler receives a Function URL / HTTP API event for `GET /health`
- **THEN** it returns a `200` response from the same app

### Requirement: Radar Lambda package
`just` SHALL provide a recipe that builds a zip for the radar scanner Lambda containing the `radar` and `radar_db` packages, its dependencies installed for the Lambda target platform, the non-secret config (`settings.toml`) and the prompt file, independent of the developer's OS. The zip SHALL contain no tests, `.env` files, virtualenv or credentials.

#### Scenario: Build on macOS
- **WHEN** the radar build recipe runs on a Mac
- **THEN** the zip contains Linux-compatible binary wheels for the configured architecture, `radar`, `radar_db`, `config/settings.toml`, the prompt, and the handler module, and is under 50 MB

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
