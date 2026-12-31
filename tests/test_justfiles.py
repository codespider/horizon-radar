"""The just layout, exercised with stub binaries on PATH: nothing real (containers, Flyway, AWS, uv,
zip, curl) is ever called. The justfiles are copied into a temp repo with a fake .env.deploy, so no
real build artefact or deploy setting is touched.

Runs with the `just` on PATH, or the one named by JUST (CI pins rust-just 1.59.0 through uvx:
JUST=/path/to/wrapper). Skipped when no just is available."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).parents[1]
JUST = os.environ.get("JUST") or shutil.which("just")
if not JUST and os.environ.get("REQUIRE_JUST_TESTS"):
    raise RuntimeError("REQUIRE_JUST_TESTS is set but no `just` was found on PATH (and JUST is unset)")
pytestmark = pytest.mark.skipif(not JUST, reason="just not installed (set JUST)")

STUB = r"""#!/usr/bin/env bash
name="$(basename "$0")"
{
  printf '%s|cwd=%s|uvcfg=%s|api_fn=%s|flywaypw=%s|dsql=%s|flybase=%s|flyurl=%s|args=%s\n' "$name" "$PWD" "${UV_CONFIG_FILE-unset}" \
    "${API_LAMBDA_FUNCTION_NAME-unset}" "$([[ -n "${FLYWAY_PASSWORD-}" ]] && echo set || echo unset)" \
    "${DSQL_HOST-}/${DSQL_PORT-}/${DSQL_DATABASE-}/${DSQL_DB_USER-}" \
    "${FLYWAY_BASELINE_ON_MIGRATE-unset}" "${FLYWAY_URL-unset}" "$*"
} >> "$STUB_LOG"
case "$name" in
  aws) case "$*" in *generate-db-connect*) echo "TOKEN-SECRET-123" ;; esac ;;
  uv)
    # The recipe validates DATABASE_URL with the application's own code: run it for real.
    case "$*" in *radar_db.target*) PYTHONPATH="$REAL_DB_SRC" "$REAL_PY" -m radar_db.target || exit $? ;; esac ;;
  podman|docker)
    case "$*" in
      "compose version") printf '>>>> Executing external compose provider "docker-compose". Please see podman-compose(1) for how to disable this message. <<<<\nDocker Compose version v5.8.1\n' ;;
      *"ps -a"*"io.podman.compose.project"*) printf '%s' "${STUB_PODMAN_MADE-}" ;;
      *"ps -a"*) printf '%s' "${STUB_ALL_CONTAINERS-}" ;;
    esac ;;
  podman-compose|docker-compose|podman-compose-x)
    case "$*" in *pg_database*) echo 1 ;; esac ;;
  curl) case "$*" in *health*) echo '{"statusCode": 200, "body": "{\"status\":\"ok\"}"}' ;; *) echo '{"dry_run": true, "ok": true}' ;; esac ;;
  zip) touch "$2" ;;
  unzip) mkdir -p "$4" ;;
