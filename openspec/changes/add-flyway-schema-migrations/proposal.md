# Proposal

## Why

The schema lives in two hand-maintained places: a full `libs/db/sql/schema.sql` and loose, dated catch-up scripts in `libs/db/sql/migrations/`, each applied by hand. Nothing records what a given database has applied, so local Postgres and production Aurora DSQL can drift without anyone noticing. A third change (`add-reader-ratings`) is about to add another table to both files and another manual rollout step.

The root `justfile` has also grown into one 200-line file that mixes workspace commands, security scans, database, API and radar commands, and Lambda packaging.

## What Changes

- Flyway (OSS 13.15.0 with the Aurora DSQL plugin 3.0.0, both already installed) becomes the only way the schema evolves. `libs/db/sql/migrations/` holds `V001__create_ranked_stories.sql`, `V002__add_prompt_version.sql` and `V003__create_story_ratings.sql`, one DDL statement each.
- **BREAKING:** `libs/db/sql/schema.sql` and the two dated catch-up scripts are removed. Tests that loaded `schema.sql` load the versioned migrations instead.
- A repository-level `flyway.toml` defines `local` (default) and `production` environments. Production must be selected by name, and cleaning and automatic baselining are disabled.
- The root `justfile` shrinks to workspace recipes (`sync`, `lock`, `build`, `clean`, `default`) plus module and import declarations. Database, API and radar recipes move to `libs/db/justfile`, `apps/api/justfile` and `apps/radar/justfile`, which also run on their own from their directories. Lambda recipes move to `just/lambda.just` and security recipes to `just/security.just`.
- New namespaced commands: `just db up|down|migrate|status|validate|seed [production]`, `just api dev`, `just radar run <args>`, `just lambda build|smoke|deploy [api|radar|all]`. Security commands keep their current root names.
- `just/compatibility.just` keeps the old names (`db-up`, `db-schema`, `lambda-smoke`, and so on) as thin forwards, because CI calls `just lambda-smoke api|radar`.
- Local database and Lambda smoke commands work with Podman as well as Docker. One container engine **and one Compose provider** (Docker Compose, `podman compose` or `podman-compose`) are resolved once and used by every database command, because different providers name containers differently against the same engine and then collide.
- Bare `just` in the root and in every component justfile lists commands and has no side effects.
- Work is split in two phases. Everything local (migrations, Flyway against local Postgres, justfiles, tests, docs) is implemented and verified first. Anything that contacts the production DSQL cluster, including connectivity checks, plugin trials and any throwaway schema there, is a separate phase that needs its own explicit authorization.
- Adopting the existing production database is part of that phase: read-only schema comparison against V003, then the AWS plugin's documented one-time baseline procedure (standalone `flyway baseline` is unsupported on DSQL) with settings scoped to that single run. It is never part of normal migration runs.
- Test fixtures that drop and rebuild tables only run against an explicitly designated, local, disposable test database.
- README, the `feed-database` spec and active docs describe the new workflow.

## Capabilities

### New Capabilities
- `schema-migrations`: versioned, immutable Flyway migrations as the single source of schema; local and production environments; Aurora DSQL constraints; production selected explicitly; baselining of an existing database as a separate approved operation.
- `developer-commands`: the monorepo's `just` interface: module layout, root and per-component invocation running the same recipe, compatibility forwards for legacy names, container-engine choice, and unchanged security and Lambda command behaviour.

### Modified Capabilities
- `feed-database`: the "Single DDL file for both databases" and "Column additions ship as migrations" requirements are replaced by the versioned-migration model; seed data and the re-run guarantee for it stay.

## Impact

- **Code and files:** `justfile`, new `just/*.just`, `libs/db/justfile`, `apps/api/justfile`, `apps/radar/justfile`, `flyway.toml`, `libs/db/sql/` (schema and old migrations removed, `V00N__*.sql` added), `compose.yaml` (test database), tests that read `schema.sql` (`libs/db/tests/test_repository_pg.py`, `apps/radar/tests/test_store.py`, `test_cli.py`, `test_radar_lambda_handler.py`), `README.md`.
- **Unchanged:** `apps/api/sql/role.sql` and `seed.sql`, Lambda packaging output, the CI workflow (works through compatibility recipes), security tool versions, Python and Lambda dependencies (Flyway is a developer tool, never packaged).
- **In-flight changes:** `add-reader-ratings` (tasks 2.1, 3.3 and 4.1) refers to `schema.sql`, `db-schema` and a hand-applied production table. Its `story_ratings` DDL becomes V003 here, so the two changes must be sequenced; see design.md.
- **Systems:** no new AWS infrastructure. Nothing is deployed, baselined or migrated in production by this change without separate approval.
