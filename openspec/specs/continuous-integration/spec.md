# continuous-integration Specification

## Purpose

TBD - created by archiving change standardise-ci-quality-gate. Update Purpose after archive.

## Requirements

### Requirement: Aggregate CI result
The `ci` workflow SHALL provide a job named `CI result` that depends on every mandatory job: lock, audit, pytest; lambda smoke (arm64); radar lambda smoke (arm64); gitleaks; ruff and semgrep; zizmor. It SHALL run even when they did not succeed and succeed only when all of them succeeded. It SHALL fail on any other result, including a missing or empty one, and SHALL name every unsuccessful job.

#### Scenario: All mandatory jobs pass
- **WHEN** all six mandatory jobs succeed
- **THEN** `CI result` succeeds

#### Scenario: A security check fails
- **WHEN** gitleaks, ruff and semgrep, or zizmor fails
- **THEN** `CI result` fails and names that job

#### Scenario: A Lambda smoke test fails or is cancelled
- **WHEN** either Lambda smoke job fails, is cancelled or is skipped
- **THEN** `CI result` fails and names that job

#### Scenario: Missing result
- **WHEN** a mandatory job's result is missing or empty
- **THEN** `CI result` fails

### Requirement: Self-contained aggregate check
`CI result` SHALL need no checkout, dependency installation, third-party action, secret or token permission, and SHALL time out within five minutes. It SHALL fail when the jobs it depends on differ from its named mandatory jobs.

#### Scenario: Mandatory list drifts
- **WHEN** a job is added to the aggregate's dependencies but not to its named list, or the reverse
- **THEN** `CI result` fails and reports both lists

### Requirement: Bounded job execution
Every job in the `ci` workflow SHALL declare an explicit timeout: 15 minutes for lock, audit, pytest, both Lambda smoke jobs and ruff and semgrep; 10 minutes for gitleaks and zizmor; 5 minutes for `CI result`. A job that exceeds its timeout SHALL fail `CI result`.

#### Scenario: Hung job
- **WHEN** a mandatory job exceeds its timeout
- **THEN** the job is stopped and `CI result` fails, naming that job

#### Scenario: Every job is bounded
- **WHEN** the workflow's jobs are inspected
- **THEN** each one has `timeout-minutes` set to the value above

### Requirement: Superseded runs are cancelled
A newer `ci` run for the same pull request SHALL cancel the older in-progress or pending run. Runs SHALL be grouped by workflow, event and pull request number. Pushes to `main` and runs for different pull requests SHALL NOT cancel one another, and a cancelled, superseded run SHALL NOT count as a pass.

#### Scenario: New commit on a pull request
- **WHEN** a commit is pushed to a pull request whose previous run is still in progress
- **THEN** the previous run is cancelled and the new commit receives a full run

#### Scenario: Pushes to main
- **WHEN** two commits are pushed to `main` in quick succession
- **THEN** neither run is cancelled, and each commit is verified

#### Scenario: Forks with the same branch name
- **WHEN** two pull requests from different forks use the same branch name
- **THEN** their runs are in different concurrency groups
