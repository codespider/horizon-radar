# developer-commands Specification

## Purpose
Defines the developer command interface of the monorepo: one `just` entrypoint at the root, recipes owned by the component they act on, and a stable set of security and legacy commands.

## Requirements

### Requirement: Root is the unified entrypoint
Running `just` with no arguments from the repository root SHALL list the available commands and SHALL NOT start containers, touch a database or call AWS. The root SHALL keep the workspace commands `sync`, `lock`, `build` and `clean`, and SHALL expose the component commands under the namespaces `db`, `api`, `radar` and `lambda`.

#### Scenario: Bare invocation
- **WHEN** `just` runs with no arguments
- **THEN** it prints the command list and performs no other action

#### Scenario: Namespaced commands
- **WHEN** `just db migrate`, `just api dev`, `just radar run scan` or `just lambda build api` runs from the root
- **THEN** each runs the recipe owned by that component

### Requirement: Bare just in a component lists commands and does nothing else
In the root and in each independently executable component justfile (db, api, radar), running `just` with no recipe SHALL list that file's commands. It SHALL NOT start containers, run migrations, start servers, read credentials or call AWS. `just <namespace>` from the root with no recipe SHALL behave the same.

#### Scenario: Bare in a component directory
- **WHEN** `just` runs with no arguments inside `libs/db`, `apps/api` or `apps/radar`
- **THEN** it prints the commands of that component and performs no other action

#### Scenario: Bare namespace from the root
- **WHEN** `just db` runs from the root with no recipe
- **THEN** it prints the database commands and performs no other action

### Requirement: Components run from their own directory with the same recipe
The db, api and radar components SHALL each be runnable from their own directory, and the root namespaced command and the in-directory command SHALL execute the same recipe definition from the repository root. No proxy or duplicated recipe SHALL exist.

#### Scenario: Both entry points
- **WHEN** `just db migrate` runs at the root and `just migrate` runs in `libs/db`
- **THEN** both run the same recipe with the repository root as working directory

#### Scenario: Standalone environment
- **WHEN** a component recipe runs from its own directory
- **THEN** it still ignores personal uv configuration, exactly as it does from the root

### Requirement: Secrets are not widened by modularization
Deployment settings read from `.env.deploy` SHALL be available only to the Lambda commands. Database, API and radar recipes SHALL NOT receive them, and application API keys SHALL NOT reach any recipe or the `aws` CLI.

#### Scenario: Deploy settings scope
- **WHEN** `just db status` and `just lambda deploy api` run with `.env.deploy` present
- **THEN** the Lambda function names are visible only to the Lambda recipe

### Requirement: Database commands
`just db` SHALL provide `up`, `down`, `migrate`, `status`, `validate` and `seed`. `up` SHALL return only once the database is ready to accept connections. `down` SHALL keep stored data. `seed` SHALL run only when invoked. `migrate`, `status` and `validate` SHALL accept the environment name described in `schema-migrations`.

#### Scenario: Start waits for readiness
- **WHEN** `just db up` finishes successfully
- **THEN** the local database accepts connections

#### Scenario: Stop keeps data
- **WHEN** `just db down` runs and `just db up` runs again
- **THEN** previously stored rows are still present

#### Scenario: Seed is explicit
- **WHEN** `just db up` or `just db migrate` runs
- **THEN** no seed data is loaded

### Requirement: Container engine and Compose provider are chosen once and used everywhere
Local database and Lambda smoke commands SHALL work with Podman and with Docker. The database commands SHALL use one Compose provider (Docker Compose, `podman compose` or `podman-compose`) for every operation and across separate invocations, with a stable project name. The developer SHALL be able to pin the engine and the provider.

#### Scenario: Podman only
- **WHEN** only Podman is installed
- **THEN** `just db up` and `just lambda smoke api` use it

#### Scenario: Consistent provider across commands
- **WHEN** `just db up` is followed by `just db seed`, `just db migrate` and `just db down`
- **THEN** every one of them runs through the same Compose provider and addresses the same container

#### Scenario: Explicit choice
- **WHEN** the developer pins an engine and provider through the documented settings
- **THEN** every container command uses them and no other provider is invoked

### Requirement: A Compose provider conflict stops the command
If containers for this project already exist under a different provider's naming, a database command SHALL fail before creating, changing or removing anything, and SHALL say which container exists and which provider is in use.

#### Scenario: Provider conflict
- **GIVEN** the project's database container was created by one provider
- **WHEN** a command resolves to a different provider
- **THEN** it exits non-zero with a message naming the existing container and the provider mismatch, and creates or removes nothing

### Requirement: Lambda commands behave as before
`just lambda build|smoke|deploy [api|radar|all]` SHALL keep the existing default target, build artefact locations, smoke-test expectations and deployment checks: the target is validated and the function name configuration checked before anything is built or uploaded, and the deploy waits until the function is updated.

#### Scenario: Default target
- **WHEN** `just lambda build` runs
- **THEN** both the api and radar zips are built into `build/`

#### Scenario: Missing function name
- **WHEN** `just lambda deploy radar` runs without the radar function name
- **THEN** it exits non-zero before building and uploads nothing

### Requirement: Security commands are unchanged
`just audit`, `secrets`, `sast`, `zizmor`, `security` and `hooks` SHALL remain at the root with the same behaviour, pinned tool versions and checks, so the pre-push hooks and CI keep working.

#### Scenario: Hook entry
- **WHEN** the pre-push hook runs `just secrets`, `just sast` and `just zizmor`
- **THEN** they run as before

### Requirement: Legacy command names keep working
Existing entrypoints (`db-up`, `db-down`, `db-schema`, `db-seed`, `api-dev`, `run-radar`, `lambda-build`, `lambda-smoke`, `lambda-deploy`) SHALL keep working by forwarding to the new commands without duplicating their logic. `db-schema` SHALL run the Flyway local migration.

#### Scenario: CI invocation
- **WHEN** `just lambda-smoke api` runs
- **THEN** it runs the same recipe as `just lambda smoke api`

#### Scenario: Legacy schema command
- **WHEN** `just db-schema` runs
- **THEN** local migrations are applied through Flyway and `schema.sql` is not used

### Requirement: Behaviour holds on the CI-pinned just version
The command layout SHALL work on the `just` version installed locally and on the version pinned in CI.

#### Scenario: Pinned version
- **WHEN** the module layout is exercised with the CI-pinned `just`
- **THEN** root, in-directory and compatibility invocations all resolve
