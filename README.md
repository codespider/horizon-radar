# horizon-radar
Horizon Radar — A personal intelligence system for high-signal technical awareness.

See `_docs/vision.md` for where this is headed — today it's one CLI
(`apps/radar`) scanning one source; the roadmap covers more sources,
persistence, configurable scoring, a web UI, and scheduling.

A uv workspace monorepo. Python today; see `_docs/adr/0001-domain-first-polyglot-monorepo.md`
for how other languages plug in later.

## Layout

```
apps/radar/   CLI that scans content sources, scores relevance via free LLM
              providers, stores every scored story in a local SQLite file, and writes
              useful ones to a dated markdown report
_docs/        ADRs, design docs, and per-app PRDs
```

## Setup

```
cp .env.example .env   # fill in OPENROUTER_API_KEY, NVIDIA_API_KEY
just sync               # uv sync --all-packages
```

## Usage

```
just run-radar scan               # score new stories, store them, write output/news_YYYY_MM_DD.md
just run-radar feed               # print stored stories above the score threshold (no LLM calls)
just run-radar feed --threshold 50  # same, with a different threshold (no rescan needed)
just run-radar list-free-models   # list OpenRouter's current free-tier catalog
```

Scored stories are stored in `data/radar.sqlite` (relative to the working directory, gitignored;
override with the `DB_PATH` env var). Every scored story is kept, including ones under the
threshold; the threshold is applied when reading. A re-run of `scan` does not re-score stories
already stored, and the markdown report is regenerated from the stored feed, so it includes
stories scored in earlier runs. See `_docs/prds/radar/PRD-persistence.md`.

Non-secret config (which sources/providers/models, score threshold, story limit) lives in
`apps/radar/config/settings.toml` — see `_docs/prds/radar/PRD.md` for the design behind it.

## Other commands

```
just lock     # re-resolve dependencies, update uv.lock
just build    # build distributions for every workspace member
just clean    # remove build artifacts and the workspace virtualenv
just security # run all local security scans (audit, gitleaks, Ruff, Semgrep, zizmor)
```

## API (FastAPI on AWS Lambda) — POC

`apps/api` serves the ranked stories from Postgres: `GET /` (plain text), `GET /feed` (JSON, `?limit=1..200`), `GET /health`. `radar scan` still uses SQLite; the API reads dummy data for now.

### Local (Docker Postgres)

```sh
just db-up        # Postgres 16 on 127.0.0.1:5433
just db-schema    # create ranked_stories (re-runnable)
just db-seed      # dummy stories (re-runnable)
just api-dev      # http://127.0.0.1:8000/  and /feed
```

Optional Postgres integration tests: `TEST_DATABASE_URL=postgresql://radar:radar@127.0.0.1:5433/radar uv run pytest apps/api`.

### Aurora DSQL (by hand, no migrations yet)

Run `apps/api/sql/schema.sql`, then `apps/api/sql/seed.sql`, in the DSQL query editor or with `psql` (host = cluster endpoint, user `admin`, database `postgres`, `sslmode=require`, password = a token from `aws dsql generate-db-connect-admin-auth-token --hostname <endpoint> --region <region>`). DSQL allows one DDL statement per transaction; `schema.sql` is a single statement.

Then, as `admin`, run `apps/api/sql/role.sql` one statement at a time. It gives the `radar_app` role (mapped to the Lambda IAM role) read access to `ranked_stories`.

### Lambda

One-time, by hand, on the existing function:

| Setting | Value |
| --- | --- |
| Runtime / architecture | `python3.14` / `arm64` (override build with `LAMBDA_PYTHON`, `LAMBDA_PLATFORM`, e.g. `x86_64-manylinux_2_28`) |
| Handler | `api.lambda_handler.handler` |
| Environment | `DSQL_ENDPOINT=<cluster>.dsql.<region>.on.aws`, `DSQL_USER=radar_app`, `DB_SCHEMA=radar` (`DSQL_REGION` optional; defaults to `AWS_REGION`) |
| Role permission | `dsql:DbConnect` on the cluster ARN (least privilege). Without `DSQL_USER` the app logs in as `admin` and needs `dsql:DbConnectAdmin` instead |
| Timeout | 10 s or more |

Ship a new version (uses your AWS profile/region):

```sh
LAMBDA_FUNCTION_NAME=<function> just lambda-deploy   # builds build/lambda.zip, uploads, waits
```

`DB_SCHEMA` is the schema that holds `ranked_stories` (default `public`, which local Docker uses). The `radar_app` role also needs `GRANT USAGE ON SCHEMA radar` and `GRANT SELECT ON radar.ranked_stories`.

Do not set `DATABASE_URL` on the Lambda; it would override DSQL.
