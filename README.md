# horizon-radar

Horizon Radar is a personal intelligence system for high-signal technical awareness.

See `_docs/vision.md` for where this is headed — today it's one CLI
(`apps/radar`) scanning one source; the roadmap covers more sources,
persistence, configurable scoring, a web UI, and scheduling.

A uv workspace monorepo. Python today; see `_docs/adr/0001-domain-first-polyglot-monorepo.md`
for how other languages plug in later.

## Layout

```
apps/radar/   CLI that scans content sources, scores relevance via configured LLM
              providers, stores every scored story in Postgres, and writes
              useful ones to a dated markdown report
apps/api/     Read-only HTTP API (FastAPI on AWS Lambda) serving the ranked stories
libs/db/      Shared Postgres / Aurora DSQL layer (settings, connection, schema, repository)
_docs/        ADRs, design docs, and per-app PRDs
```

## Setup

```
cp .env.example .env   # fill in at least one provider key to scan
just sync               # uv sync --locked --all-packages
```

By default, scans try **OpenAI → Anthropic (Claude) → NVIDIA → OpenRouter**.
Set `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `NVIDIA_API_KEY` or `OPENROUTER_API_KEY`
in `.env` or the environment. A scan needs at least one key and skips providers
without one. OpenAI and Anthropic calls may incur charges; leave those keys blank
to keep using NVIDIA and OpenRouter. `feed` does not need an LLM key;
`list-free-models` needs only `OPENROUTER_API_KEY`.

## Usage

`radar` needs a database: start local Postgres first (`just db up && just db migrate`) and set
`DATABASE_URL=postgresql://radar:radar@127.0.0.1:5433/radar` in `.env`, or point it at Aurora DSQL
with a DSQL URL (below). With no `DATABASE_URL`, `scan`
and `feed` exit with a configuration error before doing anything else.

**One setting, `DATABASE_URL`, for every way to run** (local ingestion on local Postgres, local ingestion on Aurora DSQL, the Lambdas on DSQL). A plain URL is Postgres (schema `public`). A URL whose host is a DSQL cluster, `postgresql://<role>@<cluster>.dsql.<region>.on.aws/postgres`, connects with a short-lived IAM token for that role (`dsql:DbConnect`, or `DbConnectAdmin` for `admin`; any password in the URL is ignored), takes the region from the host, and uses schema `radar` (override with `DB_SCHEMA`). `radar scan` prints `PRODUCTION: scanning into Aurora DSQL at <host>` first when the URL is a DSQL cluster. There is no separate flag or `DSQL_ENDPOINT` / `DSQL_USER` setting. Running locally against DSQL also needs your AWS credentials (and `awscrt`, installed with the dev dependencies, if they come from `aws login`).

```
just radar run scan               # score new stories, store them, write output/news_YYYY_MM_DD.md
just radar run feed               # print stored stories above the score threshold (no LLM calls)
just radar run feed --threshold 50  # same, with a different threshold (no rescan needed)
just radar run list-free-models   # list OpenRouter's current free-tier catalog
```

Scored stories are stored in the `ranked_stories` table, one row per `(source, external_id)`. Every scored story is kept, including ones under the
threshold; the threshold is applied when reading. A re-run of `scan` does not re-score stories
already stored, and the markdown report is regenerated from the stored feed, so it includes
stories scored in earlier runs. The earlier `data/radar.sqlite` is no longer used and is not
imported; delete it (stories get re-scored once).

Non-secret config (which sources/providers/models, score threshold, story limit) lives in
`apps/radar/config/settings.toml` — see `_docs/prds/radar/PRD.md` for the design behind it.

## Other commands

```
just lock     # re-resolve dependencies, update uv.lock
just build    # build distributions for every workspace member
just clean    # remove build artifacts and the workspace virtualenv
just security # run all local scans (audit, gitleaks, Ruff, Semgrep, zizmor)
just ci-checks # reproduce the applicable CI checks locally (not the database tests or Lambda smoke tests)
just          # list every command (bare `just` never starts anything)
```

### Command layout

Each component owns its recipes and can be run from the repo root or from its own directory; both run the same recipe from the repository root.

| From the root | From the component directory | What |
| --- | --- | --- |
| `just db up\|down\|migrate\|status\|validate\|seed` | `cd libs/db && just migrate` | local Postgres and Flyway migrations |
| `just api dev` | `cd apps/api && just dev` | the API, against the database in `DATABASE_URL` |
| `just radar run scan` | `cd apps/radar && just run scan` | the scanner CLI |
| `just lambda build\|smoke\|deploy [api\|radar\|all]` | (root only) | Lambda packaging and deploys |
| `just audit\|secrets\|sast\|zizmor\|security\|hooks` | (root only) | security scans |

