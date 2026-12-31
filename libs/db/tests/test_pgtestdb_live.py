"""Guard checks that need a live database: refuses to reset one holding Flyway history."""

import os

import pgtestdb
import psycopg
import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


def test_database_with_flyway_history_is_not_reset():
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS flyway_schema_history")
        conn.execute("CREATE TABLE flyway_schema_history (installed_rank int)")
        conn.execute("DROP TABLE IF EXISTS ranked_stories")
        conn.execute("CREATE TABLE ranked_stories (marker int)")
        try:
            with pytest.raises(pgtestdb.UnsafeTestDatabase, match="Flyway"):
                pgtestdb.reset_schema(URL)
            # nothing was dropped
            assert conn.execute("SELECT to_regclass('ranked_stories')").fetchone()[0] is not None
            assert conn.execute("SELECT count(*) FROM information_schema.columns "
                                "WHERE table_name = 'ranked_stories' AND column_name = 'marker'").fetchone()[0] == 1
        finally:
            conn.execute("DROP TABLE IF EXISTS flyway_schema_history")
            conn.execute("DROP TABLE IF EXISTS ranked_stories")
