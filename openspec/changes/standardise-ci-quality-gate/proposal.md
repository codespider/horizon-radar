# Proposal: Standardise the CI quality gate

## Why

The owner's repositories are moving to one reusable branch protection ruleset that requires a single check named `CI result`. The current ruleset lists four job checks by name and leaves out the two Lambda smoke jobs, even though the `lambda-deployment` spec says CI SHALL run both. The concurrency group is keyed on the ref and always cancels. As a result, two quick pushes to `main` cancel each other and one merged commit is never verified on `main`.

## What Changes

- Add a `CI result` job that depends on all six existing jobs and succeeds only when all of them succeeded: lock, audit, pytest; lambda smoke (arm64); radar lambda smoke (arm64); gitleaks; ruff and semgrep; zizmor. It fails closed and names every failing job.
- Change concurrency so that only superseded runs of the same pull request are cancelled. Pushes to `main` each get their own group and are never cancelled.
- Add explicit `timeout-minutes` to the six existing jobs (owner-approved): 15 minutes for lock, audit, pytest, both smoke jobs and ruff and semgrep, and 10 minutes for gitleaks and zizmor. They previously had GitHub's 6-hour default.
- Unchanged: triggers (`push` to `main` and `pull_request` for any base), every existing job, its steps, runners, pins and tool versions, and the Postgres service. No secrets, deployments, AWS access or live LLM calls are added.

## Capabilities

### New Capabilities

- `continuous-integration`: the aggregate required check and the pull request cancellation policy for the `ci` workflow.

### Modified Capabilities

None. The existing `lambda-deployment`, `secret-scanning` and `dependency-audit` requirements are unchanged. `CI result` makes them all part of one required check.

## Impact

- `.github/workflows/ci.yml` only. No application, ingestion, API, scoring or infrastructure changes.
- Hosted: the ruleset can require `CI result` in place of the four job checks. This is stricter, because it adds both smoke jobs (see design.md).