Bare `just` in the root or any component, and bare `just db|api|radar|lambda`, only list commands. The old names (`db-up`, `db-down`, `db-schema`, `db-seed`, `api-dev`, `run-radar`, `lambda-build`, `lambda-smoke`, `lambda-deploy`) still work and just forward to the commands above (`just/compatibility.just`); CI uses `just lambda-smoke`. `db-schema` now runs the Flyway migration. Layout: `justfile` (workspace recipes, module declarations), `libs/db/justfile`, `apps/*/justfile` (components), `just/lambda.just` (module), `just/security.just` and `just/compatibility.just` (imported).

Deploy settings (`.env.deploy`) are loaded only by the `lambda` commands. Every recipe ignores personal uv config (`UV_CONFIG_FILE=/dev/null`), also when run from a component directory.

## API (FastAPI on AWS Lambda) — POC

**Ratings.** Pick an optional reason, then press Bullseye, Okay or Skip. Skip hides the story from the page; `/?show=all` brings it back. `/feed`, `/text` and `radar feed` are not affected. There is **no sign-in**: anyone who can open the page can rate, which is acceptable only while there is one user. Behind CloudFront, the behavior for `/rate` must allow `POST` and forward the query string. With Origin Access Control the POST must carry the body's SHA-256 (`x-amz-content-sha256`), which `static/rate.js` adds; a client without it gets a `403`.

