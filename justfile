# horizon-radar — one entrypoint across every language in the monorepo.
# Today: Python only (uv). Rust (cargo) and Go (go.work) hang off the same
# recipes when those services land — see _docs/adr/0001.
#
# Layout: workspace recipes here; components own their recipes (just db|api|radar ...), Lambda
# packaging is the `lambda` module, security recipes are imported (just/security.just) and legacy
# names forward from just/compatibility.just. Deploy settings (.env.deploy) are loaded only by the
# lambda module.

# Every recipe ignores personal uv config. A global `exclude-newer` otherwise gets written
# into uv.lock under [options], and CI (which has none) then fails `uv lock --check`.
# Each component justfile repeats this because exports do not reach a component run on its own.
export UV_CONFIG_FILE := "/dev/null"

mod db 'libs/db/justfile'
mod api 'apps/api/justfile'
mod radar 'apps/radar/justfile'
mod lambda 'just/lambda.just'

import 'just/security.just'
import 'just/compatibility.just'

default:
    @just --list

# Install the locked workspace environment (never updates uv.lock; run `just lock` after editing dependencies)
sync:
    uv sync --locked --all-packages

# Re-resolve dependencies and update uv.lock
lock:
    uv lock

# Verify uv.lock is consistent with the workspace's pyproject.toml files
lock-check:
    uv lock --check

# Ruff lint with the CI-pinned version (does not modify files)
lint:
    uvx ruff@0.17.7 check

# Run the test suite. Database tests skip unless TEST_DATABASE_URL is set; CI also sets REQUIRE_DB_TESTS=1
test:
    uv run --locked pytest

# Run the suite against the local radar_test database with the database tests mandatory (starts the db container)
test-integration: db::up
    TEST_DATABASE_URL=postgresql://radar:radar@127.0.0.1:5433/radar_test REQUIRE_DB_TESTS=1 uv run --locked pytest

# Lint and tests (hosted CI runs the tests against a Postgres service container)
check: lint test

# Reproduce the applicable CI checks locally. Not covered: the Postgres-backed
# tests (`just test-integration`) and the Lambda smoke tests (`just lambda-smoke`,
# need a container engine; CI runs them on arm64).
ci-checks: lock-check sync check build security

# Build distributions for every workspace member
build:
    uv build --all-packages

# Remove build artifacts and the workspace virtualenv
clean:
    rm -rf .venv dist
