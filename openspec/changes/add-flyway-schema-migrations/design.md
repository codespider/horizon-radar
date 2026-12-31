# Design

## Context

- Schema today: `libs/db/sql/schema.sql` (both tables, `prompt_version` already inlined) plus two dated, re-runnable catch-up scripts. They are applied by `just db-schema` (local, via `psql` in the compose container) or by hand in the DSQL query editor. `ranked_stories` is read by the API and written by the scanner; `story_ratings` belongs to the in-flight `add-reader-ratings`.
- Four test modules load `schema.sql` directly after `DROP TABLE`: `libs/db/tests/test_repository_pg.py`, `apps/radar/tests/test_store.py`, `test_cli.py`, `test_radar_lambda_handler.py`. They are gated on `TEST_DATABASE_URL`.
- Local DB is `postgres:16` in `compose.yaml` on `127.0.0.1:5433`, user, password and database all `radar`. Production is Aurora DSQL, database `postgres`, schema `radar`, reached with an IAM token (`radar_db` already does this in Python).
- Installed: `just` 1.60.0 (CI pins `rust-just@1.59.0`), Flyway OSS 13.15.0 with the Aurora DSQL plugin 3.0.0 (discovered, never connected), Podman 6.2.1, AWS CLI.
- Observed with a throwaway justfile on both 1.59.0 and 1.60.0: a module with `set working-directory := ".."` runs from the parent both via `just sub foo` and from inside `sub/`. `export` variables of the root are visible in a module only when invoked from the root, so a component run on its own does not get `UV_CONFIG_FILE`. In a module `justfile()` is the root file and `source_file()` the module file.
- Existing specs: `feed-database` describes the single DDL file; `lambda-deployment` says only "`just` SHALL provide a recipe", which stays true.

## Goals / Non-Goals

**Goals:**
- One migration source, executed identically against local Postgres and DSQL, with recorded history.
- A `just` layout where each component owns its recipes and nothing is implemented twice.
- Production is never reached by accident: not by default, not by CI, not by a hook, not by a test.

- Two phases: a local phase (everything verifiable on this machine, no production contact) is finished and reviewed first; a production phase follows only on separate, explicit authorization per step. Even a read-only connection or a throwaway schema in the production cluster is a production action, not a harmless test.

**Non-Goals:**
- Running Flyway in CI, in a container image or in Lambda; no Java or Flyway dependency in the Python workspace.
- Changing table definitions, role grants, seed data, security tool versions or Lambda deploy behaviour.
- Performing the production baseline. This change prepares and documents it; a person approves and runs it later.

## Decisions

### 1. Flyway project layout
`flyway.toml` at the repo root, migrations at `libs/db/sql/migrations/` (the db library keeps schema ownership), referenced as `filesystem:libs/db/sql/migrations`. Flyway only works with a root working directory, which is what every recipe sets (decision 5).

- `[flyway]` sets `environment = "local"`, `validateMigrationNaming = true`, `cleanDisabled = true`, `baselineOnMigrate = false`, and `outOfOrder = false`. The checksum check is on by default; `validate` and `migrate` both run it.
- `environments.local`: `jdbc:postgresql://127.0.0.1:5433/radar`, user and password `radar`. These are the dev credentials already committed in `compose.yaml` and `justfile`; they are the same value, so the secret scanner has nothing new to flag.
- `environments.production`: the DSQL plugin's JDBC URL for database `postgres` and schema `radar`, with the endpoint read from an environment variable (not committed) and `sslmode=verify-full` plus the system trust store. The password is never in the file; it is supplied through the process environment (decision 3).
- Schema resolution is preserved: local keeps resolving to the default `public` schema (as the Python code does with no `db_schema`), production sets `defaultSchema`/`schemas` to `radar`. Migration SQL stays unqualified so the same file works in both.

Alternative: put `flyway.toml` under `libs/db/`. Rejected: the user asked for it at the root and root-relative locations are simpler than `-configFiles` plumbing.

