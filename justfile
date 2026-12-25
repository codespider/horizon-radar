# horizon-radar — one entrypoint across every language in the monorepo.
# Today: Python only (uv). Rust (cargo) and Go (go.work) hang off the same
# recipes when those services land — see _docs/adr/0001.

# Deploy settings (Lambda function names) come from .env.deploy; see .env.deploy.example.
# A separate file from .env on purpose, so the API keys never reach recipes or the aws CLI.
set dotenv-filename := ".env.deploy"

# Every recipe ignores personal uv config. A global `exclude-newer` otherwise gets written
# into uv.lock under [options], and CI (which has none) then fails `uv lock --check`.
export UV_CONFIG_FILE := "/dev/null"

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

# Audit all locked dependencies for known vulnerabilities (needs network)
audit:
    uv audit --frozen --preview-features audit-command

# Ruff lint with the CI-pinned version (does not modify files)
lint:
    uvx ruff@0.17.7 check

# Run the test suite. Database tests skip unless TEST_DATABASE_URL is set; CI also sets REQUIRE_DB_TESTS=1
test:
    uv run --locked pytest

# Run the suite against local Postgres with the database tests mandatory (starts the db container; run `just db-schema` once first)
test-integration: db-up
    TEST_DATABASE_URL=postgresql://radar:radar@127.0.0.1:5433/radar REQUIRE_DB_TESTS=1 uv run --locked pytest

# Lint and tests (hosted CI runs the tests against a Postgres service container)
check: lint test

# Scan git history and the worktree for secrets with the CI-pinned gitleaks
secrets:
    #!/usr/bin/env bash
    set -euo pipefail

    version=8.30.1
    os="$(uname -s)"
    arch="$(uname -m)"
    case "$os:$arch" in
        Darwin:arm64|Darwin:aarch64)
            platform=darwin_arm64
            checksum=b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5
            ;;
        Darwin:x86_64|Darwin:amd64)
            platform=darwin_x64
            checksum=dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709
            ;;
        Linux:arm64|Linux:aarch64)
            platform=linux_arm64
            checksum=e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080
            ;;
        Linux:x86_64|Linux:amd64)
            platform=linux_x64
            checksum=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
            ;;
        *)
            printf 'Unsupported platform for gitleaks: %s/%s\n' "$os" "$arch" >&2
            exit 1
            ;;
    esac

    asset="gitleaks_${version}_${platform}.tar.gz"
    cache_dir=".tools/gitleaks-${version}"
    archive="${cache_dir}/${asset}"
    mkdir -p "$cache_dir"
    work_dir="$(mktemp -d "${cache_dir}/run.XXXXXX")"
    trap 'rm -rf "$work_dir"' EXIT

    verify_checksum() {
        if command -v shasum >/dev/null 2>&1; then
            printf '%s  %s\n' "$checksum" "$1" | shasum -a 256 -c -
        elif command -v sha256sum >/dev/null 2>&1; then
            printf '%s  %s\n' "$checksum" "$1" | sha256sum -c -
        else
            printf 'Neither shasum nor sha256sum is available\n' >&2
            return 1
        fi
    }

    if [[ ! -f "$archive" ]]; then
        curl -fsSL --retry 3 \
            "https://github.com/gitleaks/gitleaks/releases/download/v${version}/${asset}" \
            -o "${work_dir}/${asset}"
        verify_checksum "${work_dir}/${asset}"
        mv "${work_dir}/${asset}" "$archive"
    fi
    verify_checksum "$archive"

    tar -xzf "$archive" -C "$work_dir" gitleaks
    chmod 0755 "${work_dir}/gitleaks"
    actual_version="$("${work_dir}/gitleaks" version)"
    case "$actual_version" in
        *"$version"*) ;;
        *)
            printf 'Expected gitleaks %s, got: %s\n' "$version" "$actual_version" >&2
            exit 1
            ;;
    esac
    "${work_dir}/gitleaks" detect --source . --redact --verbose

# Semgrep with the CI-pinned version and rulesets (Ruff runs in `lint`)
sast:
    uvx --from 'semgrep==1.189.0' semgrep scan --config p/python --config p/secrets --error --metrics=off

# Audit GitHub Actions workflows with CI's offline zizmor settings
zizmor:
    uvx zizmor@1.33.1 --offline .

# Run every local scan: audit, gitleaks, Ruff, Semgrep, zizmor (hosted CI runs them as separate jobs)
security: audit secrets lint sast zizmor

