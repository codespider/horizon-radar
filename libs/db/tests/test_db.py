import psycopg
import pytest

from radar_db import db
from radar_db.settings import DbSettings as Settings


class FakeDsql:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def generate_db_connect_admin_auth_token(self, endpoint, region):
        self.calls.append(("admin", endpoint, region))
        return "TOKEN"

    def generate_db_connect_auth_token(self, endpoint, region):
        self.calls.append(("user", endpoint, region))
        return "TOKEN"


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """DbSettings reads ./.env and the process env; a developer's local DATABASE_URL
    must not leak into tests about what is (not) configured."""
    monkeypatch.chdir(tmp_path)
    for name in ("DATABASE_URL", "DSQL_ENDPOINT", "DB_SCHEMA", "DSQL_USER", "DSQL_REGION", "AWS_REGION"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def captured(monkeypatch):
    seen: dict = {}

    def fake_connect(*args, **kwargs):
        seen["args"], seen["kwargs"] = args, kwargs
        return "CONN"

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    return seen


def _no_aws(_region):
    raise AssertionError("AWS must not be called in URL mode")


def test_url_mode_makes_no_aws_call(captured):
    s = Settings(database_url="postgresql://u:p@localhost/db", dsql_endpoint="ignored")
    assert db.connect(s, dsql_client=_no_aws) == "CONN"
    assert captured["args"] == ("postgresql://u:p@localhost/db",)


def test_dsql_mode_uses_iam_token_and_tls(captured):
    fake = FakeDsql()
    s = Settings(dsql_endpoint="abc.dsql.eu-west-1.on.aws", dsql_region="eu-west-1")
    db.connect(s, dsql_client=lambda region: fake)
    kw = captured["kwargs"]
    assert fake.calls == [("admin", "abc.dsql.eu-west-1.on.aws", "eu-west-1")]
    assert kw["host"] == "abc.dsql.eu-west-1.on.aws"
    assert kw["user"] == "admin" and kw["dbname"] == "postgres"
    assert kw["password"] == "TOKEN" and kw["sslmode"] == "require"


def test_custom_role_uses_non_admin_token(captured):
    fake = FakeDsql()
    s = Settings(dsql_endpoint="e.dsql.r.on.aws", dsql_region="r", dsql_user="radar_app")
    db.connect(s, dsql_client=lambda region: fake)
    assert fake.calls == [("user", "e.dsql.r.on.aws", "r")]
    assert captured["kwargs"]["user"] == "radar_app"
    assert captured["kwargs"]["sslmode"] == "require"


def test_nothing_configured_raises_without_connecting(captured):
    with pytest.raises(db.ConfigError):
        db.connect(Settings(), dsql_client=_no_aws)
    assert captured == {}


def test_token_is_not_logged(captured, caplog):
    fake = FakeDsql()
    caplog.set_level("DEBUG")
    db.connect(Settings(dsql_endpoint="e", dsql_region="r"), dsql_client=lambda r: fake)
    assert "TOKEN" not in caplog.text


def test_check_configured_accepts_either_mode_without_connecting(captured):
    db.check_configured(Settings(database_url="postgresql://u:p@localhost/db"))
    db.check_configured(Settings(dsql_endpoint="e.dsql.r.on.aws"))
    assert captured == {}


def test_check_configured_rejects_empty_settings(captured):
    with pytest.raises(db.ConfigError):
        db.check_configured(Settings())
    assert captured == {}


def test_iam_mode_connects_to_the_dsql_host_in_database_url_with_a_token_and_full_tls(captured):
    fake = FakeDsql()
    s = Settings(database_url="postgresql://radar_ingestion:ignored-pw@abc.dsql.eu-west-1.on.aws/postgres", database_iam=True)
    db.connect(s, dsql_client=lambda region: fake)
    kw = captured["kwargs"]
    assert fake.calls == [("user", "abc.dsql.eu-west-1.on.aws", "eu-west-1")]
    assert (kw["host"], kw["port"], kw["dbname"], kw["user"]) == ("abc.dsql.eu-west-1.on.aws", 5432, "postgres", "radar_ingestion")
    assert kw["password"] == "TOKEN" and kw["sslmode"] == "verify-full"
    assert "args" not in captured or captured["args"] == ()


def test_iam_mode_with_the_admin_role_uses_the_admin_token(captured):
    fake = FakeDsql()
    s = Settings(database_url="postgresql://admin@abc.dsql.us-east-2.on.aws/postgres", database_iam=True, dsql_region="eu-west-1")
    db.connect(s, dsql_client=lambda region: fake)
    assert fake.calls == [("admin", "abc.dsql.us-east-2.on.aws", "eu-west-1")]


@pytest.mark.parametrize("url", [
    "postgresql://radar:radar@127.0.0.1:5433/radar",
    "postgresql://radar_dev:secret-pw@db.example.com/postgres",
    "postgresql://abc.dsql.eu-west-1.on.aws/postgres",
    "mysql://radar_dev@abc.dsql.eu-west-1.on.aws/postgres",
])
def test_iam_mode_refuses_urls_that_are_not_a_dsql_cluster_with_a_role(captured, url):
    with pytest.raises(db.ConfigError) as exc:
        db.connect(Settings(database_url=url, database_iam=True), dsql_client=_no_aws)
    assert "secret-pw" not in str(exc.value) and "radar:radar" not in str(exc.value)
    assert captured == {}
