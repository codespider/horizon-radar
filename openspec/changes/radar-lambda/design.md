# Design

## Context

`radar scan` (`radar.cli`) fetches HN stories, skips ones already stored, scores new ones through the NVIDIA → OpenRouter chain and, since `scanner-writes-postgres`, stores them in Postgres/DSQL through `radar_db`. It also writes a markdown report. The API already runs as a Lambda (zip built by `just lambda-build`, smoke-tested in the AWS base image, deployed by hand-created function + `just lambda-deploy`).

What blocks running the scanner on Lambda, observed in the code:
- `cli._scan` mixes scan logic with Typer output and `typer.Exit` (systemic failure; stale OpenRouter model check), so it cannot be called from a handler.
- `radar/settings.py` computes `REPO_ROOT = APP_DIR.parents[1]` from the package location. In a Lambda zip the package sits at `/var/task/radar`, so `APP_DIR` is `/var` and `.parents[1]` raises `IndexError` at import. Config and prompt paths also assume `apps/radar/config`.
- `config/prompt.md` is gitignored (a personal prompt); only `prompt.example.md` is in git. CI has no `prompt.md`.
- The scan writes `output/news_*.md`; Lambda's filesystem is read-only except `/tmp`.

## Goals / Non-Goals

**Goals:**
- A scheduled Lambda invocation does exactly what `radar scan` does to the database, reports failure to the scheduler, and returns a small summary.
- One scan implementation shared by CLI and Lambda.
- Packaging, deploy and smoke test that mirror the API's.

**Non-Goals:**
- Airflow or any workflow engine; per-source or per-user schedules; fan-out per story; Step Functions.
- Infrastructure as code. The function, role, secrets, schedule rule and DSQL grants are created by hand, as for the API.
- A VPC, container images, Secrets Manager/SSM integration (see Open Questions), or writing the markdown report anywhere on Lambda.

## Decisions

1. **Extract the scan into `radar/scan.py`.** `run_scan(settings, store, *, report_dir: Path | None) -> ScanSummary` holds the loop currently in `cli._scan`. It has no Typer imports: the systemic-failure and stale-free-model cases raise `ScanError(message)`, and `ScanSummary` carries `scored`, `attempted`, `skipped`, `useful`, `models_used`. The CLI catches `ScanError`, prints the same red message, and exits 1; it prints the same summary lines as today and passes `report_dir=settings.output_dir` so the report is still written. The handler passes `report_dir=None`. Alternative: have the handler call the Typer command via `CliRunner` — rejected, it would couple Lambda behaviour to terminal output and exit codes.

2. **Handler `radar.lambda_handler.handler(event, context)`.** Event is ignored except `dry_run`. Flow: configure logging (INFO), load settings, `Store.open(settings)` (fails fast before any network call, already implemented), `run_scan(..., report_dir=None)`, return `summary.model_dump()`; close the store in `finally`. Any exception propagates, which Lambda reports as a failed invocation. A per-story scoring failure is not an exception (already how the evaluator works). Alternative: catch and return an error JSON — rejected, the schedule and CloudWatch alarms key off invocation errors.

3. **Dry run.** `{"dry_run": true}` loads settings (this validates the TOML and requires both API keys, pydantic names the missing field, never the value), calls `check_configured` (no connection), checks the prompt file is readable, and returns `{"dry_run": true, "ok": true}`. It never calls `Store.open`, which is why the smoke test needs no database or real keys. A second flag, `{"dry_run": true, "check_db": true}`, additionally connects and verifies the role's privileges with statements that change nothing: `SELECT 1 FROM t LIMIT 1`, `INSERT INTO t SELECT * FROM t WHERE false` and `UPDATE t SET title = title WHERE false` (Postgres checks privileges at execution even when no row matches). It is the post-deploy check that catches a wrong `DSQL_USER`, a missing IAM-to-role mapping or a missing grant before a real run spends provider calls. The DSQL behaviour of these statements is verified by hand on the cluster, since the smoke test cannot reach it.

4. **Settings that work outside the monorepo.** Compute paths defensively: the config directory is `RADAR_CONFIG_DIR` if set, else `<package parent>/config` if that directory exists (the zip layout `/var/task/config`), else `apps/radar/config` (monorepo). The `.env` path is only used when a repo root can be found (a `pyproject.toml` workspace above the package); otherwise it is skipped. No `parents[N]` indexing. Secrets stay environment-only (`.env` locally, Lambda environment variables in AWS). Alternative: move `config/` inside the package — rejected, it changes where people edit `settings.toml` and `prompt.md`.