`apps/api` serves the ranked stories from Postgres: `GET /` (an HTML page: Jinja2 templates styled with the vendored [Pico CSS](apps/api/src/api/static/vendor/README.md), light and dark; each story has Bullseye / Okay / Skip rating buttons), `POST /rate` (stores a rating), `GET /text` (the same list as plain text; this was `GET /` before, so anything that curls `/` for text must use `/text`), `GET /feed` (JSON, `?limit=1..200`, the stable contract for any other frontend), `GET /health`, and `/static/*` (the page's stylesheets, so the Lambda must be reachable at that path behind CloudFront). The list endpoints show only stories with `score >= SCORE_THRESHOLD` (default 50; override per request with `?min_score=0..100`). `radar scan` writes the same table the API reads.

### Local (Podman or Docker Postgres)

```sh
just db up        # Postgres 16 on 127.0.0.1:5433; waits until ready; also creates the radar_test database
just db migrate   # Flyway: apply the versioned migrations (a second run does nothing)
just db seed      # dummy stories (re-runnable, explicit, local only)
just api dev      # http://127.0.0.1:8000/ (page), /text and /feed; uses DATABASE_URL from .env (the DSQL URL works too)
just db down      # stop Postgres; the data volume is kept
```

**Podman or Docker, one Compose provider.** Every `just db` command goes through `scripts/db-compose`, which picks one Compose provider and one project name (`horizon-radar`), prints the choice, and uses it for every call. Order: `COMPOSE_CMD` if set (for example `podman-compose`, `podman compose` or `docker compose`), else the first available for `CONTAINER_ENGINE` (`podman` or `docker`), else `podman-compose`, `podman compose`, `docker compose`. Different providers name and label containers differently even on the same Podman engine (`horizon-radar_db_1` against `horizon-radar-db-1`), so if containers for this project were made by another provider the command stops before changing anything and names them; use the same provider, or remove those containers yourself. `just lambda smoke` picks Podman if present and Docker otherwise (Docker when `CI` is set); override with `CONTAINER_ENGINE`.

**Tests against Postgres.** The destructive fixtures only run against the local, disposable `radar_test` database (created by `just db up`), and refuse remote or DSQL hosts, any other database name, and a database that holds Flyway history:

```sh
TEST_DATABASE_URL=postgresql://radar:radar@127.0.0.1:5433/radar_test uv run pytest
```

A database made before Flyway (from the old `schema.sql`) has no migration history: rebuild it with `just db down`, remove the volume (`podman volume rm horizon-radar_radar-pgdata`, or `docker volume rm`), then `just db up && just db migrate`.

### Database migrations (Flyway)

Flyway is the only way the schema changes. Migrations are `libs/db/sql/migrations/V<n>__<description>.sql` (V001 creates `ranked_stories`, V002 adds `prompt_version`, V003 creates `story_ratings`), configured in `flyway.toml`. Rules:

- **Applied migrations are immutable.** Change the schema with a new, higher-numbered file; `just db validate` fails on an edited file (checksum) or a badly named one.
- **One DDL statement per file**, and no foreign keys, sequences, triggers or synchronous secondary indexes, so the same file runs on local Postgres and Aurora DSQL. A new column is nullable without a default.
- Role grants (`apps/api/sql/role.sql`) and seed data (`apps/api/sql/seed.sql`) are not migrations.
- `just db status|validate|migrate` default to `local`. `production` must be named. It reads the cluster, database and role from `DATABASE_URL` (for example `postgresql://radar_dev@<cluster>.dsql.<region>.on.aws/postgres`; a password in it is ignored, and anything that is not a real `<id>.dsql.<region>.on.aws` host is refused), needs AWS credentials (the region comes from the cluster host name), always passes `-baselineOnMigrate=false` and ignores any `FLYWAY_*` variables from your shell, and generates a short-lived IAM token that only the Flyway process sees (it is never an argument, a file or output). Clean is disabled; nothing baselines or repairs automatically.

**Install.** `brew install flyway`, plus the Aurora DSQL plugin 3.0.0 (`aurora-dsql-flyway-support-3.0.0.jar`) in `~/.local/share/flyway/plugins/`, linked into Flyway's `libexec/lib/flyway/` directory. Tested pair: Flyway OSS 13.15.0 and plugin 3.0.0. **A Homebrew upgrade of Flyway replaces that directory and removes the link**; check it with `ls -l "$(brew --prefix flyway)/libexec/lib/flyway/" | grep dsql` and re-create it (`ln -s ~/.local/share/flyway/plugins/aurora-dsql-flyway-support-3.0.0.jar "$(brew --prefix flyway)/libexec/lib/flyway/"`) if it is gone. The plugin is not needed for local work.

Adopting the existing production database (comparison, approval, one-time baseline) is a separately approved procedure: see `_docs/runbooks/flyway-production-adoption.md`.

### Aurora DSQL

The schema comes from the Flyway migrations (see Database migrations above): `just db migrate production` once the production database has been adopted (a separately approved step, see the runbook). Until then production is unchanged and was created by hand. Optionally run `apps/api/sql/seed.sql` in the DSQL query editor or with `psql` (host = cluster endpoint, user `admin`, database `postgres`, `sslmode=verify-full`, password = a token from `aws dsql generate-db-connect-admin-auth-token --hostname <endpoint> --region <region>`). DSQL allows one DDL statement per transaction, which is why every migration holds one statement. Migrations against production run one at a time, one person at a time (the plugin runs without an advisory lock).

**Adding ratings to an existing database:** `story_ratings` is migration V003, followed by the `story_ratings` grant in `apps/api/sql/role.sql`; do both before deploying the API.

**`prompt_version`** is migration V002 (one nullable column). Old rows stay NULL; new scans store the first 12 hex characters of the prompt's sha256, so scores from different prompts can be told apart.

**Upgrading from the uuid-keyed table:** DSQL cannot alter a primary key, so run `DROP TABLE radar.ranked_stories` first, then migrate from V001 (primary key `(source, external_id)`). Locally: remove the volume (see above), then `just db up && just db migrate`.

Then, as `admin`, run `apps/api/sql/role.sql` one statement at a time. It gives the `radar_app` role (mapped to the Lambda IAM role) read access to `ranked_stories` and read/write access to `story_ratings`, and a `radar_ingestion` role `SELECT, INSERT, UPDATE` for running `radar scan` against DSQL (or run the scanner as `admin`).

### Lambda

One-time, by hand, on the existing function:

| Setting | Value |
| --- | --- |
| Runtime / architecture | `python3.14` / `arm64` (override build with `LAMBDA_PYTHON`, `LAMBDA_PLATFORM`, e.g. `x86_64-manylinux_2_28`) |
| Handler | `api.lambda_handler.handler` |
| Environment | `RADAR_SSM_PREFIX=/codespider/radar/api` (the Lambda reads the SecureString `<prefix>/DATABASE_URL`, for example `postgresql://radar_app@<cluster>.dsql.<region>.on.aws/postgres`), or set `DATABASE_URL` directly (a nonblank environment variable wins over SSM) |
| Optional | `SCORE_THRESHOLD` (default 50) |
| Role permission | `dsql:DbConnect` on the cluster ARN (least privilege; the role named in the URL must be mapped to the IAM role). The `admin` role needs `dsql:DbConnectAdmin` instead. Reading the parameter needs `ssm:GetParameter` on `<prefix>/DATABASE_URL` (plus `kms:Decrypt` only if the SecureString uses a customer-managed key). The value is read once per Lambda container; if the parameter is missing or blank, every invocation fails with the usual "Set DATABASE_URL" configuration error, and an SSM denial names only the AWS error code. |
| Timeout | 10 s or more |

Ship a new version (uses your AWS profile/region):

```sh
just lambda deploy api   # builds build/api-lambda.zip, uploads, waits
```

Both Lambdas have the same commands, `just lambda build|smoke|deploy [api|radar|all]` (default `all`). `just lambda deploy` ships both (the old `lambda-build|lambda-smoke|lambda-deploy` names still work). Deploys read the function names from a gitignored `.env.deploy` (copy `.env.deploy.example`: `API_LAMBDA_FUNCTION_NAME`, `RADAR_LAMBDA_FUNCTION_NAME`); it is separate from `.env`, so your API keys never reach the recipes or the `aws` CLI. A missing name fails before anything is built or uploaded.

The schema that holds `ranked_stories` is `radar` for a DSQL URL and `public` otherwise (`DB_SCHEMA` overrides). The `radar_app` role also needs `GRANT USAGE ON SCHEMA radar` `GRANT SELECT ON radar.ranked_stories` and `GRANT SELECT, INSERT, UPDATE ON radar.story_ratings`.

For the API Lambda only, do not set `DATABASE_URL`; it would override DSQL.

Startup checks that `DATABASE_URL` is set (no connection is made). If it is not, every invocation, `/health` included, fails with a configuration error in the logs.

## Radar scan on a schedule (Lambda)

`radar.lambda_handler.handler` runs one scan per invocation (fetch → skip already-scored → score → store in the database) and returns a small summary, e.g. `{"scored": 2, "attempted": 2, "skipped": 0, "useful": 1, "models_used": [...]}`. It writes no markdown report; the database is the output. Any systemic failure (database missing or unreachable, no key for an enabled provider, every provider failing on the first story) fails the invocation. One story that cannot be scored does not.

Created by hand, once (no IaC):

| Setting | Value |
| --- | --- |
| Runtime / architecture | `python3.14` / `arm64` (same `LAMBDA_PYTHON` / `LAMBDA_PLATFORM` build variables as the API) |
| Handler | `radar.lambda_handler.handler` |
| Memory / timeout | 512 MB / 5–15 min (a story can try several models at up to 60 s per call; a timeout is harmless, reruns skip stored stories) |
| Networking | no VPC (needs the public internet for Hacker News, the configured providers and the DSQL endpoint) |
| Environment | `DATABASE_URL=postgresql://radar_ingestion@<cluster>.dsql.<region>.on.aws/postgres`, `RADAR_SSM_PREFIX=/codespider/radar/ingestion` (see below) |
| Role permission | `dsql:DbConnect` on the cluster ARN, `ssm:GetParameters` on the parameter names below (plus `kms:Decrypt` only if they use a customer-managed key), and basic CloudWatch Logs. The DB role `radar_ingestion` needs `SELECT, INSERT, UPDATE` on `radar.ranked_stories` (see `apps/api/sql/role.sql`) |
| Async retries | set maximum retry attempts to 0 or 1, so a provider outage is not retried several times |
| Schedule | an EventBridge Scheduler (or rule) invoking the function once a day with `{}`; it needs its own role with `lambda:InvokeFunction` |

Lambda reads unset provider keys from SSM Parameter Store SecureStrings in one decrypted `GetParameters` call. When `DATABASE_URL` is unset or blank, it also requests `DATABASE_URL` under `$RADAR_SSM_PREFIX`. The provider parameter names are `openai-api-key`, `anthropic-api-key`, `nvidia-api-key`, and `openrouter-api-key`. Nonblank environment variables take precedence; without `RADAR_SSM_PREFIX`, no SSM call is made. Missing individual parameters are optional, and providers without a key are skipped; a scan fails if none of its configured providers has a key. A nonblank `DATABASE_URL` environment variable takes precedence over the SSM parameter. Without a database URL from either place, the invocation fails before any source or provider call. If SSM denies a request, the invocation fails without printing credentials.

Ship a new version (the build bakes `config/settings.toml` and `config/prompt.md` from your checkout into the zip):

```sh
just lambda deploy radar   # builds build/radar-lambda.zip, uploads, waits
just lambda smoke radar                                           # optional: run the built zip in the Lambda image (needs Podman or Docker)
```

After deploying, check the function without calling any provider or source:

- `{"dry_run": true}` validates settings, the prompt, the database config and the SSM keys, and returns `{"dry_run": true, "ok": true}`. It never connects to the database.
- `{"dry_run": true, "check_db": true}` also connects as the role in `DATABASE_URL` and verifies it can read, insert into and update `ranked_stories` (using statements that change nothing). It catches a wrong role, a missing IAM-to-role mapping or a missing grant, and returns `"db_checked": true`; otherwise it fails naming the database error type.

Then invoke it with `{}` once and check the feed through the API.

Settings read `config/settings.toml` and `config/prompt.md` next to the package inside the zip; set `RADAR_CONFIG_DIR` to read them from another directory.
