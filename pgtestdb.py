"""Safety guard and schema builder for tests that drop and rebuild tables.

Destructive fixtures may only touch the local, disposable `radar_test` database named by
TEST_DATABASE_URL. `check_target` runs before any SQL that changes anything; the schema is
built from the same versioned Flyway migrations the real databases use."""

import os
from pathlib import Path

import psycopg
import psycopg.conninfo

TEST_DATABASE = "radar_test"
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
# libpq fills anything missing from the connection string out of these, and PGHOSTADDR / PGSERVICE can even
# redirect a URL that looks local. The target must come from TEST_DATABASE_URL alone.
TARGET_ENV_VARS = ("PGHOST", "PGHOSTADDR", "PGPORT", "PGDATABASE", "PGSERVICE", "PGSERVICEFILE", "PGSYSCONFDIR",
                   "PGOPTIONS", "PGPASSFILE", "PGTARGETSESSIONATTRS", "PGCHANNELBINDING")
MIGRATIONS = Path(__file__).parent / "libs" / "db" / "sql" / "migrations"


class UnsafeTestDatabase(Exception):
    """The test database URL is not the designated local, disposable database."""


def check_url(url: str | None) -> dict[str, str]:
    """Reject anything but the designated local test database. Pure: no connection is made."""
    if not url:
        raise UnsafeTestDatabase("TEST_DATABASE_URL is not set")
    inherited = [name for name in TARGET_ENV_VARS if os.environ.get(name)]
    if inherited:
        raise UnsafeTestDatabase(
            f"{', '.join(inherited)} set in the environment; libpq would let it override or complete "
            "TEST_DATABASE_URL. Unset it for the test run"
        )
    try:
        parts = psycopg.conninfo.conninfo_to_dict(url)
    except psycopg.ProgrammingError as exc:
        raise UnsafeTestDatabase("TEST_DATABASE_URL is not a valid connection string") from exc
    # Everything that decides where we connect must be in the URL, not in PG* variables or a service file.
    if parts.get("service"):
        raise UnsafeTestDatabase("TEST_DATABASE_URL must not use a connection service file")
    hosts = [h for h in (parts.get("host") or "").split(",") if h]
    if not hosts:
        raise UnsafeTestDatabase("TEST_DATABASE_URL must name a loopback host explicitly")
    for host in hosts + [h for h in (parts.get("hostaddr") or "").split(",") if h]:
        lowered = host.lower()
        if "dsql" in lowered or "amazonaws" in lowered:
            raise UnsafeTestDatabase("TEST_DATABASE_URL points at an Aurora DSQL / AWS host")
        if lowered not in LOOPBACK_HOSTS:
            raise UnsafeTestDatabase(f"TEST_DATABASE_URL host {host!r} is not local (127.0.0.1, ::1 or localhost)")
    if parts.get("dbname") != TEST_DATABASE:
        raise UnsafeTestDatabase(
            f"TEST_DATABASE_URL must name the designated test database {TEST_DATABASE!r}, got {parts.get('dbname')!r}"
        )
    return parts


def check_target(conn: psycopg.Connection) -> None:
    """Read-only checks on the live connection, before anything is dropped."""
    database, history = conn.execute(
        "SELECT current_database(), to_regclass('flyway_schema_history')"
    ).fetchone()
    if database != TEST_DATABASE:
        raise UnsafeTestDatabase(f"connected to {database!r}, not {TEST_DATABASE!r}")
    if history is not None:
        raise UnsafeTestDatabase("the target holds Flyway migration history; refusing to reset it")


def migration_files() -> list[Path]:
    """V<version>__<name>.sql files in version order."""
    return sorted(MIGRATIONS.glob("V*__*.sql"), key=lambda p: int(p.name[1:].split("__")[0]))


def reset_schema(url: str | None) -> str:
    """Guard, then drop the application tables and rebuild them from the migrations."""
    check_url(url)
    with psycopg.connect(url, autocommit=True) as conn:
        check_target(conn)
        conn.execute("DROP TABLE IF EXISTS story_ratings")
        conn.execute("DROP TABLE IF EXISTS ranked_stories")
        for path in migration_files():
            conn.execute(path.read_text())
    return url
