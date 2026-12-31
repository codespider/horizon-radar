"""The destructive-fixture guard rejects unsafe targets before any SQL runs. No database needed."""

import pgtestdb
import psycopg
import pytest

GOOD = "postgresql://radar:radar@127.0.0.1:5433/radar_test"


@pytest.fixture(autouse=True)
def no_connection(monkeypatch):
    def refuse(*a, **kw):
        raise AssertionError("the guard connected before rejecting the target")

    monkeypatch.setattr(psycopg, "connect", refuse)


@pytest.mark.parametrize("url", [GOOD, "postgresql://radar:radar@localhost:5432/radar_test",
                                 "postgresql://radar:radar@[::1]:5432/radar_test"])
def test_designated_local_database_is_accepted(url):
    assert pgtestdb.check_url(url)["dbname"] == "radar_test"


@pytest.mark.parametrize("url, why", [
    (None, "not set"),
    ("", "not set"),
    ("postgresql://radar:radar@db.example.com:5432/radar_test", "not local"),
    ("postgresql://radar:radar@10.0.0.5:5432/radar_test", "not local"),
    ("postgresql://radar:radar@abc.dsql.eu-west-1.on.aws:5432/radar_test", "DSQL"),
    ("postgresql://radar:radar@x.amazonaws.com/radar_test", "AWS"),
    ("postgresql://radar:radar@127.0.0.1:5433/radar", "dev database"),
    ("postgresql://radar:radar@127.0.0.1:5433/postgres", "not designated"),
    ("postgresql://radar:radar@127.0.0.1:5433/", "no database named"),
    ("postgresql://radar:radar@/radar_test", "no host (unix socket / PGHOST)"),
    ("postgresql://radar:radar@127.0.0.1,db.example.com/radar_test", "second host not local"),
    ("postgresql://radar@127.0.0.1/radar_test?service=prod", "service file"),
    ("postgresql://radar@127.0.0.1/radar_test?hostaddr=10.1.1.1", "hostaddr not local"),
])
def test_unsafe_targets_are_rejected_without_connecting(url, why):
    with pytest.raises(pgtestdb.UnsafeTestDatabase):
        pgtestdb.reset_schema(url)


@pytest.mark.parametrize("name, value", [
    ("PGHOST", "db.example.com"), ("PGHOSTADDR", "10.1.1.1"), ("PGPORT", "5432"), ("PGDATABASE", "radar_test"),
    ("PGSERVICE", "prod"), ("PGSERVICEFILE", "/tmp/svc"), ("PGSYSCONFDIR", "/tmp"), ("PGOPTIONS", "-c search_path=x"),
    ("PGPASSFILE", "/tmp/pass"), ("PGTARGETSESSIONATTRS", "any"),
])
def test_inherited_postgres_variables_cannot_bypass_the_guard(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(pgtestdb.UnsafeTestDatabase, match=name):
        pgtestdb.reset_schema(GOOD)


def test_database_url_variable_is_not_used(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", GOOD)
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    with pytest.raises(pgtestdb.UnsafeTestDatabase):
        pgtestdb.reset_schema(None)


def test_migrations_are_found_in_version_order():
    assert [p.name[:4] for p in pgtestdb.migration_files()] == ["V001", "V002", "V003"]
