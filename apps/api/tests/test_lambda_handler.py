import json
from pathlib import Path

import psycopg
import pytest

import api.app as app_module
from api.lambda_handler import handler
from api.settings import Settings

# Shared with `just lambda-smoke`, which sends the same event to the built zip.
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


def test_dsql_endpoint_alone_is_enough_and_makes_no_aws_call(monkeypatch):
    monkeypatch.setattr(
        app_module, "get_settings",
        lambda: Settings(database_url=None, dsql_endpoint="e.dsql.r.on.aws"),
    )
    assert handler(EVENT, None)["statusCode"] == 200


def test_missing_database_config_fails_startup(monkeypatch):
    monkeypatch.setattr(
        app_module, "get_settings", lambda: Settings(database_url=None, dsql_endpoint=None)
    )
    with pytest.raises(Exception, match="DATABASE_URL"):
        handler(EVENT, None)
