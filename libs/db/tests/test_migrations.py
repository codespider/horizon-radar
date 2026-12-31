"""Flyway migrations against the designated local test database. Skipped without `flyway` on PATH
or TEST_DATABASE_URL. Each test works in its own throwaway schema inside `radar_test`, and the
migration files in the repository are never modified (edits are made on temp copies)."""

import os
import shutil
import subprocess
import uuid
from pathlib import Path

import pgtestdb
import psycopg
import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = [
    pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set"),
    pytest.mark.skipif(shutil.which("flyway") is None, reason="flyway not installed"),
]
REPO = Path(__file__).parents[3]


@pytest.fixture
def target(tmp_path):
    """(schema, migrations dir copy, run) in a throwaway schema; dropped afterwards."""
    pgtestdb.check_url(URL)
    schema = f"fw_{uuid.uuid4().hex[:10]}"
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    for path in pgtestdb.migration_files():
        shutil.copy(path, migrations)
    with psycopg.connect(URL, autocommit=True) as conn:
        pgtestdb.check_target(conn)
        conn.execute(f"CREATE SCHEMA {schema}")

    def run(*args, locations=migrations):
        host_port_db = URL.split("@", 1)[1]
        return subprocess.run(
            ["flyway", "-environment=local", f"-url=jdbc:postgresql://{host_port_db}", f"-schemas={schema}",
             f"-defaultSchema={schema}", f"-locations=filesystem:{locations}", *args],
            cwd=REPO, capture_output=True, text=True, timeout=60, check=False,
        )

    yield schema, migrations, run
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA {schema} CASCADE")


def _columns(schema, table):
    with psycopg.connect(URL) as conn:
        rows = conn.execute(
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema = %s AND table_name = %s ORDER BY column_name", (schema, table)).fetchall()
    return {name: (kind, nullable) for name, kind, nullable in rows}


def test_fresh_apply_builds_the_expected_schema(target):
    schema, _, run = target
    result = run("migrate")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "now at version v003" in result.stdout
    stories = _columns(schema, "ranked_stories")
    assert stories["prompt_version"] == ("text", "YES")
    assert stories["score"] == ("integer", "NO") and stories["url"] == ("text", "YES")
    assert set(_columns(schema, "story_ratings")) == {
        "user_id", "source", "external_id", "rating", "reason", "score_at_rating", "model",
        "prompt_version", "rated_at"}


def test_stepwise_upgrade_keeps_rows(target):
    schema, migrations, run = target
    (migrations / "V002__add_prompt_version.sql").rename(migrations.parent / "V002.hold")
    (migrations / "V003__create_story_ratings.sql").rename(migrations.parent / "V003.hold")
    assert run("migrate").returncode == 0
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(
            f"INSERT INTO {schema}.ranked_stories (source, external_id, title, score, reasoning, provider, model, "
            "scored_at) VALUES ('hn', '1', 'T', 90, 'r', 'p', 'm', now())")
    (migrations.parent / "V002.hold").rename(migrations / "V002__add_prompt_version.sql")
    (migrations.parent / "V003.hold").rename(migrations / "V003__create_story_ratings.sql")
    assert run("migrate").returncode == 0
    with psycopg.connect(URL) as conn:
        assert conn.execute(f"SELECT title, prompt_version FROM {schema}.ranked_stories").fetchall() == [("T", None)]


def test_repeated_migrate_is_a_no_op(target):
    _, _, run = target
    assert run("migrate").returncode == 0
    again = run("migrate")
    assert again.returncode == 0
    assert "No migration necessary" in again.stdout and "Migrating" not in again.stdout


def test_validate_detects_a_modified_applied_migration(target):
    _, migrations, run = target
    assert run("migrate").returncode == 0
    assert run("validate").returncode == 0
    path = migrations / "V002__add_prompt_version.sql"
    path.write_text(path.read_text() + "-- edited after it was applied\n")
    result = run("validate")
    assert result.returncode != 0
    assert "checksum" in (result.stdout + result.stderr).lower()


def test_badly_named_file_is_rejected(target):
    _, migrations, run = target
    (migrations / "2026-12-20-add-something.sql").write_text("SELECT 1;\n")
    result = run("validate")
    assert result.returncode != 0
    assert "Unrecognised migration name" in result.stdout + result.stderr


def test_clean_is_disabled(target):
    # Runs against the throwaway schema in radar_test, never the dev or any real database: if clean
    # were enabled, the most it could remove is this scratch schema.
    schema, _, run = target
    assert run("migrate").returncode == 0
    result = run("clean")
    assert result.returncode != 0 and "disabled" in result.stdout + result.stderr
    assert _columns(schema, "ranked_stories"), "clean must not have removed anything"
