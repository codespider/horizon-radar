# Tasks

Groups 1–5 are the local phase: they run only on this machine (local Postgres, stubs, dry runs) and make no connection to the production DSQL cluster. Group 6 is the production phase: every task there needs its own explicit approval before it runs, including read-only checks and any throwaway schema. Nothing in this change deploys a Lambda or changes AWS infrastructure.

## 1. Flyway locally

- [x] 1.1 Read the Aurora DSQL plugin 3.0.0 documentation and installed files (offline, no connection); record in design.md the JDBC URL form, schema handling, TLS settings, whether it generates its own IAM token, its transaction and locking behaviour, and the documented one-time baseline procedure. Verify the notes cite the doc or file they came from
- [x] 1.2 Create a throwaway schema in local Postgres and run `flyway info` and `migrate` on a scratch copy of V001–V003; verify the three versions apply and a second `migrate` applies nothing

## 2. Migrations and Flyway config

- [x] 2.1 Add `V001__create_ranked_stories.sql`, `V002__add_prompt_version.sql` and `V003__create_story_ratings.sql` under `libs/db/sql/migrations/`; verify a schema diff (`pg_dump --schema-only`) of a database built from them against one built from the current `schema.sql` shows no difference in tables, columns, types, constraints, primary keys or nullability
- [x] 2.2 Add `flyway.toml` with the `local` default and `production` environments, naming validation, disabled clean, and no baseline settings; verify `flyway -environment=nonsense info` and `flyway clean` are refused, that `git grep` finds no `baselineOnMigrate`, `baselineVersion`, password, token or cluster endpoint outside the documented local dev credentials, and that no command is run against `production`
- [x] 2.3 Write `libs/db/tests/test_migrations.py` (skipped without `flyway` or the designated test database): fresh apply, V001→V003 upgrade preserving a row, no-op re-run, checksum failure from an edited copy of V002 in a temp directory, bad file name; verify the tests pass locally

## 3. Test fixtures on the versioned migrations

- [x] 3.1 Add the repo-root guard and `fresh_schema` fixture (applies `V*.sql` in order). The guard runs before any SQL and rejects anything other than a loopback host, no DSQL/AWS host, the allowlisted `radar_test` database from `TEST_DATABASE_URL`, and a schema without `flyway_schema_history`; verify a database-free test for each rejection (remote host, DSQL endpoint, dev database `radar`, `DATABASE_URL` used instead, Flyway history present) and that none executes SQL
- [x] 3.2 Switch `libs/db/tests/test_repository_pg.py`, `apps/radar/tests/test_store.py`, `test_cli.py` and `test_radar_lambda_handler.py` from `schema.sql` to the fixture, replace the re-run test with a migrate-twice check, and update their docstrings to point `TEST_DATABASE_URL` at `radar_test`; verify the full suite passes against local `radar_test`
- [x] 3.3 Delete `libs/db/sql/schema.sql` and the two dated scripts under `libs/db/sql/migrations/`; verify `git grep schema.sql` outside archived changes finds nothing and the suite still passes

## 4. Justfile restructure

- [x] 4.1 Write `just/security.just` with the security recipes moved verbatim and import it from the root; verify `just --list` shows `audit secrets sast zizmor security hooks`, the recipe bodies diff equal to the old root file, and `just security` runs
- [x] 4.2 Write `just/lambda.just` (with `.env.deploy` loading, a side-effect-free `default`, module-local dependencies instead of `just_executable()` recursion); verify with stubbed engine/`aws`/`uv` that `just lambda build|smoke|deploy [api|radar|all]` run the same commands as before, a missing function name fails before building, and an unknown target is rejected
- [x] 4.3 Write `libs/db/justfile`: side-effect-free `default` listing, `up down migrate status validate seed`, the single Compose-provider resolver (`COMPOSE_CMD`, `CONTAINER_ENGINE`, fixed order, fixed project name, choice printed, conflicting-provider containers refused), readiness wait, `radar_test` creation, environment restricted to `local|production`, token generation in one private recipe. Verify with stubbed binaries that every compose call has the same command and project name and that a container named by another provider (e.g. `horizon-radar_db_1` against Docker Compose) makes the command exit before changing anything
- [x] 4.4 Verify the db recipes on the real local Podman setup (the existing `horizon-radar_db_1` container, `podman-compose`): `just db up`, `migrate`, `status`, `validate`, a second `migrate` (no-op), `seed`, `down` then `up` keeping data, from the root and from `libs/db`; verify no second container appears with another naming scheme
- [x] 4.5 Write `apps/api/justfile` (`dev`) and `apps/radar/justfile` (`run *ARGS`), each with a side-effect-free `default`, `set working-directory := "../.."` and its own `UV_CONFIG_FILE`; verify `just api dev` serves against local Postgres and `just radar run list-free-models --help` forwards arguments, from the root and from each directory
- [x] 4.6 Reduce the root `justfile` to settings, `default`, `sync`, `lock`, `build`, `clean`, module declarations and imports; verify bare `just` only lists and the file holds no moved recipe body
- [x] 4.7 Add `just/compatibility.just` forwards for `db-up db-down db-schema db-seed api-dev run-radar lambda-build lambda-smoke lambda-deploy`; verify each forwards to the namespaced recipe (dry run), `just db-schema` migrates through Flyway locally, and no forward contains its own compose or engine call
- [x] 4.8 Add a Justfile pytest module using stubbed `PATH` binaries covering: discovery; root vs in-directory invocation and working directory; bare `just` in the root, `libs/db`, `apps/api` and `apps/radar` and bare `just db|api|radar|lambda` call no engine, compose, flyway, aws or uv; `UV_CONFIG_FILE` in both modes; `.env.deploy` visible only in `lambda`; engine and provider choice; compatibility forwards; bad environment name; and that production `aws`/`flyway` are never called without `production`. Verify it passes under `just` 1.60.0 and `uvx --from rust-just@1.59.0`
- [x] 4.9 Verify the pre-commit hooks and CI: `.pre-commit-config.yaml` entries and `.github/workflows/ci.yml` still resolve (`just secrets`, `sast`, `zizmor`, `lambda-smoke api|radar`) on `rust-just@1.59.0`, and run `just lambda smoke api` on Podman (and Docker if available) against the local engine only