esac
exit 0
"""


@pytest.fixture
def repo(tmp_path):
    """A copy of the justfile tree with stub binaries first on PATH."""
    root = tmp_path / "repo"
    for rel in ["justfile", "just", "scripts/db-compose", "scripts/container-engine", "compose.yaml", "flyway.toml",
                "libs/db/justfile", "apps/api/justfile", "apps/radar/justfile", "apps/api/sql/seed.sql",
                "apps/api/tests/events/health.json", "apps/radar/tests/events/dry_run.json"]:
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if (REPO / rel).is_dir():
            shutil.copytree(REPO / rel, dest)
        else:
            shutil.copy(REPO / rel, dest)
    for rel in ["apps/api/src/api", "libs/db/src/radar_db", "apps/radar/src/radar", "apps/radar/config"]:
        (root / rel).mkdir(parents=True)
    (root / "apps/radar/config/settings.toml").write_text("")
    (root / "apps/radar/config/prompt.md").write_text("")
    (root / ".env.deploy").write_text("API_LAMBDA_FUNCTION_NAME=fake-api\nRADAR_LAMBDA_FUNCTION_NAME=fake-radar\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ["podman", "podman-compose", "docker", "docker-compose", "aws", "flyway", "uv", "curl", "zip", "unzip"]:
        (bin_dir / name).write_text(STUB)
        (bin_dir / name).chmod(0o755)
    wrapper = bin_dir / "just"
    wrapper.write_text(f'#!/bin/sh\nexec {JUST} "$@"\n')
    wrapper.chmod(0o755)
    log = tmp_path / "calls.log"
    log.write_text("")
    return type("Repo", (), {"root": root, "bin": bin_dir, "log": log})


def run(repo, *args, cwd=None, env=None, path_only_stubs=False):
    full_env = {k: v for k, v in os.environ.items()
                if not k.startswith(("COMPOSE", "CONTAINER", "FLYWAY", "DSQL", "AWS", "UV_CONFIG", "CI", "STUB_"))}
    base_path = "/usr/bin:/bin" if path_only_stubs else os.environ["PATH"]
    full_env.update(PATH=f"{repo.bin}:{base_path}", STUB_LOG=str(repo.log),
                    REAL_PY=sys.executable, REAL_DB_SRC=str(REPO / "libs/db/src"), HOME=str(repo.root.parent))
    full_env.update(env or {})
    result = subprocess.run(["just", *args], cwd=cwd or repo.root, env=full_env, capture_output=True, text=True,
                            timeout=60, check=False)
    return result


def calls(repo):
    # smoke runs name their scratch dir and container after the shell PID; ignore that
    return [re.sub(r"(smoke-)\d+", r"\1PID", line).split("|") for line in repo.log.read_text().splitlines()]


def names(repo):
    return [c[0] for c in calls(repo)]


def _args(call):
    return call[-1].removeprefix("args=")


def test_modules_and_imports_are_discovered(repo):
    out = run(repo, "--list").stdout
    for item in ["audit", "secrets", "sast", "zizmor", "security", "hooks", "sync", "lock", "build", "clean",
                 "db-up", "db-schema", "lambda-smoke", "run-radar", "api-dev"]:
        assert item in out
    for ns in ["db", "api", "radar", "lambda"]:
        assert f"{ns} ..." in out or f"{ns}:" in out


@pytest.mark.parametrize("cwd, args", [
    (".", []), (".", ["db"]), (".", ["api"]), (".", ["radar"]), (".", ["lambda"]),
    ("libs/db", []), ("apps/api", []), ("apps/radar", []),
])
def test_bare_just_only_lists_and_calls_nothing(repo, cwd, args):
    result = run(repo, *args, cwd=repo.root / cwd)
    assert result.returncode == 0, result.stderr
    assert "Available recipes" in result.stdout
    assert calls(repo) == []


@pytest.mark.parametrize("root_args, cwd, dir_args", [
    (["radar", "run", "scan", "--now"], "apps/radar", ["run", "scan", "--now"]),
    (["api", "dev"], "apps/api", ["dev"]),
    (["db", "migrate"], "libs/db", ["migrate"]),
    (["db", "validate"], "libs/db", ["validate"]),
])
def test_root_and_component_run_the_same_recipe_from_the_repo_root(repo, root_args, cwd, dir_args):
    assert run(repo, *root_args).returncode == 0
    first = calls(repo)
    repo.log.write_text("")
    assert run(repo, *dir_args, cwd=repo.root / cwd).returncode == 0
    assert calls(repo) == first and first
    for call in first:
        assert call[1] == f"cwd={repo.root.resolve()}" or call[1] == f"cwd={repo.root}"
        assert call[2] == "uvcfg=/dev/null" or call[0] == "flyway"
    assert "uvcfg=/dev/null" in calls(repo)[0][2] or calls(repo)[0][0] == "flyway"


def test_uv_config_is_ignored_in_every_mode(repo):
    run(repo, "radar", "run", "scan")
    run(repo, "run", "scan", cwd=repo.root / "apps/radar")
    run(repo, "api", "dev")
    run(repo, "dev", cwd=repo.root / "apps/api")
    uv = [c for c in calls(repo) if c[0] == "uv"]
    assert len(uv) == 4 and all(c[2] == "uvcfg=/dev/null" for c in uv)


def test_deploy_settings_reach_only_the_lambda_module(repo):
    for args in (["db", "migrate"], ["db", "status"], ["api", "dev"], ["radar", "run", "scan"]):
        run(repo, *args)
    assert all(c[3] == "api_fn=unset" for c in calls(repo))
    repo.log.write_text("")
    assert run(repo, "lambda", "deploy", "api").returncode == 0
    aws = [c for c in calls(repo) if c[0] == "aws"]
    assert aws and "fake-api" in _args(aws[0])


def test_db_compose_calls_all_use_one_provider_and_project(repo):
    for args in (["db", "up"], ["db", "seed"], ["db", "down"]):
        assert run(repo, *args, env={"CI": ""}).returncode == 0
    compose = [c for c in calls(repo) if c[0] == "podman-compose"]
    assert len(compose) >= 5
    assert all(_args(c).startswith("-p horizon-radar -f compose.yaml ") for c in compose)
    assert not [c for c in calls(repo) if c[0] in ("docker", "docker-compose")]


def test_pinned_provider_is_the_only_one_invoked(repo):
    assert run(repo, "db", "up", env={"CONTAINER_ENGINE": "docker"}).returncode == 0
    compose = [c for c in calls(repo) if c[0] in ("docker", "podman-compose", "podman") and "compose" in _args(c)]
    assert compose and all(c[0] == "docker" for c in compose)
    repo.log.write_text("")
    assert run(repo, "db", "up", env={"COMPOSE_CMD": "docker-compose"}).returncode == 0
    assert {c[0] for c in calls(repo)} <= {"docker-compose", "podman", "docker"}
    assert any(c[0] == "docker-compose" for c in calls(repo))
    assert "podman-compose" not in names(repo)


def test_provider_conflict_is_refused_before_anything_changes(repo):
    # a container made by docker-compose (no podman label) exists; the provider resolves to podman-compose
    result = run(repo, "db", "up", env={"STUB_ALL_CONTAINERS": "horizon-radar-db-1\n"})
    assert result.returncode != 0
    assert "conflict" in result.stderr and "horizon-radar-db-1" in result.stderr
    assert "podman-compose" not in names(repo)
    # and the other way round
    repo.log.write_text("")
    result = run(repo, "db", "down", env={"COMPOSE_CMD": "docker-compose", "CONTAINER_ENGINE": "docker",
                                          "STUB_PODMAN_MADE": "horizon-radar_db_1\n"})
    assert result.returncode != 0 and "docker-compose" not in names(repo)


def test_unsupported_environment_fails_before_any_call(repo):
    for args in (["db", "migrate", "staging"], ["db", "status", "prod"], ["db", "validate", ""]):
        result = run(repo, *args)
        assert result.returncode != 0
    assert calls(repo) == []


def test_local_default_never_touches_production_or_aws(repo):
    for args in (["db", "migrate"], ["db", "status"], ["db", "validate"], ["db-schema"], ["db", "up"]):
        assert run(repo, *args, env={"DATABASE_URL": "postgresql://radar_dev@x.dsql.eu-west-1.on.aws/postgres", "AWS_REGION": "eu-west-1"}).returncode == 0
    assert "aws" not in names(repo)
    flyway = [c for c in calls(repo) if c[0] == "flyway"]
    assert flyway and all("-environment=local" in _args(c) and c[4] == "flywaypw=unset" for c in flyway)


def _prod(repo, url, **extra):
    env = {"DATABASE_URL": url, "AWS_REGION": "eu-west-1", **extra}
    return run(repo, "db", "status", "production", env=env)


def test_production_reads_cluster_and_role_from_database_url_and_keeps_the_token_out_of_sight(repo):
    result = run(repo, "db", "migrate", "production")
    assert result.returncode != 0 and "DATABASE_URL" in result.stderr
    assert "aws" not in names(repo) and "flyway" not in names(repo)
    result = _prod(repo, "postgresql://radar_dev:urlpw-123@abc.dsql.eu-west-1.on.aws/postgres", FLYWAY_PASSWORD="mine")
    assert result.returncode == 0, result.stderr
    flyway = [c for c in calls(repo) if c[0] == "flyway"]
    assert len(flyway) == 1 and "-environment=production" in _args(flyway[0]) and flyway[0][4] == "flywaypw=set"
    assert flyway[0][5] == "dsql=abc.dsql.eu-west-1.on.aws/5432/postgres/radar_dev"
    # radar_dev owns the tables: the plain connect token, never the admin one.
    aws = [_args(c) for c in calls(repo) if c[0] == "aws"]
    assert aws == ["dsql generate-db-connect-auth-token --hostname abc.dsql.eu-west-1.on.aws --region eu-west-1"]
    everything = repo.log.read_text() + result.stdout + result.stderr
    assert "TOKEN-SECRET-123" not in everything and "urlpw-123" not in everything


@pytest.mark.parametrize("host", ["evil.dsql.example.com", "abc.dsql.eu-west-1.on.aws.evil.com", "dsql.internal",
                                  ".dsql.eu-west-1.on.aws", "-x.dsql.eu-west-1.on.aws", "a.b.dsql.eu-west-1.on.aws"])
def test_production_accepts_only_a_real_dsql_cluster_host_even_with_aws_region_set(repo, host):
    result = _prod(repo, f"postgresql://radar_dev@{host}/postgres")
    assert result.returncode != 0 and "not an Aurora DSQL cluster" in result.stderr
    assert "aws" not in names(repo) and "flyway" not in names(repo)


def test_ordinary_runs_force_baselining_off_and_ignore_inherited_flyway_settings(repo):
    hostile = {"FLYWAY_BASELINE_ON_MIGRATE": "true", "FLYWAY_URL": "jdbc:postgresql://elsewhere/x"}
    run(repo, "db", "migrate", env=hostile)
    result = _prod(repo, "postgresql://radar_dev@abc.dsql.eu-west-1.on.aws/postgres", **hostile)
    assert result.returncode == 0, result.stderr
    flyway = [c for c in calls(repo) if c[0] == "flyway"]
    assert len(flyway) == 2
    for call in flyway:
        assert call[6] == "flybase=unset" and call[7] == "flyurl=unset" and "-baselineOnMigrate=false" in _args(call)


def test_production_takes_the_region_from_the_cluster_host_and_admin_role_uses_the_admin_token(repo):
    result = run(repo, "db", "status", "production",
                 env={"DATABASE_URL": "postgresql://admin@abc.dsql.us-east-2.on.aws/postgres"})
    assert result.returncode == 0, result.stderr
    aws = [_args(c) for c in calls(repo) if c[0] == "aws"]
    assert aws == ["dsql generate-db-connect-admin-auth-token --hostname abc.dsql.us-east-2.on.aws --region us-east-2"]


@pytest.mark.parametrize("url", [
    "postgresql://radar:radar@127.0.0.1:5433/radar",
    "postgresql://radar_dev@localhost/postgres",
    "postgresql://radar_dev@db.example.com/postgres",
    "postgresql://abc.dsql.eu-west-1.on.aws/postgres",
    "mysql://radar_dev@abc.dsql.eu-west-1.on.aws/postgres",
])
def test_production_refuses_a_database_url_that_is_not_a_dsql_cluster_with_a_role(repo, url):
    result = _prod(repo, url)
    assert result.returncode != 0
    assert "aws" not in names(repo) and "flyway" not in names(repo)
    assert "radar:radar" not in result.stdout + result.stderr


def test_legacy_names_forward_to_the_same_recipes(repo):
    pairs = [(["db-up"], ["db", "up"]), (["db-down"], ["db", "down"]), (["db-schema"], ["db", "migrate"]),
             (["db-seed"], ["db", "seed"]), (["api-dev"], ["api", "dev"]),
             (["run-radar", "scan", "--now"], ["radar", "run", "scan", "--now"]),
             (["lambda-build", "api"], ["lambda", "build", "api"]),
             (["lambda-smoke", "radar"], ["lambda", "smoke", "radar"])]
    for old, new in pairs:
        repo.log.write_text("")
        assert run(repo, *old).returncode == 0, old
        legacy = [c[:1] + c[3:] for c in calls(repo)]  # ignore cwd/uvcfg
        repo.log.write_text("")
        assert run(repo, *new).returncode == 0, new
        assert [c[:1] + c[3:] for c in calls(repo)] == legacy and legacy, (old, new)


def test_db_schema_migrates_with_flyway_not_a_schema_file(repo):
    run(repo, "db-schema")
    assert [c[0] for c in calls(repo)] == ["flyway"]


def test_compatibility_recipes_hold_no_logic():
    text = (REPO / "just" / "compatibility.just").read_text()
    recipes = [line for line in text.splitlines() if line and not line.startswith(("#", " "))]
    assert recipes and all("::" in line for line in recipes)
    assert "compose" not in text and "docker" not in text and "podman" not in text


def test_lambda_smoke_uses_podman_locally_and_docker_in_ci(repo):
    assert run(repo, "lambda", "smoke", "api").returncode == 0
    assert any(c[0] == "podman" and _args(c).startswith("run -d") for c in calls(repo))
    repo.log.write_text("")
    assert run(repo, "lambda", "smoke", "api", env={"CI": "true"}).returncode == 0
    assert any(c[0] == "docker" and _args(c).startswith("run -d") for c in calls(repo))
    assert not any(c[0] == "podman" for c in calls(repo))


def test_lambda_smoke_expectations_are_kept(repo):
    assert run(repo, "lambda", "smoke", "all").returncode == 0
    runs = [_args(c) for c in calls(repo) if c[0] == "podman" and " run -d" in " " + _args(c)]
    assert any("api.lambda_handler.handler" in r for r in runs) and any("radar.lambda_handler.handler" in r for r in runs)
    assert all("--platform linux/arm64" in r and "public.ecr.aws/lambda/python:3.14@sha256:" in r for r in runs)


def test_lambda_target_and_deploy_checks_run_before_any_build(repo):
    result = run(repo, "lambda", "build", "nonsense")
    assert result.returncode == 2 and "target must be api, radar or all" in result.stderr
    assert calls(repo) == []
    (repo.root / ".env.deploy").write_text("API_LAMBDA_FUNCTION_NAME=fake-api\n")
    result = run(repo, "lambda", "deploy", "radar")
    assert result.returncode == 1 and "RADAR_LAMBDA_FUNCTION_NAME" in result.stderr
    result = run(repo, "lambda", "deploy", "all")
    assert result.returncode == 1
    assert "aws" not in names(repo) and "uv" not in names(repo)


def test_lambda_default_target_builds_both_and_deploy_waits(repo):
    assert run(repo, "lambda", "build").returncode == 0
    zips = [_args(c) for c in calls(repo) if c[0] == "zip"]
    assert len(zips) == 2
    repo.log.write_text("")
    assert run(repo, "lambda", "deploy", "api").returncode == 0
    aws = [_args(c) for c in calls(repo) if c[0] == "aws"]
    assert aws[0].startswith("lambda update-function-code") and "fileb://build/api-lambda.zip" in aws[0]
    assert aws[1].startswith("lambda wait function-updated")


def test_security_recipes_are_unchanged_from_the_imported_file():
    text = (REPO / "just" / "security.just").read_text()
    assert "version=8.30.1" in text and "semgrep==1.189.0" in text
    assert "uvx ruff@0.17.7 check" in (REPO / "justfile").read_text()  # `lint` lives at the root
    assert "uvx zizmor@1.33.1 --offline ." in text and "uvx pre-commit install" in text


def test_podman_compose_wrapper_is_classified_by_its_version_line_not_its_banner(repo):
    # `podman compose` delegating to docker-compose prints a banner that mentions podman-compose;
    # it must still count as docker-compose, so a podman-compose container is a conflict.
    result = run(repo, "db", "up", env={"COMPOSE_CMD": "podman compose", "CONTAINER_ENGINE": "podman",
                                        "STUB_ALL_CONTAINERS": "horizon-radar_db_1\n",
                                        "STUB_PODMAN_MADE": "horizon-radar_db_1\n"})
    assert result.returncode != 0 and "(docker-compose)" in result.stderr
    assert not [c for c in calls(repo) if c[0] == "podman" and _args(c).startswith("compose -p")]


def test_radar_scan_is_the_same_command_as_radar_run_scan_from_both_places(repo):
    run(repo, "radar", "run", "scan")
    run(repo, "radar", "scan")
    run(repo, "scan", cwd=repo.root / "apps/radar")
    uv = [c for c in calls(repo) if c[0] == "uv"]
    assert len(uv) == 3 and len({(c[1], _args(c)) for c in uv}) == 1
    assert _args(uv[0]) == "run --package radar radar scan"
