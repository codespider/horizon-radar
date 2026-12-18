# Design

## Context

`apps/radar` is the only workspace member and persists to SQLite (`radar.store`). See proposal.md for motivation. This change adds a read-only HTTP side next to it and leaves the scanner alone. The user owns the AWS side (Lambda function, Aurora DSQL cluster, CloudFront + DNS in front) and applies DDL by hand; there is no migration tool yet.

Aurora DSQL is Postgres-compatible but restricted: no foreign keys, sequences or triggers; IAM-token auth (no passwords); TLS required; DDL limited to one statement per transaction; indexes are built with `CREATE INDEX ASYNC`. The local Docker Postgres is plain Postgres.

## Goals / Non-Goals

**Goals:**
- Prove Lambda → DSQL → HTTP response end to end with dummy data.
- Identical app and SQL locally (Docker Postgres) and on AWS.
- One `just` command to build and deploy.

**Non-Goals:**
- Migrating `radar scan`/`radar feed` off SQLite, copying existing SQLite data, migrations tooling.
- UI design, auth, caching, pagination beyond `limit`, users/multi-tenancy, indexes.
- Infrastructure as code; Lambda function, role, CloudFront and DNS are created by hand.

## Decisions

1. **New workspace member `apps/api`, separate from `apps/radar`.** The Lambda zip should not carry typer, the scanner or provider clients, and the API needs no scanner code. Alternative: add a `serve` command to radar — rejected: bigger zip, couples deploy cadence.

2. **FastAPI + Mangum.** Mangum adapts API Gateway / Function URL events to ASGI, so `uvicorn` runs the identical app locally. Handler: `api.lambda_handler.handler`.

3. **psycopg 3 (sync), one connection per request.** A POC with a tiny query; sync code is simplest and DSQL tokens/connection lifetimes make connection reuse more trouble than it is worth. FastAPI runs sync endpoints in a threadpool. Alternative: asyncpg — rejected, extra complexity for no benefit here.

4. **Connection mode by configuration.** `DATABASE_URL` set → plain connect (local). Else `DSQL_ENDPOINT` set → `boto3` `dsql` client `generate_db_connect_admin_auth_token`, user `admin`, database `postgres`, `sslmode=require`. Neither → configuration error. `DSQL_USER` (default `admin`) selects the database role: `admin` uses the admin token (`dsql:DbConnectAdmin`); any other name uses the normal token (`dsql:DbConnect`). The Lambda runs as read-only role `radar_app`, an existing role, granted by `sql/role.sql`.

5. **One flat, DSQL-safe table `ranked_stories`.** Denormalised read model: `id uuid PRIMARY KEY DEFAULT gen_random_uuid()`, `source`, `external_id`, `title`, `url`, `points`, `comments`, `score int`, `reasoning`, `provider`, `model`, `scored_at timestamptz`. `CREATE TABLE IF NOT EXISTS` makes it re-runnable, no indexes (dummy-sized data; `CREATE INDEX ASYNC` is Aurora-only syntax and would break the shared file). UUID key avoids sequences. The real normalised schema (users/stories/evaluations) returns when the scanner moves to Postgres. Ordering is `score DESC, scored_at DESC`, same as `radar feed`.

6. **Packaging: zip, not container.** `uv pip install --target build/ --python-platform aarch64-manylinux2014 --python-version 3.14 --only-binary :all:` from the locked requirements (`uv export`), then copy `src/api` and zip. Cross-platform build works from macOS. Architecture (`arm64` default) and runtime are `just` variables so they can match the function. Direct upload limit is 50 MB zipped; if exceeded, switch to S3 upload. Alternative: container image — rejected as heavier for a POC.

7. **Deploy via AWS CLI.** `aws lambda update-function-code --function-name "$LAMBDA_FUNCTION_NAME" --zip-file fileb://…` then wait for the update. Uses the developer's profile/region from the environment. Function config (env vars, role, handler, runtime) is set by hand once.

8. **Configuration via pydantic-settings** (`DATABASE_URL`, `DSQL_ENDPOINT`, `DSQL_REGION` defaulting to `AWS_REGION`), consistent with `radar`. The endpoint's repository layer is injected through a FastAPI dependency so tests use a fake.

9. **Errors:** DB errors map to `503` with a generic body; details go to logs without credentials.

## Risks / Trade-offs

- [DSQL behaviour differs from Docker Postgres] → keep SQL to a plain `CREATE TABLE`, `INSERT`, `SELECT`; verify the DDL on DSQL by hand as an explicit task.
- [`boto3` and `psycopg` wheel availability for Python 3.14 on Lambda] → build with `--only-binary`; if no 3.14 wheel exists, fall back to the Lambda runtime version that does and update the `just` variable.
- [Public endpoint exposes the list] → only public HN links and scores, behind the user's CloudFront; auth is a follow-up. The user will turn the POC off afterwards.
- [Role setup is manual] → `role.sql` is run by hand once; the Lambda role has only `SELECT` on `ranked_stories`.
- [SQLite and Postgres diverge] → the API reads dummy data only; reconciling with the scanner is the next change.

## Open Questions

- Exact Lambda runtime/architecture of the existing function (assumed `python3.14`, `arm64`); override via `just` variables if different.