5. **API keys from SSM Parameter Store.** The keys live in SecureString parameters `/codespider/radar/ingestion/openrouter-api-key` and `/codespider/radar/ingestion/nvidia-api-key`. One env var, `RADAR_SSM_PREFIX=/codespider/radar/ingestion`, enables it; the suffixes are fixed (`openrouter-api-key`, `nvidia-api-key`). At the start of every invocation (dry run included) the handler requests the missing keys in one `ssm:GetParameters(WithDecryption=True)` call and passes them to `Settings` as init values. Environment variables win, so local `.env` use and tests are unchanged, and unset prefix means no SSM call. No caching: the function runs about once a day. Errors name the parameter or the AWS error code only, never a value. IAM: `ssm:GetParameters` on the two parameter ARNs, plus `kms:Decrypt` only if the parameters use a customer-managed key (the default `aws/ssm` key needs nothing extra). Alternatives: plain Lambda env vars (readable by anyone with `lambda:GetFunctionConfiguration`) and the Lambda Parameters and Secrets extension layer (extra moving part for a daily job) — both rejected.

6. **Packaging mirrors the API.** `just radar-lambda-build`: `uv export --package radar --frozen --no-dev --no-emit-workspace` → `uv pip install --target` with the same `lambda_platform`/`lambda_python` variables → copy `apps/radar/src/radar`, `libs/db/src/radar_db`, `apps/radar/config/settings.toml` and `apps/radar/config/prompt.md` into `build/radar-lambda/` (config under `config/`) → `build/radar-lambda.zip`. The recipe fails if `prompt.md` is missing. `typer` is installed though the handler does not use it (it is a radar dependency); the size cost is negligible. `just radar-lambda-deploy` uses `RADAR_LAMBDA_FUNCTION_NAME` (separate from the API's `LAMBDA_FUNCTION_NAME`) and `aws lambda update-function-code`.

7. **One smoke implementation, two targets.** The existing `lambda-smoke` body becomes a private recipe parameterised by zip, handler, event file and `-e` variables; `lambda-smoke` and `radar-lambda-smoke` call it. The radar event is `apps/radar/tests/events/dry_run.json`, with placeholder env (`DSQL_ENDPOINT`, `OPENROUTER_API_KEY`, `NVIDIA_API_KEY`). The same AWS base-image digest is used. In CI the radar job copies `prompt.example.md` to `prompt.md` first (CI-only; the file is gitignored locally).

8. **Runtime settings (by hand, documented):** runtime `python3.14`, arm64, handler `radar.lambda_handler.handler`, memory 512 MB, timeout 5–15 min (providers are called with a 30 s HTTP timeout and a story can fall through several candidates; `story_limit` is 3 today), no VPC (needs the public internet to reach HN/NVIDIA/OpenRouter and the public DSQL endpoint). Role: `dsql:DbConnect` on the cluster, `ssm:GetParameters` on the two parameters, logs. `DSQL_USER=radar_ingestion`, `DB_SCHEMA=radar`, `DSQL_ENDPOINT`. A timeout mid-scan is harmless: every story is committed individually and a rerun skips stored stories.

9. **Schedule and retries.** An EventBridge Scheduler (or rule) invokes the function once a day with `{}`. Async invocation retries failed runs (default 2); runs are idempotent, but a systemic failure would repeat provider calls, so set maximum retry attempts to 0 or 1 on the function. A CloudWatch alarm on the `Errors` metric is left to the operator.

## Risks / Trade-offs

- [Handler import fails in the zip layout (`IndexError` in settings)] → decision 4 plus a test that imports `radar` from a tree with no repo layout; the smoke test catches it in the real image.
- [Timeout leaves a partially processed run] → per-story commits + skip-already-scored make reruns resume; set timeout comfortably above worst case for the configured `story_limit`.
- [SSM is one more dependency at start: throttling, missing permission or a wrong prefix fails the run] → fails fast with a clear error naming the parameter or code, before any provider or database call.
- [Free-tier provider outages make scheduled runs fail loudly] → intended (alarms), but could be noisy; the systemic check only fires on the first story that needs scoring.
- [DSQL optimistic-concurrency conflicts if two scans overlap] → daily schedule makes overlap unlikely; writes are single-statement upserts.
- [`prompt.md` is a personal, gitignored file] → the build bakes the developer's local copy into the zip; deploying from a machine without it fails by design.
- [CI smoke uses the example prompt] → only proves the package starts, not prompt quality.

## Migration Plan

1. Archive `scanner-writes-postgres` once its DSQL steps are done (this change builds on it).
2. Create the function by hand (settings in decision 8), set env vars and the `radar_ingestion` DSQL role/IAM mapping.
3. `RADAR_LAMBDA_FUNCTION_NAME=<fn> just radar-lambda-deploy`; invoke with `{"dry_run": true}`, then `{}` once and check the feed through the API.
4. Create the daily schedule. Rollback: disable the schedule and redeploy the previous zip; the table and API are unaffected.

## Open Questions

- Run time of day and the retry setting for the schedule (operator choice, no code impact).
