# Tasks

## 1. Database files and local Postgres

- [x] 1.1 Add `docker-compose.yml` (Postgres, named volume, localhost-only port) and `just db-up` / `db-down`; verify `just db-up` yields a connectable database
- [x] 1.2 Add `apps/api/sql/schema.sql` (`ranked_stories`, re-runnable, no FKs/sequences/indexes) and `just db-schema`; verify running it twice succeeds on local Postgres
- [x] 1.3 Add `apps/api/sql/seed.sql` (a handful of dummy stories, re-runnable) and `just db-seed`; verify rows exist after running it
- [x] 1.4 Document in the README how to run the schema and seed on Aurora DSQL by hand (one statement per transaction note); verify the commands as written

## 2. API app

- [x] 2.1 Create workspace member `apps/api` (pyproject, `src/api`), add to root workspace and ruff `src`, add deps (`fastapi`, `mangum`, `psycopg[binary]`, `boto3`; `uvicorn`, `httpx`, `pytest` dev); verify `uv sync --all-packages` and `uv lock --check` pass
- [x] 2.2 Implement settings and the connection factory (URL mode, DSQL IAM-token mode, config error); verify unit tests with a stubbed boto3 client cover the three modes and that no token is logged
- [x] 2.3 Implement the feed repository (`score DESC, scored_at DESC`, limit) and the injected dependency; verify an integration test against local Postgres passes (skipped when `TEST_DATABASE_URL` is unset)
- [x] 2.4 Implement `GET /`, `GET /feed`, `GET /health`, limit validation, 503 handling; verify endpoint tests with a fake repository cover ordering, empty, limit 422, DB failure body has no secrets, health without DB
- [x] 2.5 Add `lambda_handler.handler` (Mangum) and a test that a `GET /health` Function URL event returns 200; verify the test passes
- [x] 2.6 Add `just api-dev` (uvicorn with reload); verify `curl localhost:8000/` shows the seeded ranking

## 3. Lambda packaging and deploy

- [x] 3.1 Add `just lambda-build` producing `build/lambda.zip` for the configured architecture/runtime from the locked deps; verify the zip lists Linux wheels, `api/lambda_handler.py`, and no tests/.env, and its size is under 50 MB
- [x] 3.2 Add `just lambda-deploy` (build, `aws lambda update-function-code`, wait) that fails clearly without `LAMBDA_FUNCTION_NAME`; verify the missing-name failure and, with AWS access, a real deploy
- [x] 3.3 Document required Lambda configuration in the README (handler path, runtime, arch, env vars `DSQL_ENDPOINT`/`DSQL_REGION`, role permission `dsql:DbConnectAdmin`); verify the doc matches the justfile variables

## 4. End-to-end check

- [x] 4.1 Run schema + seed on the real DSQL cluster, deploy, and verify the CloudFront URL returns the seeded ranked list in plain text
- [x] 4.2 Run the full suite (`pytest`, `uvx ruff@0.17.7 check`, `just audit`) and verify all pass; confirm the SQLite `radar` tests are unaffected
