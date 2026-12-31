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