# Reproduce the applicable CI checks locally. Not covered: the Postgres-backed
# tests (`just test-integration`) and the Lambda smoke tests (`just lambda-smoke`,
# need Docker; CI runs them on arm64).
ci-checks: lock-check sync check build security

# Build distributions for every workspace member
build:
    uv build --all-packages

# Run the radar app, e.g. `just run-radar scan` or `just run-radar list-free-models`
run-radar *ARGS:
    uv run --package radar radar {{ARGS}}

# Remove build artifacts and the workspace virtualenv
clean:
    rm -rf .venv dist

# --- API: local Postgres (Docker) ---

# Start local Postgres and wait until it is healthy
db-up:
    docker compose up -d --wait db

# Stop local Postgres (data is kept; `docker compose down -v` wipes it)
db-down:
    docker compose down

# Create the ranked_stories table in local Postgres (re-runnable)
db-schema:
    docker compose exec -T db psql -v ON_ERROR_STOP=1 -U radar -d radar < libs/db/sql/schema.sql

# Load dummy ranked stories into local Postgres (re-runnable)
db-seed:
    docker compose exec -T db psql -v ON_ERROR_STOP=1 -U radar -d radar < apps/api/sql/seed.sql

# --- API: run locally ---

# Run the API against local Postgres with reload (http://127.0.0.1:8000)
api-dev:
    DATABASE_URL=postgresql://radar:radar@127.0.0.1:5433/radar uv run uvicorn api.app:app --reload

# --- API: AWS Lambda ---

# Match these to the existing function (Runtime / Architecture in the console)
lambda_python := env_var_or_default("LAMBDA_PYTHON", "3.14")
lambda_platform := env_var_or_default("LAMBDA_PLATFORM", "aarch64-manylinux_2_28")
# Must match lambda_platform; the image is AWS's Python 3.14 Lambda base (pinned by digest).
lambda_docker_platform := env_var_or_default("LAMBDA_DOCKER_PLATFORM", "linux/arm64")
lambda_image := "public.ecr.aws/lambda/python:3.14@sha256:ac9733382b5be786342d4b61733b9ffac44c1d8868158137052ac542b20437f7"

# Public entrypoints, same shape for every Lambda: just lambda-build|lambda-smoke|lambda-deploy [api|radar|all] (default all).
# Deploy needs API_LAMBDA_FUNCTION_NAME and/or RADAR_LAMBDA_FUNCTION_NAME (checked before anything is built or uploaded).

# Build the Lambda zip(s) into build/
lambda-build target='all':
    @{{just_executable()}} _each build {{target}}

# Run the built zip(s) in AWS's Lambda base image: API gets GET /health, radar gets a dry run (needs Docker; native on arm64)
lambda-smoke target='all':
    @{{just_executable()}} _each smoke {{target}}

# Build and upload the Lambda(s) to the existing function(s), then wait until they are updated
lambda-deploy target='all':
    @{{just_executable()}} _each deploy {{target}}

_each action target:
    #!/usr/bin/env bash
    set -euo pipefail
    case "{{target}}" in
        api|radar) targets=({{target}}) ;;
        all) targets=(api radar) ;;
        *) echo "target must be api, radar or all (got: {{target}})" >&2; exit 2 ;;
    esac
    if [[ "{{action}}" == deploy ]]; then
        for t in "${targets[@]}"; do
            var="$(echo "$t" | tr a-z A-Z)_LAMBDA_FUNCTION_NAME"
            [[ -n "${!var:-}" ]] || { echo "Set $var to the $t Lambda function to update" >&2; exit 1; }
        done
    fi
    for t in "${targets[@]}"; do
        {{just_executable()}} "_{{action}}-$t"
    done

# Upload a built zip to a function and wait until the update finishes (uses your AWS profile/region)
_upload zip function:
    #!/usr/bin/env bash
    set -euo pipefail
    aws lambda update-function-code \
        --function-name "{{function}}" \
        --zip-file "fileb://{{zip}}" \
        --query '[FunctionName,LastModified,CodeSize]' --output text
    aws lambda wait function-updated --function-name "{{function}}"
    echo "Deployed {{function}}"

