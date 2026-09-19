# horizon-radar — one entrypoint across every language in the monorepo.
# Today: Python only (uv). Rust (cargo) and Go (go.work) hang off the same
# recipes when those services land — see _docs/adr/0001.

default:
    @just --list

# Install/refresh the workspace virtualenv from uv.lock
sync:
    uv sync --all-packages

# Re-resolve dependencies and update uv.lock
lock:
    uv lock

# Build distributions for every workspace member
build:
    uv build --all-packages

# Run the radar app, e.g. `just run-radar scan` or `just run-radar list-free-models`
run-radar *ARGS:
    uv run --package radar radar {{ARGS}}

# Remove build artifacts and the workspace virtualenv
clean:
    rm -rf .venv dist
