# Design

## Context

`apps/radar` persists to SQLite through `radar.store.Store` (users, stories, evaluations; `has_evaluation`, `refresh_story`, `save`, `list_feed`). `apps/api` reads a flat `ranked_stories` table through its own `api.db.connect`, `api.settings.Settings` and `api.repository`. The table has a random uuid key and only contains seed data. The API Lambda connects to Aurora DSQL as the read-only role `radar_app`. See proposal.md for why.

Aurora DSQL constraints still apply: no foreign keys, sequences or triggers, IAM-token auth, one DDL statement per transaction, and a primary key cannot be altered after creation.

## Goals / Non-Goals

**Goals:**
- One DB layer (settings, connect, schema, model, read/write) used by both apps, so the table shape cannot drift.
- The scanner behaves as today (skip already-scored, refresh metadata, same report and feed output) with Postgres as the only store.
- Same SQL on local Docker Postgres and on DSQL.

**Non-Goals:**
- Importing existing SQLite data; multi-user support; migration tooling; changing scoring, providers or the report format.
- Connection pooling or async access.

## Decisions

1. **`libs/db` workspace library (`radar-db`, import `radar_db`).** Contents: `DbSettings`, `connect()`, `ConfigError`, `RankedStory`, a `StoryRepository` with `list_ranked(limit, min_score)`, `has_story(source, external_id)`, `save(scored)`, `refresh(story)`, and `sql/schema.sql`. Both apps depend on it via `radar-db = { workspace = true }`. Alternatives: `radar` imports from `api` (drags FastAPI/Mangum into the scanner, wrong direction); copy the code (drift). The lib depends only on `psycopg`, `boto3`, `pydantic`, `pydantic-settings`. It owns no scanner models: `radar` maps its `ScoredStory` to a plain row type the lib accepts, so the lib does not import `radar`.

2. **Settings.** `DbSettings` (database_url, dsql_endpoint, db_schema, dsql_user, dsql_region) is a `BaseSettings` in the lib. `api.settings.Settings` and `radar.settings.Settings` inherit from it so one set of env vars (`DATABASE_URL`, `DSQL_ENDPOINT`, …) works for both, and radar still reads the repo-root `.env`. Connection mode logic is unchanged from `api.db.connect` (URL wins, else DSQL, else `ConfigError`).

3. **Primary key `(source, external_id)`, drop `id`.** Writes use `INSERT ... ON CONFLICT (source, external_id) DO UPDATE`. A key lookup answers "already scored". No secondary index is needed for the scanner's access pattern. The feed query (`score >= %s ORDER BY score DESC, scored_at DESC LIMIT`) is a scan, fine at this size; an index is a follow-up (`CREATE INDEX ASYNC` is DSQL-only syntax, so it cannot live in the shared file). Alternative: keep the uuid and add a unique index — rejected, more DDL and breaks "no indexes". Because DSQL cannot alter a primary key, the table is recreated (see Migration Plan), and the schema stays `CREATE TABLE IF NOT EXISTS`.

4. **Two distinct writes, matching the specs.** `refresh(story)` is `UPDATE ... SET title, url, points, comments WHERE (source, external_id)` and never touches score fields. `save(scored)` is the upsert of the full row, executed as one statement in its own transaction, which is the atomicity guarantee. The scanner only calls `save` for keys that `has_story` reported absent, so the upsert's `DO UPDATE` is for idempotent retries, not for re-scoring.

5. **Flat table holds all scored stories; threshold applied at read time (design decision).** Dedup needs below-threshold stories stored, which the previous `ranked_stories` ("ranked feed") did not assume. The alternative — store only useful stories and re-score the rest every run — wastes model calls and would break the "no model call for already-scored story" requirement. Consequences: `radar feed` and the report filter with `score >= threshold` (same as today); the API gets a configured threshold (`SCORE_THRESHOLD`, default 50, matching `config/settings.toml`) plus an optional `min_score` query override. The default is duplicated in API config because the API does not read radar's TOML; a mismatch only changes what the web view shows. Unscored stories are no longer persisted (the old "story row without evaluation" state disappears).

6. **Radar store boundary.** `radar.store` becomes a thin adapter over the lib: it keeps the names the CLI uses (`has_evaluation`, `refresh_story`, `save`, `list_feed`) so `cli.py` changes are small, and keeps `has_usable_external_id` and the `external_id` guard. `_open_store` opens a connection check up front, so a missing or unreachable database fails before fetching sources or calling models. The CLI's `Store` is injectable so CLI tests use an in-memory fake.

7. **One connection per operation vs per scan.** The scanner holds one connection for the whole scan (a scan can take minutes between model calls, but DSQL tokens are only needed at connect time; DSQL closes connections after one hour). If a write hits a closed connection the scan fails with a clear error; a rerun resumes cheaply because scored stories are skipped. The API keeps one connection per request.

8. **Roles.** The scanner runs from a developer machine or other job with credentials that can write (local: URL user; DSQL: `admin` or a dedicated `radar_ingestion` role). `role.sql` gains `GRANT SELECT, INSERT, UPDATE ON radar.ranked_stories TO radar_ingestion`. The Lambda's `radar_app` stays `SELECT`-only.

9. **Packaging.** `lambda-build` already exports locked deps with `--no-emit-workspace`; it additionally copies `libs/db/src/radar_db` into the zip. `libs/db/sql/schema.sql` stays out of the zip (run by hand).

10. **Tests.** Lib: unit tests for `connect` modes (moved from `apps/api/tests/test_db.py`) and Postgres integration tests for the repository (skipped without `TEST_DATABASE_URL`, as now). Radar: `test_store.py` rewritten against the same Postgres test fixture; `test_cli.py` uses a fake store. API: tests keep a fake repository and gain threshold cases.

## Risks / Trade-offs

- [Primary key change needs table recreation on DSQL] → documented one-time `DROP TABLE` + schema run by hand; the table only contains dummy data today.
- [Scanner now requires a database to run at all; no offline mode] → fail fast with a clear message; `just db-up` for local use.
- [Threshold default duplicated between radar TOML and API config] → documented in both; consider one source later.
- [Feed query is a full scan without an index] → fine at current volume (story_limit is small); revisit with `CREATE INDEX ASYNC` on DSQL when needed.
- [Long-lived scanner connection can drop] → fail loudly; reruns skip scored stories.
- [Existing SQLite history is abandoned] → accepted; stories are re-scored once on first run (small `story_limit`).
- [DSQL optimistic concurrency conflicts on concurrent writers] → single scanner at a time today; not handled.

## Migration Plan

1. Archive `add-postgres-lambda-api` (so `feed-database` and `ranked-feed-api` exist as main specs).
2. Local: `docker compose down -v`, `just db-up db-schema db-seed`.
3. DSQL: drop the old `radar.ranked_stories`, run the new schema, then `role.sql` (one statement per transaction), then re-seed or run a scan.
4. Deploy the Lambda (`just lambda-deploy`) with `SCORE_THRESHOLD` if different from 50.
5. Rollback: redeploy the previous zip and restore the old table; the scanner change is code-only and reverts with git.

## Open Questions

- Whether to give the scanner a dedicated `radar_ingestion` DSQL role or run it as `admin` for now (either works with the same code; only `role.sql` differs).
