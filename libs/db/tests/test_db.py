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
    for name in ("DATABASE_URL", "DB_SCHEMA"):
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


def test_plain_url_makes_no_aws_call(captured):
    s = Settings(database_url="postgresql://u:p@localhost/db")
    assert db.connect(s, dsql_client=_no_aws) == "CONN"
    assert captured["args"] == ("postgresql://u:p@localhost/db",)


def test_dsql_url_uses_the_cluster_role_region_iam_token_and_tls(captured):
    fake = FakeDsql()
    s = Settings(database_url="postgresql://radar_dev:ignored-pw@abc.dsql.ap-south-1.on.aws/postgres")
    regions = []
    db.connect(s, dsql_client=lambda region: regions.append(region) or fake)
    kw = captured["kwargs"]
    assert regions == ["ap-south-1"]
    assert fake.calls == [("user", "abc.dsql.ap-south-1.on.aws", "ap-south-1")]
    assert (kw["host"], kw["port"], kw["dbname"], kw["user"]) == ("abc.dsql.ap-south-1.on.aws", 5432, "postgres", "radar_dev")
    assert kw["password"] == "TOKEN" and kw["sslmode"] == "require"
    assert captured["args"] == ()  # no URL (and no URL password) is passed to the driver


def test_dsql_url_without_a_database_uses_postgres(captured):
    db.connect(Settings(database_url="postgresql://radar_dev@abc.dsql.ap-south-1.on.aws"), dsql_client=lambda r: FakeDsql())
    assert captured["kwargs"]["dbname"] == "postgres"


def test_admin_role_uses_the_admin_token(captured):
    fake = FakeDsql()
    db.connect(Settings(database_url="postgresql://admin@abc.dsql.us-east-2.on.aws/postgres"), dsql_client=lambda r: fake)
    assert fake.calls == [("admin", "abc.dsql.us-east-2.on.aws", "us-east-2")]


@pytest.mark.parametrize("url", [
    "postgresql://abc.dsql.eu-west-1.on.aws/postgres",
    "mysql://radar_dev:secret-pw@abc.dsql.eu-west-1.on.aws/postgres",
])
def test_dsql_url_needs_a_role_and_a_postgres_scheme(captured, url):
    with pytest.raises(db.ConfigError) as exc:
        db.connect(Settings(database_url=url), dsql_client=lambda r: FakeDsql())
    assert "secret-pw" not in str(exc.value)
    assert captured == {}


def test_nothing_configured_raises_without_connecting(captured):
    with pytest.raises(db.ConfigError, match="DATABASE_URL"):
        db.connect(Settings(), dsql_client=_no_aws)
    assert captured == {}


def test_token_is_not_logged(captured, caplog):
    caplog.set_level("DEBUG")
    db.connect(Settings(database_url="postgresql://radar_dev@e.dsql.r.on.aws/postgres"), dsql_client=lambda r: FakeDsql())
    assert "TOKEN" not in caplog.text


def test_check_configured_accepts_a_url_without_connecting(captured):
    db.check_configured(Settings(database_url="postgresql://u:p@localhost/db"))
    db.check_configured(Settings(database_url="postgresql://radar_dev@e.dsql.r.on.aws/postgres"))
    assert captured == {}


def test_check_configured_rejects_empty_settings(captured):
    with pytest.raises(db.ConfigError):
        db.check_configured(Settings())


@pytest.mark.parametrize("url, expected", [
    ("postgresql://radar_dev@abc.dsql.ap-south-1.on.aws/postgres", "radar"),
    ("postgresql://radar:radar@127.0.0.1:5433/radar", "public"),
])
def test_schema_follows_the_url_unless_overridden(url, expected):
    assert Settings(database_url=url).schema_name == expected
    assert Settings(database_url=url, db_schema="radar_test").schema_name == "radar_test"