# Build build/api-lambda.zip: locked deps as Linux wheels (works from macOS) + the api and radar_db packages
_build-api:
    #!/usr/bin/env bash
    set -euo pipefail
    rm -rf build/api-lambda build/api-lambda.zip build/api-requirements.txt
    mkdir -p build/api-lambda
    uv export --package api --frozen --no-dev --no-emit-workspace --no-hashes \
        -o build/api-requirements.txt
    uv pip install --quiet --target build/api-lambda \
        --python-platform {{lambda_platform}} --python-version {{lambda_python}} \
        --only-binary :all: -r build/api-requirements.txt
    cp -R apps/api/src/api build/api-lambda/api
    cp -R libs/db/src/radar_db build/api-lambda/radar_db
    find build/api-lambda -name __pycache__ -type d -prune -exec rm -rf {} +
    (cd build/api-lambda && zip -qr ../api-lambda.zip .)
    ls -lh build/api-lambda.zip

_smoke-api: _build-api
    @{{just_executable()}} _lambda-smoke build/api-lambda.zip api.lambda_handler.handler apps/api/tests/events/health.json '{"statusCode": 200, "body": "{\"status\":\"ok\"}"}' -e DSQL_ENDPOINT=smoke.dsql.eu-west-1.on.aws

# Shared by the smoke recipes: unzip, run in the Lambda image, invoke once, compare the response to the expected JSON subset
_lambda-smoke zip handler event expect *docker_env:
    #!/usr/bin/env bash
    set -euo pipefail
    name="lambda-smoke-$$"
    dir="build/smoke-$$"
    rm -rf "$dir" && mkdir -p "$dir"
    unzip -q {{zip}} -d "$dir"
    trap 'docker rm -f "$name" >/dev/null 2>&1 || true; rm -rf "$dir"' EXIT
    docker run -d --rm --name "$name" --platform {{lambda_docker_platform}} \
        {{docker_env}} -p 127.0.0.1:9000:8080 -v "$PWD/$dir:/var/task:ro" \
        {{lambda_image}} {{handler}} >/dev/null
    url=http://127.0.0.1:9000/2015-03-31/functions/function/invocations
    response=""
    for _ in $(seq 1 30); do
        if response="$(curl -fsS -X POST "$url" -d @{{event}} 2>/dev/null)"; then
            break
        fi
        sleep 1
    done
    echo "$response"
    python3 -c 'import json,sys; got=json.loads(sys.argv[1]); want=json.loads(sys.argv[2]); assert all(got.get(k)==v for k,v in want.items()), got' "$response" '{{expect}}'
    echo "Lambda smoke test passed ({{zip}})"

_deploy-api: _build-api
    @{{just_executable()}} _upload build/api-lambda.zip "$API_LAMBDA_FUNCTION_NAME"

# --- Radar: scheduled scan Lambda ---

# Build build/radar-lambda.zip: locked deps as Linux wheels + radar, radar_db and config/ (settings.toml, prompt.md)
_build-radar:
    #!/usr/bin/env bash
    set -euo pipefail
    rm -rf build/radar-lambda build/radar-lambda.zip build/radar-requirements.txt
    mkdir -p build/radar-lambda/config
    uv export --package radar --frozen --no-dev --no-emit-workspace --no-hashes \
        -o build/radar-requirements.txt
    uv pip install --quiet --target build/radar-lambda \
        --python-platform {{lambda_platform}} --python-version {{lambda_python}} \
        --only-binary :all: -r build/radar-requirements.txt
    cp -R apps/radar/src/radar build/radar-lambda/radar
    cp -R libs/db/src/radar_db build/radar-lambda/radar_db
    cp apps/radar/config/settings.toml build/radar-lambda/config/settings.toml
    cp apps/radar/config/prompt.md build/radar-lambda/config/prompt.md
    find build/radar-lambda -name __pycache__ -type d -prune -exec rm -rf {} +
    (cd build/radar-lambda && zip -qr ../radar-lambda.zip .)
    ls -lh build/radar-lambda.zip

_smoke-radar: _build-radar
    @{{just_executable()}} _lambda-smoke build/radar-lambda.zip radar.lambda_handler.handler apps/radar/tests/events/dry_run.json '{"dry_run": true, "ok": true}' -e DSQL_ENDPOINT=smoke.dsql.eu-west-1.on.aws -e OPENROUTER_API_KEY=smoke -e NVIDIA_API_KEY=smoke

_deploy-radar: _build-radar
    @{{just_executable()}} _upload build/radar-lambda.zip "$RADAR_LAMBDA_FUNCTION_NAME"

# Install the git pre-push hook (runs secrets, lint, sast, zizmor)
hooks:
    uvx pre-commit install
