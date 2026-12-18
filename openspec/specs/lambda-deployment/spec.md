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
