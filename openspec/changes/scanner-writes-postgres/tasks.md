# Tasks

## 1. Shared library `libs/db`

- [x] 1.1 Create workspace member `libs/db` (package `radar-db`, import `radar_db`, deps `psycopg[binary]`, `boto3`, `pydantic`, `pydantic-settings`); add it to root `[tool.uv.workspace]` and ruff `src`; verify `uv sync --all-packages` and `uv lock --check` pass
- [x] 1.2 Move `DbSettings`, `connect()` and `ConfigError` from `apps/api` into `radar_db`, and move `test_db.py` with them; verify the three connection-mode tests pass and no token is logged
- [x] 1.3 Move `sql/schema.sql` to `libs/db/sql/schema.sql` with primary key `(source, external_id)` and no `id` column; update `just db-schema` and `seed.sql` (conflict target `(source, external_id)`); verify running schema and seed twice succeeds on local Postgres
- [x] 1.4 Implement `RankedStory` and `StoryRepository` (`list_ranked(limit, min_score)`, `has_story`, `save`, `refresh`); verify Postgres integration tests (skipped without `TEST_DATABASE_URL`) cover: save then read back intact, double save keeps one row, refresh changes only metadata, same external id in two sources, below-threshold row stored, ordering `score DESC, scored_at DESC`, `score >= min_score` includes equal

## 2. API on the shared library

- [x] 2.1 Make `api.settings.Settings` extend `DbSettings`, add `score_threshold` (env `SCORE_THRESHOLD`, default 50), import `RankedStory`/repository from `radar_db`, delete the duplicated modules; verify existing API tests pass unchanged apart from imports
- [x] 2.2 Add the `min_score` query parameter (0–100) to `GET /` and `GET /feed` and apply the configured threshold by default; verify endpoint tests cover hidden below-threshold story, equal-score inclusion, `min_score` override, and `min_score=101` → 422
- [x] 2.3 Update `lambda-build` to copy `libs/db/src/radar_db` into the zip; verify the zip contains `radar_db/` and `api/`, no tests/.env, and is under 50 MB

## 3. Scanner on Postgres

- [x] 3.1 Make `radar.settings.Settings` extend `DbSettings` and remove `db_path`; verify settings load from the repo-root `.env` with `DATABASE_URL` set
- [x] 3.2 Rewrite `radar.store` as an adapter over `StoryRepository` keeping `has_evaluation`, `refresh_story`, `save`, `list_feed` and the `external_id` guard; delete the SQLite code and schema; verify rewritten `test_store.py` (Postgres fixture) covers persistence of below-threshold rows, dedup/skip, metadata refresh leaving score untouched, blank `external_id` rejection, and feed ordering/threshold
- [x] 3.3 Update `cli.py` `_open_store` to connect up front and exit non-zero with a credential-free message on `ConfigError` or connection failure, before any source or model call; verify CLI tests for no-database-configured and unreachable-database
- [x] 3.4 Keep `scan` summary (skipped count), report export and `radar feed` behavior on the new store; verify the existing `test_cli.py` scenarios pass with a fake store and one end-to-end scan against local Postgres with mocked HTTP

## 4. Docs, roles and cleanup

- [x] 4.1 Add `GRANT SELECT, INSERT, UPDATE ON radar.ranked_stories TO radar_ingestion` to `role.sql`; verify the file's comments say which role runs the scanner and that `radar_app` stays `SELECT` only
- [x] 4.2 Update `README.md`: scanner needs Postgres (`just db-up`, `DATABASE_URL`/`DSQL_*`), `SCORE_THRESHOLD`, the one-time DSQL table recreation, removal of `data/radar.sqlite`; verify commands as written against the justfile
- [x] 4.3 Remove SQLite leftovers (`db_path`, docs mentions); verify `rg -i sqlite` finds nothing outside archived changes and `.gitignore`

- [x] 4.4 Check mandatory database config at API startup (FastAPI lifespan, Mangum `lifespan="on"`) without connecting; verify tests for missing config, URL-only, DSQL-only (no connect, no AWS call) and that the Lambda image fails an invocation with no config

## 5. End-to-end check

- [x] 5.1 Against local Postgres: `just db-up db-schema`, run `radar scan`, then `curl localhost:8000/feed`; verify the scanned stories above threshold appear, a second scan reports all skipped, and `radar feed` matches the API ordering
- [ ] 5.2 Against DSQL: recreate the table with the new schema, run a scan, deploy the Lambda, and verify the CloudFront URL shows the scanned stories
- [x] 5.3 Run the full suite (`pytest`, `uvx ruff@0.17.7 check`, `just audit`); verify all pass

## Workflow follow-up

- Archive `add-postgres-lambda-api` before archiving this change, since its deltas modify `feed-database` and `ranked-feed-api`.
