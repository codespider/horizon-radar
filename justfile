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

# Check lock consistency and audit all locked dependencies
audit:
    uv lock --check
    uv audit --frozen --preview-features audit-command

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

# Run the same static analysis checks as CI
sast:
    uvx ruff@0.17.7 check
    uvx --from 'semgrep==1.189.0' semgrep scan --config p/python --config p/secrets --error --metrics=off

# Audit GitHub Actions workflows with CI's offline zizmor settings
zizmor:
    uvx zizmor@1.33.1 --offline .

# Run every security scan locally; pytest remains a separate command
security: audit secrets sast zizmor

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

# Build build/lambda.zip: locked deps as Linux wheels (works from macOS) + the api and radar_db packages
lambda-build:
    #!/usr/bin/env bash
    set -euo pipefail
    rm -rf build/lambda build/lambda.zip build/requirements.txt
    mkdir -p build/lambda
    uv export --package api --frozen --no-dev --no-emit-workspace --no-hashes \
        -o build/requirements.txt
    uv pip install --quiet --target build/lambda \
        --python-platform {{lambda_platform}} --python-version {{lambda_python}} \
        --only-binary :all: -r build/requirements.txt
    cp -R apps/api/src/api build/lambda/api
    cp -R libs/db/src/radar_db build/lambda/radar_db
    find build/lambda -name __pycache__ -type d -prune -exec rm -rf {} +
    (cd build/lambda && zip -qr ../lambda.zip .)
    ls -lh build/lambda.zip

# Run build/lambda.zip in AWS's Lambda base image and invoke GET /health (needs Docker; native on arm64)
lambda-smoke: lambda-build
    @{{just_executable()}} _lambda-smoke build/lambda.zip api.lambda_handler.handler apps/api/tests/events/health.json '{"statusCode": 200, "body": "{\"status\":\"ok\"}"}' -e DSQL_ENDPOINT=smoke.dsql.eu-west-1.on.aws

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

# Build and upload to the existing function: LAMBDA_FUNCTION_NAME=my-fn just lambda-deploy
lambda-deploy: lambda-build
    #!/usr/bin/env bash
    set -euo pipefail
    : "${LAMBDA_FUNCTION_NAME:?Set LAMBDA_FUNCTION_NAME to the Lambda function to update}"
    aws lambda update-function-code \
        --function-name "$LAMBDA_FUNCTION_NAME" \
        --zip-file fileb://build/lambda.zip \
        --query '[FunctionName,LastModified,CodeSize]' --output text
    aws lambda wait function-updated --function-name "$LAMBDA_FUNCTION_NAME"
    echo "Deployed $LAMBDA_FUNCTION_NAME"

# --- Radar: scheduled scan Lambda ---

# Build build/radar-lambda.zip: locked deps as Linux wheels + radar, radar_db and config/ (settings.toml, prompt.md)
radar-lambda-build:
    #!/usr/bin/env bash
    set -euo pipefail
    prompt=apps/radar/config/prompt.md
    if [[ ! -f "$prompt" ]]; then
        echo "Missing $prompt (it is gitignored). Copy apps/radar/config/prompt.example.md to it and edit." >&2
        exit 1
    fi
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
    cp "$prompt" build/radar-lambda/config/prompt.md
    find build/radar-lambda -name __pycache__ -type d -prune -exec rm -rf {} +
    (cd build/radar-lambda && zip -qr ../radar-lambda.zip .)
    ls -lh build/radar-lambda.zip

# Run build/radar-lambda.zip in AWS's Lambda base image and invoke the dry-run event (no DB, no network)
radar-lambda-smoke: radar-lambda-build
    @{{just_executable()}} _lambda-smoke build/radar-lambda.zip radar.lambda_handler.handler apps/radar/tests/events/dry_run.json '{"dry_run": true, "ok": true}' -e DSQL_ENDPOINT=smoke.dsql.eu-west-1.on.aws -e OPENROUTER_API_KEY=smoke -e NVIDIA_API_KEY=smoke

# Build and upload to the radar function: RADAR_LAMBDA_FUNCTION_NAME=my-fn just radar-lambda-deploy
radar-lambda-deploy: radar-lambda-build
    #!/usr/bin/env bash
    set -euo pipefail
    : "${RADAR_LAMBDA_FUNCTION_NAME:?Set RADAR_LAMBDA_FUNCTION_NAME to the radar Lambda function to update}"
    aws lambda update-function-code \
        --function-name "$RADAR_LAMBDA_FUNCTION_NAME" \
        --zip-file fileb://build/radar-lambda.zip \
        --query '[FunctionName,LastModified,CodeSize]' --output text
    aws lambda wait function-updated --function-name "$RADAR_LAMBDA_FUNCTION_NAME"
    echo "Deployed $RADAR_LAMBDA_FUNCTION_NAME"

# Install the git pre-push hook (runs secrets, sast, zizmor)
hooks:
    uvx pre-commit install
