# Proposal

## Why

The API serves ranked stories from Postgres, but only dummy seed data ever gets there: the scanner still writes to a local SQLite file. Until `radar scan` writes to the same database the API reads, the feed is not real. Keeping two stores also means two schemas to maintain, so Postgres becomes the only store.

## What Changes

- **BREAKING** `radar scan` and `radar feed` use Postgres (local Docker, or Aurora DSQL) as their only store. SQLite (`radar.store`, `data/radar.sqlite`, `db_path`) is removed. No automatic import of existing SQLite data.
- New workspace library `libs/db` (package `radar-db`, import `radar_db`) shared by `apps/api` and `apps/radar`: DB settings, the connection factory (URL or DSQL IAM token), `ConfigError`, `schema.sql`, the `RankedStory` model, and the read/write repository. `apps/api` drops its own copies.
- `ranked_stories` primary key becomes `(source, external_id)` (the uuid `id` is dropped), so writes are idempotent (`INSERT ... ON CONFLICT DO UPDATE`) and the "already scored" check is a primary-key lookup. No new index, no foreign keys or sequences (DSQL-safe).
- The table now holds **every scored story, including those below the threshold**, so the scanner can skip stories it already scored. The threshold is applied at read time by both `radar feed` and the API.
- The per-user model (`users`, `user_id`, the `default` user) and the separate `stories`/`evaluations` tables go away; the flat table replaces them.
- `just lambda-build` bundles `libs/db` into the Lambda zip.
- The scanner connects with a role that can write; the API's Lambda role stays read-only.

## Capabilities

### New Capabilities

(none — the shared library is an implementation detail; behavior lands in existing capabilities)

### Modified Capabilities
- `story-store`: persistence moves from SQLite to Postgres/DSQL; no users; one flat row per story; database location/integrity and default-user requirements are replaced by Postgres configuration requirements.
- `radar-feed`: `radar feed` reads from Postgres and no longer scopes to a default user.
- `feed-database`: connection modes apply to both the API and the scanner; rows are unique per `(source, external_id)`; the table holds below-threshold stories too.
- `ranked-feed-api`: list endpoints only return stories above the score threshold.

## Impact

- New: `libs/db/` (package, `sql/schema.sql` moved from `apps/api/sql/`, tests). Root `pyproject.toml` (workspace member, ruff `src`), `uv.lock`.
- Changed: `apps/api` (imports from `radar_db`, threshold filter), `apps/radar` (`store.py` rewritten for Postgres, `cli.py`, `settings.py`, tests, new `psycopg`/`boto3` deps via `radar-db`), `justfile` (db recipes, `lambda-build`), `README.md`, `apps/api/sql/role.sql` (writer role grants), `seed.sql` (conflict target).
- Removed: SQLite store and its tests, `db_path` setting.
- Prerequisite: `add-postgres-lambda-api` is complete but unarchived; `feed-database` and `ranked-feed-api` only exist as main specs once it is archived, which this change's deltas on them depend on.
- AWS (by hand): re-run the new schema on DSQL (the table must be recreated for the new primary key — DSQL cannot alter a primary key), and grant a write role to whatever runs the scanner.