### 2. Migration files
V001–V003 are cut from the current definitions: V001 is `ranked_stories` without `prompt_version`, V002 `ALTER TABLE ... ADD COLUMN prompt_version text`, V003 `story_ratings`, each with its comment about why. Plain `CREATE TABLE` and `ADD COLUMN`, not `IF NOT EXISTS`: Flyway history now guarantees run-once, and an `IF NOT EXISTS` would hide a real mismatch. (If the production baseline turns out unnecessary or impossible, the files can still be made idempotent before first use; that is a V001–V003 decision and must happen before any database records their checksums.)

The three `V00N` files, `schema.sql` and the two dated scripts are replaced in one commit: the dated scripts and `schema.sql` are deleted and `README` paragraphs about them rewritten. The current untracked `2026-12-19-add-story-ratings.sql` is folded into V003, not carried over.

`role.sql` and `seed.sql` stay in `apps/api/sql/`. `seed.sql` is loaded by `just db seed` (local only, no environment argument, so production seeding is impossible by interface).

### 3. Production access and credentials
`just db migrate|status|validate production` runs one recipe in `libs/db/justfile` that:
1. Validates the environment name (`local` or `production`) with an `[arg]`/shell check before anything else.
2. For `production`, requires `DATABASE_URL` (a real `<id>.dsql.<region>.on.aws` host plus the role, validated by the application's own `radar_db.db.dsql_target`; anything else is refused, any password in it is ignored), with the region from the host and the profile from the developer's shell, and fails with a message naming the variable.
3. Generates the token with `aws dsql generate-db-connect-auth-token` (the non-admin token for `radar_dev`, the role that owns the tables) into a shell variable and exports it as `FLYWAY_PASSWORD` for the single `flyway` command only. Never on the command line (visible in `ps`), never `set -x`, never echoed, never written to a file.

Token generation lives in one private recipe so `migrate`, `status` and `validate` share it. Plugin 3.0.0 may generate IAM tokens itself; if the plugin documentation or the production-phase trial shows that, the AWS CLI step is dropped for the plugin's own mechanism and this decision is updated. The requirement (token only in-process, never logged) is the same either way.

`migrate production` is a separate explicit invocation: no recipe, compatibility alias, hook, test or CI step calls it. The baseline has no recipe at all; it runs from the documented command, by hand, after approval (decision 8).

The production code paths (token generation, the `production` environment) are written and tested locally with stubbed `aws` and `flyway`, and are not executed against the cluster during the local phase.

### 4. Two phases, and DSQL behaviour
Flyway normally writes the history row in the migration's own transaction and creates a secondary index on its history table. Both break on DSQL, which is what the plugin is for. Its real behaviour is unverified until it runs against DSQL, and that only happens in the production phase.

- **Local phase (tasks 1–5):** read the plugin's documentation and installed files; run Flyway against local Postgres only; build, test and document everything. No connection to the production cluster is made.
- **Production phase (task 6):** each step needs its own explicit approval, because even a read-only connection uses production credentials and a throwaway schema is a real write to the production cluster (creates objects, uses its limits, needs cleanup). Steps in order: `flyway info` (read-only); only if approved, a trial in an isolated, named schema with the DDL listed beforehand and the schema dropped afterwards with approval; the read-only schema comparison; the baseline. The trial decides whether history creation works, whether one-DDL `V00N` files commit, and how the plugin locks. A separate disposable DSQL cluster is a possible alternative the user may prefer to a schema in production.

If the plugin cannot do this, work stops and the choice returns to the user; a custom migration runner is out of scope here.

Concurrency: Flyway's lock does not give DSQL serialisation, so production runs are serialised by procedure (one operator, documented) rather than by tooling.

### Plugin findings (local phase, offline)
Source: the installed `aurora-dsql-flyway-support-3.0.0.jar` (a symlink under `libexec/lib/flyway` pointing at `~/.local/share/flyway/plugins/`), read as class files and strings only. The jar ships no documentation, so everything below is inferred from the code and is **confirmed or corrected in the production phase**, not assumed.
- Recognises JDBC URLs `jdbc:postgresql://...` whose host looks like DSQL (`.dsql.` or `.dsql-` patterns, public and PrivateLink) and `jdbc:aws-dsql:postgresql://...`. The second form needs the AWS DSQL JDBC connector (`software.amazon.dsql.jdbc.DSQLConnector`), which is **not** installed under `drivers/`; the stock PostgreSQL driver (42.7.15) is. So `flyway.toml` uses the `jdbc:postgresql://` form with the token as password (`FLYWAY_PASSWORD`), which keeps token generation with the AWS CLI. This answers the token question for this install: the plugin does not generate the token on its own without the connector.
- Runs without an advisory lock (its log message says so), skips `SET ROLE` restoration, retries on optimistic-concurrency (OCC) conflicts (`flyway.dsql.occMaxRetries`, `occMaxRetryDelaySeconds`), and can wait for asynchronous indexes (`flyway.dsql.awaitAsyncIndexes`). It reconciles duplicate schema-history rows, and overrides the transactional execution template. This is why production migrations are serialised by procedure.
- The code mentions "baseline" in `DSQLDatabase`, but the exact one-time baseline procedure and flags are not readable from the class files. Per your note that AWS documents standalone `flyway baseline` as unsupported, the runbook (task 5.3) will not use it, and the procedure is fixed from the AWS documentation in the production phase. Until then the expected form (one `migrate` run with baselining flags for that run only) is a hypothesis.

### 5. Just layout
- Root `justfile`: the `.env.deploy` dotenv setting moves to `just/lambda.just` only, so the db, api and radar recipes never see the Lambda function names (secrets are not widened). Root keeps `export UV_CONFIG_FILE := "/dev/null"`, `default`, `sync`, `lock`, `build`, `clean`, the `mod`s and the imports.
- Components (`libs/db/justfile`, `apps/api/justfile`, `apps/radar/justfile`) declare `set working-directory := "../.."` and their own `export UV_CONFIG_FILE := "/dev/null"`, because exports do not reach a component run on its own. `just/lambda.just` sits one directory below the root, so it uses `set working-directory := ".."` and is not independently runnable (hence `.just`, and the `lambda` namespace is always entered from the root).
- `just/security.just` is imported, not a module, so `just audit`, `secrets`, `sast`, `zizmor`, `security` and `hooks` keep their names. Recipe bodies move verbatim, pinned versions and checksums included; `diff` against the old root file (ignoring placement) is part of verification.
- Lambda recursion today uses `{{just_executable()}} _each ...` and `_build-api`-style private recipes. Inside a module, `{{just_executable()}} <recipe>` would resolve against the root file. The module is rewritten to call its own recipes as dependencies (`_smoke-api: _build-api`, `deploy` calling a shared `_upload` dependency) or with `--justfile {{source_file()}}` where a dependency cannot express it, so no recipe resolves against the wrong file. Target validation and the function-name check still run before any build.
- Every component justfile (and the `lambda` module) starts with `default:` that only runs `{{just_executable()}} --justfile {{source_file()}} --list`, so bare `just` in the component directory and bare `just db` from the root list commands and do nothing else. No component has a side-effecting first recipe, and no recipe is listed first that could be chosen implicitly. A test asserts this by running each bare form with stubbed engine, compose, flyway and aws binaries and checking none was called.
- The defaults (`all`), the pinned image, platform and runtime variables (`LAMBDA_PYTHON`, `LAMBDA_PLATFORM`, `LAMBDA_DOCKER_PLATFORM`) move unchanged.

Alternatives: one root file with `[group]` attributes (rejected, does not give component ownership or in-directory runs); proxy justfiles in each directory (rejected by the request, duplicates logic).

### 6. Container engine and Compose provider
Two things are resolved, not one. The engine (`podman` or `docker`) is used by `lambda smoke`. The Compose provider is what every database command runs through. Docker Compose and `podman-compose` both drive Podman but name containers differently (`horizon-radar-db-1` against `horizon-radar_db_1`, as in the existing running container), so mixing them across `up`, `exec` and `down` leaves duplicate or unreachable containers.

- One private recipe in `libs/db/justfile` resolves the provider and every database recipe uses its result, with no other `compose` call anywhere (no raw `docker compose` or `podman compose` in compatibility recipes, docs or tests). Resolution order: the developer's `COMPOSE_CMD` setting (for example `podman-compose`, `podman compose`, `docker compose`), otherwise `CONTAINER_ENGINE` plus its matching provider, otherwise an autodetected one in a fixed order (`podman-compose`, `podman compose`, `docker compose`). The existing container shows `podman-compose` is what this machine used, so that is first in the order. The choice is printed (to stderr, no secrets) on every run so it is never implicit.
- A fixed project name (`-p horizon-radar`, or `COMPOSE_PROJECT_NAME`) is passed on every call.
- Before `up`, `down`, `seed` or `migrate` touch the container, the recipe lists containers for the project and, if any exist whose name format belongs to a different provider than the resolved one, exits with a message naming the container and both providers. It never removes or recreates anything on its own.
- `lambda smoke` uses only the engine (`$engine run`); the `--platform` flag is accepted by both. Podman on macOS runs containers in a VM, so `-v "$PWD/$dir:/var/task:ro"` needs a path inside the machine's mounted home; this is checked on Podman and on Docker.

Readiness: `up` uses `compose up -d --wait db` (the healthcheck exists). If the resolved provider ignores `--wait`, the recipe polls `pg_isready` through `compose exec` with a timeout. `down` is `compose down` without `-v`.

### 7. Compatibility recipes
`just/compatibility.just` only forwards, one line each, e.g. `lambda-smoke target='all': (lambda::smoke target)` style dependencies on the module recipes, so no logic is duplicated. `db-schema` forwards to `db migrate` (local). `run-radar *ARGS` forwards ARGS to `radar run`. CI is unchanged and still calls `just lambda-smoke api|radar`; it runs on `rust-just@1.59.0`, so every construct used (modules, `working-directory`, module dependencies) is verified on 1.59.0 as well as 1.60.0. The forwards are removed in a later change once README, CI and habits have moved.

### 8. Existing production database adoption
This is the production phase (decision 4). Every step needs approval and reports back before the next:
1. Local, no approval needed: from the plugin documentation, determine the supported one-time baseline procedure and write the runbook with its exact settings. The AWS plugin documents that a standalone `flyway baseline` is unsupported on DSQL, so the procedure must not use it. The expected form is a single `migrate` run with baselining enabled and the baseline version given as settings for that run only, but the exact flags and behaviour come from the plugin's documentation and are confirmed, not assumed. Rehearse the same procedure on local Postgres against a copy of a V003-shaped database, to show it records the baseline without replaying V001–V003 or touching rows.
2. Authorized: read-only inspection of `radar.*` through `information_schema`/`pg_catalog` (columns, types, nullability, primary keys, check constraints, owners, grants for `radar_ingestion` and `radar_app`), diffed against what V001–V003 produce on local Postgres.
3. Authorized: `flyway info` with the plugin to confirm DSQL is recognised.
4. Authorized: rehearse the plugin's one-time baseline procedure in an isolated schema or disposable cluster, as chosen by the user (decision 4).
5. Present the comparison and the exact command with its scoped settings. Only on explicit approval run it once against production. `baselineOnMigrate` and `baselineVersion` are never put in `flyway.toml`, a recipe or a compatibility alias, so ordinary `migrate` cannot baseline. If there are differences, stop and report; nothing is repaired automatically.

Local databases created before this change (by `schema.sql`) have no history; developers rebuild them (`just db down`, drop volume, `up`, `migrate`) or baseline locally. This is documented, not scripted.

### 9. Tests
- A repo-root `conftest.py` provides a `fresh_schema` fixture that drops `story_ratings` and `ranked_stories` and then executes each `libs/db/sql/migrations/V*.sql` in version order (one statement each). It replaces the four inline `schema.sql` loads, so tests consume the authoritative files without needing Flyway.
- The fixture runs a guard before any SQL, using only the parsed URL first, then a read-only query. It aborts unless all of these hold: the variable is the dedicated `TEST_DATABASE_URL` (never `DATABASE_URL`, `DSQL_ENDPOINT` or a settings file); the host is loopback (`127.0.0.1`, `::1`, `localhost`, no Unix-socket path to elsewhere); the host does not contain `dsql` or `amazonaws`; the database name is exactly the designated test database, `radar_test` (an explicit allowlist, not a pattern, so the dev database `radar` is rejected); and the target schema has no `flyway_schema_history` (second query, still read-only). The same guard function is used by the `libs/db`, `radar` store, CLI and Lambda-handler tests, and has its own tests for each rejection, run without a database.
- `just db up` creates the `radar_test` database (idempotent) through the resolved Compose provider, and docs point `TEST_DATABASE_URL` at it. Existing docs and docstrings that point it at `radar` are updated. Migration tests (below) create and drop their own schemas inside `radar_test` through the same guard.
- Migration tests (`libs/db/tests/test_migrations.py`) shell out to Flyway against a disposable database or schema they create and drop, skipped when `flyway` is not on `PATH` or `TEST_DATABASE_URL` is unset: fresh apply, stepwise V001→V003 with a row inserted at V001, no-op re-run, checksum failure by editing a copy of V002 in a temp directory (the repo files are never modified), naming failure, and equality of the resulting schema with what the repository code needs.
- Justfile tests are a pytest module that runs `just --dry-run`/`--summary`/`--list` and a stubbed `PATH` (fake `docker`/`podman`/`aws`/`flyway` scripts that record arguments): module discovery, root and in-directory invocation, bare `just` in each component and bare namespaces having no side effects, working directory, `UV_CONFIG_FILE` in both modes, compatibility forwards, engine and Compose provider choice (every recorded compose call uses the same command and project name, and a conflicting container name is refused), and that no stub `aws` call occurs in Lambda dry runs or without `production`. They run under both just versions.

## Risks / Trade-offs

- [DSQL plugin does not behave as hoped (history table, transactions, lock)] → not tested locally, so it is isolated in the separately authorized production phase; the local phase ships and is verified first and nothing production-facing changes until the user approves each production step.
- [Compose providers disagree on container names and leave duplicate or orphaned containers] → one resolved provider and fixed project name for all database commands, a mismatch check that refuses to act, and tests that assert every compose call is identical in command and project.
- [A destructive test fixture runs against the wrong database] → allowlisted local `radar_test` only, loopback and no-DSQL checks before any SQL, and the history check as a last guard.
- [Baselining by accident] → baseline settings never stored in configuration or recipes; used once, on the command line, after approval.
- [V001–V003 differ subtly from what production holds (history of `uuid` primary key migration, past manual edits)] → read-only comparison before any baseline; stop on any difference.
- [Homebrew upgrade of Flyway removes the plugin symlink] → documented check (`flyway info` / plugin listing) and re-link step in the README; `just db validate` fails loudly rather than silently using the wrong driver.
- [Exports differ between root and standalone runs] → each component sets what it needs; a test covers both modes.
- [Module recipe recursion resolves the wrong file] → Lambda recipes rewritten as dependencies; dry-run tests assert the commands.
- [Podman volume or `--platform` differences break `lambda smoke`] → smoke run on Podman is a verification task; Docker path stays as before.
- [Token leaks through process listing, shell tracing or error output] → token only in the Flyway process environment, no tracing, and a test that stubs `flyway` and asserts the token is absent from arguments and output.
- [`add-reader-ratings` merges first or second] → see the migration plan.

## Migration Plan

1. Land this change's code first, with V003 equal to the `story_ratings` DDL in the working tree. Then update `add-reader-ratings`: tasks 2.1, 3.3 and 4.1 and its `feed-database` delta refer to the new commands, and its rollout step becomes "baseline at V003, or apply V003 if production lacks the table" rather than running a script by hand. That edit is a task in this change, because both changes touch schema ownership.
2. If `add-reader-ratings` ships to production first, V003 matches the table already there and the baseline in decision 8 covers it. Nothing in this change requires production to change before that.
3. Rollback: revert the commit; the old `schema.sql`, dated scripts and root `justfile` come back. Flyway history in a database is harmless to the old flow, since it is a single extra table.
4. Production: nothing happens until the user approves each production-phase step (decision 4), the baseline last.

## Open Questions

- Does plugin 3.0.0 generate its own IAM token, making the AWS CLI step redundant? Read from the plugin documentation locally; confirmed in the production phase. Either way the credential rules in the specs hold.
- Exact JDBC URL form, `defaultSchema` handling, `sslmode` and the one-time baseline flags for the plugin; taken from its documentation during the local phase and confirmed in the production phase.
- Whether the user prefers a disposable DSQL cluster over a throwaway schema in the production cluster for the plugin trial; asked at the start of the production phase.
