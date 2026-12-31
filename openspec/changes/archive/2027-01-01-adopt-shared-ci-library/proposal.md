# Proposal: Adopt the shared CI library

## Why

The owner's repositories duplicated the same `CI result` aggregation script (and, in some, secret scanning, Semgrep and zizmor jobs). One public repository, `codespider/.github`, now publishes these as reusable workflows and a composite action, versioned with Git tags and pinned here by full commit SHA. Maintaining them in one place removes drift.  This change also separates Ruff from Semgrep: the shared SAST workflow runs Semgrep only, so Ruff stays as its own local job and the repository loses no coverage.

## What Changes

- Replace the inline `secrets`, `sast` and `zizmor` jobs with calls to the shared reusable workflows (same job IDs). Gitleaks moves from `gitleaks detect --source .` to `gitleaks git` with automatic `.gitleaks.toml` discovery; on a clean CI checkout both scan the same history. `just secrets` still scans the working tree locally.
- Keep Ruff as a local `ruff` job (`uvx ruff@0.17.7 check`), now a seventh mandatory job.
- Replace the inline aggregation script with the shared `ci-result` action.
- Add a Dependabot group so `codespider/.github` references update together.
- Unchanged: `lock-and-test` (arm64, Postgres service, `REQUIRE_DB_TESTS`), both Lambda smoke jobs, uv 0.12.17 pins, and all Lambda, database and deployment behaviour.
- Extend the existing `justfile` with `sync` (now `--locked`), `lock-check`, `lint`, `test`, `test-integration`, `check` and `ci-checks`; `audit` no longer includes the lock check and `sast` no longer includes Ruff (`lint` does; `security` still runs both). `lock-and-test`, the Ruff job and the pre-push hooks call these recipes. Lambda, database and deployment recipes are unchanged.
- Unchanged: CI triggers, concurrency policy, permissions, timeouts of kept jobs, and the externally visible required check name `CI result`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `continuous-integration`: the aggregate check is implemented by a pinned shared action.

## Impact

- `.github/workflows/ci.yml` and `.github/dependabot.yml` only. No application code, Lambda configuration, infrastructure, credentials or cloud resources.
- Check names shown on pull requests for the shared jobs change (for example `secrets / gitleaks`); the only required check, `CI result`, does not.
- Pins `codespider/.github` release v0.1.0 by commit SHA (da0a35cc1ec561117477b1a9f42c96869c4a75b1).
