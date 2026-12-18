# Proposal

## Why

The scanner only runs when someone starts it by hand, so the feed the API serves goes stale. Now that `radar scan` writes to Postgres/Aurora DSQL (`scanner-writes-postgres`), running it on a schedule is the missing step to keep the feed fresh without anyone at a keyboard. Airflow is out of scope; one scheduled Lambda is enough.

## What Changes

- New Lambda entrypoint `radar.lambda_handler.handler`: one invocation runs one scan (fetch stories, skip already-scored, score the rest, store in the database) and returns a small JSON summary. No CLI (`typer`) involved.
- The scan logic moves out of `cli._scan` into a function both the CLI and the Lambda call. The Lambda does not write the markdown report; the database is the output.
- An invocation fails (raises) when the scan cannot run or fails systemically (database missing/unreachable, every provider failed on the first story, host not on the egress allowlist), so CloudWatch and the schedule's failure metrics show it.
- API keys are read from SSM Parameter Store at invocation start when `RADAR_SSM_PREFIX` is set (environment variables still win, which keeps local `.env` use working).
- A dry-run event (`{"dry_run": true}`) validates configuration (database configured, settings and prompt readable, API keys present, SSM readable) without any source or provider call or database connection; used by the build smoke test and as a post-deploy check.
- Radar settings stop assuming the monorepo layout: `REPO_ROOT = APP_DIR.parents[1]` raises `IndexError` inside the Lambda package, and config paths are resolved from the repo. The config directory becomes overridable and defaults correctly inside the zip.
- New recipes `just lambda-build`, `lambda-deploy`, `lambda-smoke` taking a target (`api`, `radar` or `all`), the same for both Lambdas, bundling `radar`, `radar_db`, `config/settings.toml` and the prompt file; and a CI job that smoke-tests the radar zip in the AWS Lambda Python 3.14 arm64 base image.
- README documents the by-hand AWS setup: function config, environment variables, role, timeout and the EventBridge schedule rule.
- **Not changed:** the CLI behavior (`scan`, `feed`), the API Lambda, scoring/providers, and the egress allowlist. The function, role, schedule, secrets and DSQL grants are created by hand (no infrastructure as code).

## Capabilities

### New Capabilities
- `scheduled-scan`: running a scan as a scheduled Lambda invocation: summary result, failure reporting, dry-run, config and secrets handling, idempotent re-runs.

### Modified Capabilities
- `lambda-deployment`: adds packaging, one-command deploy and a built-package smoke test for the radar function (the existing requirements about the API stay as they are).

## Impact

- New: `apps/radar/src/radar/lambda_handler.py`, a shared scan function (extracted from `cli.py`), tests, `just radar-lambda-*` recipes, a CI job.
- Changed: `apps/radar/src/radar/settings.py` (config dir, no `REPO_ROOT` assumption), `cli.py` (calls the shared function), `README.md`, `.github/workflows/ci.yml`.
- Runtime: reads `OPENROUTER_API_KEY` and `NVIDIA_API_KEY` from SSM Parameter Store SecureStrings (`<RADAR_SSM_PREFIX>/openrouter-api-key`, `<RADAR_SSM_PREFIX>/nvidia-api-key`), plus the DB variables from the API (`DSQL_ENDPOINT`, `DSQL_USER`, `DB_SCHEMA`); a writer DSQL role (`radar_ingestion`, grants already in `role.sql`); outbound internet access to the allowlisted hosts only (no VPC attachment assumed).
- AWS (by hand): create the function, role (`dsql:DbConnect`, `ssm:GetParameters` on the two parameters), env vars, timeout, and an EventBridge schedule rule.
- Depends on `scanner-writes-postgres` being applied (it already is in code; archive it first).
