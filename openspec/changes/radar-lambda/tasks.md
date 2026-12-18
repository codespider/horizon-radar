# Tasks

## 1. Shared scan function

- [x] 1.1 Extract the scan loop from `cli._scan` into `radar/scan.py` (`run_scan`, `ScanSummary`, `ScanError`, no Typer imports; optional `report_dir`); make the CLI call it and print the same output; verify the existing `test_cli.py` passes unchanged and a new unit test checks the summary counts (scored, attempted, skipped, useful, models used)
- [x] 1.2 Raise `ScanError` for the systemic first-story failure and the stale OpenRouter free-model check, and map it to the same red message and exit code 1 in the CLI; verify the existing systemic-failure and stale-model tests still pass

## 2. Settings outside the monorepo

- [x] 2.1 Replace the `parents[N]` path logic in `radar/settings.py` with a config dir resolved from `RADAR_CONFIG_DIR`, else `<package parent>/config` if it exists, else `apps/radar/config`, and skip `.env` when no repo root exists; verify tests: import and load settings from a temp tree with no repo layout (zip layout), the override variable, and that the monorepo defaults are unchanged

## 3. Lambda handler

- [x] 3.1 Add `radar/lambda_handler.py` (`handler(event, context)`: INFO logging, load settings, open store, `run_scan(report_dir=None)`, return the summary dict, close the store, let errors propagate); verify tests with a fake store and mocked HTTP: summary counts, re-run reports skipped and makes no model call, systemic failure raises, one flaky story still succeeds, no report file written, no database configured fails before any HTTP call
- [x] 3.2 Add the dry-run path (`{"dry_run": true}`: settings + both keys + `check_configured` + prompt readable; no `Store.open`, no HTTP); verify tests: valid config returns the dry-run summary with `Store.open` and HTTP patched to fail, a missing API key fails naming the setting and no key value appears in the error or logs
- [x] 3.3 Add a Postgres integration test of the handler against local Postgres with mocked HTTP (skipped without `TEST_DATABASE_URL`); verify it stores rows and a second invocation skips them

## 3b. API keys from SSM

- [x] 3b.1 Add `get_settings(**overrides)` and the SSM key loader to the handler (`RADAR_SSM_PREFIX`, `<prefix>/openrouter-api-key`, `<prefix>/nvidia-api-key`, one `get_parameters(WithDecryption=True)` call, env vars win, no call when unset); verify tests with a fake SSM client: both fetched, env var wins (only the other requested), no prefix means no client, missing parameter and access denied fail naming parameter/code with no value in the error or logs, dry run also reads SSM, and the key fetch happens before any HTTP or database call

## 3c. Dry-run database check

- [x] 3c.1 Add `StoryRepository.check_access()` (the three no-change statements above) and `Store.check_access()`, and the `check_db` flag to the handler's dry run; verify a Postgres test with a SELECT-only role (raises a privilege error, row count unchanged) and a full-privilege role (passes), and handler tests: success returns `db_checked` true, privilege failure and unreachable database fail without leaking credentials, plain dry run still never opens the database

## 4. Packaging, smoke test and CI

- [x] 4.1 Add `just radar-lambda-build` producing `build/radar-lambda.zip` (Linux wheels for the configured platform, `radar`, `radar_db`, `config/settings.toml`, `config/prompt.md`) that fails clearly when `prompt.md` is missing; verify the zip lists those files, no tests or `.env`, is under 50 MB, and that removing `prompt.md` makes the recipe fail
- [x] 4.2 Add `just radar-lambda-deploy` using `RADAR_LAMBDA_FUNCTION_NAME` (separate from `LAMBDA_FUNCTION_NAME`); verify it exits non-zero naming the missing setting and uploads nothing when unset
- [x] 4.3 Refactor `lambda-smoke` into a shared private recipe and add `just radar-lambda-smoke` invoking the dry-run event (`apps/radar/tests/events/dry_run.json`, placeholder env) in the pinned Lambda image; verify both smoke recipes pass locally, and that removing `radar_db` or `config/` from the radar zip makes the radar smoke fail
- [ ] 4.4 Add a `radar-lambda-smoke` job to `.github/workflows/ci.yml` on the arm runner (copies `prompt.example.md` to `prompt.md` first); verify `uvx ruff@0.17.7 check` and `uvx zizmor@1.33.1 --offline .` are clean and the job passes on the first CI run

## 5. Documentation

- [x] 5.1 Document in `README.md` the radar Lambda: handler path, runtime/arch, memory and timeout guidance, environment variables (`RADAR_SSM_PREFIX`, `DSQL_ENDPOINT`, `DSQL_USER=radar_ingestion`, `DB_SCHEMA=radar`), role permissions (`dsql:DbConnect`, `ssm:GetParameters`), no VPC, async retry setting, a daily EventBridge Scheduler example, `RADAR_LAMBDA_FUNCTION_NAME just radar-lambda-deploy` and the post-deploy dry-run checks; verify the variable and recipe names match the justfile

## 6. End-to-end check

- [x] 6.1 Run the full suite (`uv run pytest` with `TEST_DATABASE_URL` and `REQUIRE_DB_TESTS=1`, `uvx ruff@0.17.7 check`, `just audit`) and verify all pass and the CLI behaviour is unchanged
- [ ] 6.2 In AWS: create the function, role, env vars and schedule, deploy, invoke `{"dry_run": true}` then `{}`; verify the invocation succeeds, new rows exist in `radar.ranked_stories`, the API feed shows stories above the threshold, and the scheduled run appears in CloudWatch

## Workflow follow-up

- Archive `scanner-writes-postgres` first; this change assumes its Postgres-backed scanner.
