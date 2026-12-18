# Proposal

## Why

The ranked stories live in a local SQLite file, so nothing can serve them over the web. We want a first end-to-end slice on AWS: a Lambda that reads ranked stories from Aurora DSQL (Postgres-compatible) and returns them over HTTP. This is a throwaway POC to prove the path (Lambda → DSQL → response) with dummy data, before any UI design or scan migration.

## What Changes

- New workspace app `apps/api`: a FastAPI service wrapped with Mangum so the same app runs under `uvicorn` locally and as an AWS Lambda handler.
- `GET /` returns the ranked stories as plain text; `GET /feed` returns the same as JSON; `GET /health` returns OK without touching the database.
- New Postgres-compatible DDL file (`schema.sql`) that the user runs by hand against Aurora DSQL, and that also initialises the local Postgres. A `seed.sql` loads dummy ranked stories.
- Local development uses Postgres in Docker (`docker-compose.yml`); on Lambda the same code connects to Aurora DSQL with IAM-token auth. The environment decides which.
- `justfile` recipes to start/stop local Postgres, load schema and seed, run the API locally, build a Lambda-friendly zip, and deploy it to the existing function.
- **Not changed:** `radar scan` / `radar feed` keep using SQLite. Moving the scanner's store to Postgres, migrations, UI design, auth, CloudFront/DNS are follow-ups.

## Capabilities

### New Capabilities
- `ranked-feed-api`: HTTP endpoints that serve the ranked stories from Postgres as plain text and JSON.
- `feed-database`: the Postgres/Aurora DSQL schema, the dummy seed data, and how the service connects locally (plain URL) versus on AWS (IAM token).
- `lambda-deployment`: building a Lambda-compatible package of the API and deploying it to an existing function with one command.

### Modified Capabilities

(none — the SQLite store specs are untouched)

## Impact

- New: `apps/api/` (package, tests, SQL files), `docker-compose.yml`, new `just` recipes, README section.
- Changed: root `pyproject.toml` (workspace member, ruff `src`), `uv.lock`.
- New runtime dependencies: `fastapi`, `mangum`, `psycopg[binary]`, `boto3` (DSQL token generation), `uvicorn` (dev).
- AWS (done by the user by hand): run the DDL and seed in DSQL, give the Lambda role `dsql:DbConnectAdmin` on the cluster, set the Lambda environment variables.
