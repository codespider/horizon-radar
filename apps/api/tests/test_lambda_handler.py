import json
from pathlib import Path

import psycopg
import pytest

import api.app as app_module
from api.lambda_handler import handler
from api.settings import Settings

# Shared with `just lambda smoke`, which sends the same event to the built zip.
EVENT = json.loads((Path(__file__).parent / "events" / "health.json").read_text())


@pytest.fixture(autouse=True)
def no_connections(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("startup must not open a database connection")

    monkeypatch.setattr(psycopg, "connect", fail)


def test_function_url_health_event(monkeypatch):
    monkeypatch.setattr(app_module, "get_settings", lambda: Settings(database_url="postgresql://x/y"))
    resp = handler(EVENT, None)
    assert resp["statusCode"] == 200
    assert json.loads(resp["body"]) == {"status": "ok"}


def test_a_dsql_database_url_is_enough_and_makes_no_aws_call(monkeypatch):
    monkeypatch.setattr(
        app_module, "get_settings",
        lambda: Settings(database_url="postgresql://radar_dev@e.dsql.r.on.aws/postgres"),
    )
    assert handler(EVENT, None)["statusCode"] == 200


def test_missing_database_config_fails_startup(monkeypatch):
    monkeypatch.setattr(
        app_module, "get_settings", lambda: Settings(database_url=None)
    )
    with pytest.raises(Exception, match="DATABASE_URL"):
        handler(EVENT, None)


def test_startup_names_a_dsql_target_without_leaking_the_url(monkeypatch, caplog):
    from fastapi.testclient import TestClient

    url = "postgresql://radar_dev:pw-123@e.dsql.ap-south-1.on.aws/postgres"
    monkeypatch.setattr(app_module, "get_settings", lambda: Settings(database_url=url))
    with caplog.at_level("WARNING", logger="api"), TestClient(app_module.app):
        pass
    assert "e.dsql.ap-south-1.on.aws" in caplog.text and "schema radar" in caplog.text
    assert "pw-123" not in caplog.text


def test_startup_is_quiet_for_a_local_database(monkeypatch, caplog):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(app_module, "get_settings", lambda: Settings(database_url="postgresql://radar:radar@127.0.0.1/radar"))
    with caplog.at_level("WARNING", logger="api"), TestClient(app_module.app):
        pass
    assert "Aurora" not in caplog.text


def test_database_failures_log_the_operation_and_a_traceback_but_answer_503(monkeypatch, caplog):
    import psycopg
    from fastapi.testclient import TestClient

    class Down:
        def list_ranked(self, *args, **kwargs):
            raise psycopg.OperationalError("access denied\nDETAIL:  Session Id: abc")

    monkeypatch.setattr(app_module, "get_settings", lambda: Settings(database_url="postgresql://x/y"))
    app_module.app.dependency_overrides[app_module.get_repository] = lambda: Down()
    try:
        with caplog.at_level("ERROR", logger="api"), TestClient(app_module.app) as client:
            resp = client.get("/feed")
    finally:
        app_module.app.dependency_overrides.clear()
    assert resp.status_code == 503 and "Session Id" not in resp.text
    record = caplog.records[-1]
    assert "list_ranked" in record.getMessage() and "Session Id: abc" in record.getMessage()
    assert record.exc_info is not None


class FakeSsm:
    def __init__(self, value=None, error_code=None):
        self.value, self.error_code, self.calls = value, error_code, []

    def get_parameter(self, **kwargs):
        from botocore.exceptions import ClientError

        self.calls.append(kwargs)
        if self.error_code:
            raise ClientError({"Error": {"Code": self.error_code, "Message": "secret-detail"}}, "GetParameter")
        return {"Parameter": {"Value": self.value}}


@pytest.fixture
def ssm_settings(monkeypatch, tmp_path):
    import api.settings as settings_module

    monkeypatch.chdir(tmp_path)  # Settings reads ./.env; a developer's own file must not leak in
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("RADAR_SSM_PREFIX", "/codespider/radar/api/")
    settings_module.get_settings.cache_clear()
    yield settings_module
    settings_module.get_settings.cache_clear()


def test_database_url_is_read_from_ssm_when_the_environment_has_none(ssm_settings, monkeypatch):
    fake = FakeSsm("postgresql://radar_dev@e.dsql.ap-south-1.on.aws/postgres")
    monkeypatch.setattr(ssm_settings, "_ssm_client", lambda: fake)
    settings = ssm_settings.get_settings()
    assert settings.database_url == "postgresql://radar_dev@e.dsql.ap-south-1.on.aws/postgres"
    assert fake.calls == [{"Name": "/codespider/radar/api/DATABASE_URL", "WithDecryption": True}]
    ssm_settings.get_settings()
    assert len(fake.calls) == 1  # read once per container


def test_a_nonblank_environment_variable_beats_ssm(ssm_settings, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://env@localhost/db")
    monkeypatch.setattr(ssm_settings, "_ssm_client", lambda: pytest.fail("SSM must not be called"))
    assert ssm_settings.get_settings().database_url == "postgresql://env@localhost/db"


def test_no_prefix_means_no_ssm_call(ssm_settings, monkeypatch):
    monkeypatch.delenv("RADAR_SSM_PREFIX")
    monkeypatch.setattr(ssm_settings, "_ssm_client", lambda: pytest.fail("SSM must not be called"))
    assert ssm_settings.get_settings().database_url is None


@pytest.mark.parametrize("value", ["", "   "])
def test_a_blank_parameter_leaves_the_database_unconfigured(ssm_settings, monkeypatch, value):
    monkeypatch.setattr(ssm_settings, "_ssm_client", lambda: FakeSsm(value))
    assert ssm_settings.get_settings().database_url is None


def test_a_missing_parameter_leaves_the_database_unconfigured(ssm_settings, monkeypatch):
    monkeypatch.setattr(ssm_settings, "_ssm_client", lambda: FakeSsm(error_code="ParameterNotFound"))
    assert ssm_settings.get_settings().database_url is None


def test_an_ssm_denial_fails_with_the_error_code_only(ssm_settings, monkeypatch):
    from radar_db import ConfigError

    monkeypatch.setattr(ssm_settings, "_ssm_client", lambda: FakeSsm(error_code="AccessDeniedException"))
    with pytest.raises(ConfigError) as exc:
        ssm_settings.get_settings()
    assert "AccessDeniedException" in str(exc.value) and "secret-detail" not in str(exc.value)


def test_a_whitespace_only_database_url_fails_startup_instead_of_reporting_healthy(monkeypatch, tmp_path):
    import api.settings as settings_module

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", "   ")
    monkeypatch.delenv("RADAR_SSM_PREFIX", raising=False)
    settings_module.get_settings.cache_clear()
    try:
        with pytest.raises(Exception, match="DATABASE_URL"):
            handler(EVENT, None)
    finally:
        settings_module.get_settings.cache_clear()
