# Lambda packaging, smoke tests and deploys: a module of the root justfile (`just lambda build|smoke|deploy`).
# Not independently executable: it lives in just/ and runs with the repository root as working directory.

# Deploy settings (Lambda function names) come from .env.deploy; see .env.deploy.example.
# Loaded only here, so database, API and radar recipes never see them, and never the API keys in .env.
set dotenv-filename := ".env.deploy"
set working-directory := ".."

# Every recipe ignores personal uv config (see the root justfile).
export UV_CONFIG_FILE := "/dev/null"

default:
    @{{just_executable()}} --justfile {{source_file()}} --list

# Match these to the existing function (Runtime / Architecture in the console)
lambda_python := env_var_or_default("LAMBDA_PYTHON", "3.14")
lambda_platform := env_var_or_default("LAMBDA_PLATFORM", "aarch64-manylinux_2_28")
# Must match lambda_platform; the image is AWS's Python 3.14 Lambda base (pinned by digest).
lambda_docker_platform := env_var_or_default("LAMBDA_DOCKER_PLATFORM", "linux/arm64")
lambda_image := "public.ecr.aws/lambda/python:3.14@sha256:ac9733382b5be786342d4b61733b9ffac44c1d8868158137052ac542b20437f7"

# Public entrypoints, same shape for every Lambda: just lambda build|smoke|deploy [api|radar|all] (default all).
# Deploy needs API_LAMBDA_FUNCTION_NAME and/or RADAR_LAMBDA_FUNCTION_NAME (checked before anything is built or uploaded).

# Build the Lambda zip(s) into build/
build target='all':
    @{{just_executable()}} --justfile {{source_file()}} _each build {{target}}

# Run the built zip(s) in AWS's Lambda base image: API gets GET /health, radar gets a dry run (needs Podman or Docker; native on arm64)
smoke target='all':
    @{{just_executable()}} --justfile {{source_file()}} _each smoke {{target}}

# Build and upload the Lambda(s) to the existing function(s), then wait until they are updated
deploy target='all':
    @{{just_executable()}} --justfile {{source_file()}} _each deploy {{target}}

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
        {{just_executable()}} --justfile {{source_file()}} "_{{action}}-$t"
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
    @{{just_executable()}} --justfile {{source_file()}} _lambda-smoke build/api-lambda.zip api.lambda_handler.handler apps/api/tests/events/health.json '{"statusCode": 200, "body": "{\"status\":\"ok\"}"}' -e DATABASE_URL=postgresql://radar_dev@smoke.dsql.eu-west-1.on.aws/postgres

# Shared by the smoke recipes: unzip, run in the Lambda image, invoke once, compare the response to the expected JSON subset
_lambda-smoke zip handler event expect *docker_env:
    #!/usr/bin/env bash
    set -euo pipefail
    engine="$(scripts/container-engine)"
    name="lambda-smoke-$$"
    dir="build/smoke-$$"
    rm -rf "$dir" && mkdir -p "$dir"
    unzip -q {{zip}} -d "$dir"
    trap '"$engine" rm -f "$name" >/dev/null 2>&1 || true; rm -rf "$dir"' EXIT
    "$engine" run -d --rm --name "$name" --platform {{lambda_docker_platform}} \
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
    @{{just_executable()}} --justfile {{source_file()}} _upload build/api-lambda.zip "$API_LAMBDA_FUNCTION_NAME"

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
    @{{just_executable()}} --justfile {{source_file()}} _lambda-smoke build/radar-lambda.zip radar.lambda_handler.handler apps/radar/tests/events/dry_run.json '{"dry_run": true, "ok": true}' -e DATABASE_URL=postgresql://radar_dev@smoke.dsql.eu-west-1.on.aws/postgres -e OPENROUTER_API_KEY=smoke -e NVIDIA_API_KEY=smoke

_deploy-radar: _build-radar
    @{{just_executable()}} --justfile {{source_file()}} _upload build/radar-lambda.zip "$RADAR_LAMBDA_FUNCTION_NAME"