## 5. Documentation and specs

- [x] 5.1 Update `README.md`: command reference using the namespaced interface, the local database and migration workflow, Podman and Docker notes including the Compose provider setting and the container-name conflict, rebuilding an old local database, the `radar_test` database, and the DSQL migration rules; verify each documented command runs as written
- [x] 5.2 Document Flyway and the DSQL plugin (install, version pair 13.15.0 / 3.0.0, the Homebrew symlink check after upgrades, `info` verification, production usage rules) in the README or `_docs`; verify the local plugin presence check succeeds
- [x] 5.3 Write the production adoption runbook (read-only comparison queries, expected V003 schema, grants to check, the plugin's one-time baseline command with its run-scoped settings, stop-on-difference rule); verify the comparison queries run against local Postgres and return the expected V003 schema, and that the baseline procedure rehearsed on local Postgres records the baseline without replaying V001–V003 or changing rows
- [x] 5.4 Update the in-flight `add-reader-ratings` change (tasks 2.1, 3.3, 4.1 and its `feed-database` delta) to refer to V003, `just db migrate` and `just api dev`; verify `openspec validate add-reader-ratings` and `openspec validate add-flyway-schema-migrations --strict` pass
- [x] 5.5 Update other active references (`add-content-aware-scoring` and `add-rating-informed-scoring` tasks that name `schema.sql` or migration scripts); verify `git grep` for `db-schema|schema\.sql|lambda-smoke` outside archived changes shows only the documented compatibility entries
- [x] 5.6 Present the local-phase results (all of groups 1–5 passing, no production contact made) to the user and stop. Verify the summary lists which checks ran and that nothing touched AWS

## 6. Production phase (each task needs explicit approval first)

> **Deferred at archive (2027-01-01):** none of 6.1–6.4 was run. Production has not been inspected, trialled or baselined, and the DSQL plugin behaviour is still unverified. The procedure is in `_docs/runbooks/flyway-production-adoption.md`; each step still needs explicit approval. Production `DATABASE_URL` now names the role (for example `radar_dev`) and the recipe validates the host with the application's own check.

Ask which trial target the user wants before 6.2: a disposable DSQL cluster, or an isolated schema in the production cluster. Do not create a schema in production on the assumption that it is harmless.

- [ ] 6.1 With approval: read-only `flyway info` against production with the plugin (token only in the process environment); verify the plugin recognises DSQL and no token, endpoint or password appears in output or `ps`
- [ ] 6.2 With approval for the named target and the exact DDL: run `migrate` of V001–V003 and then `validate` in the throwaway schema or cluster; verify the history table is created and each migration commits, record the result in design.md, then drop the throwaway objects only with approval. Stop and report if the plugin cannot do this
- [ ] 6.3 With approval: read-only comparison of `radar.*` on production (columns, types, nullability, primary keys, constraints, ownership, `radar_ingestion` and `radar_app` grants) against the schema built from V001–V003; present the written report to the user and stop. On any difference, report it and change nothing
- [ ] 6.4 With approval for the exact command: rehearse the plugin-documented one-time baseline in the throwaway target, then run it once against production at V003 with settings given for that run only (not in `flyway.toml`, recipes or aliases); verify `just db status production` shows V003 as the baseline, `just db migrate production` reports nothing to apply, application rows are unchanged, and `git grep` still finds no baseline setting

## Workflow follow-up

- Archive the change after review; sync the `feed-database` delta and the two new specs.
- Remove the compatibility recipes in a later change once README, CI and habits use the namespaced commands.
