"""Integration test against a real Postgres. Skipped unless TEST_DATABASE_URL is set,
e.g. TEST_DATABASE_URL=postgresql://radar:radar@127.0.0.1:5433/radar (after `just db-up`)."""

import os
from pathlib import Path

import psycopg
import pytest

from api.repository import PostgresFeedRepository
from api.settings import Settings

URL = os.environ.get("TEST_DATABASE_URL")
SQL = Path(__file__).parents[1] / "sql"

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def repo():
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS ranked_stories")
        conn.execute((SQL / "schema.sql").read_text())
        conn.execute((SQL / "seed.sql").read_text())
    return PostgresFeedRepository(Settings(database_url=URL))


def test_seed_is_ranked_descending(repo):
    scores = [s.score for s in repo.list_ranked(50)]
    assert len(scores) == 7
    assert scores == sorted(scores, reverse=True)


def test_limit(repo):
    assert [s.score for s in repo.list_ranked(2)] == [94, 88]


def test_null_url_and_apostrophe_survive(repo):
    stories = {s.external_id: s for s in repo.list_ranked(50)}
    assert stories["dummy-6"].url is None
    assert "reader's" in stories["dummy-7"].reasoning


def test_schema_and_seed_are_rerunnable(repo):
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute((SQL / "schema.sql").read_text())
        conn.execute((SQL / "seed.sql").read_text())
    assert len(repo.list_ranked(50)) == 7


def test_reads_from_configured_schema(repo):
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS radar_test")
        conn.execute("DROP TABLE IF EXISTS radar_test.ranked_stories")
        conn.execute("CREATE TABLE radar_test.ranked_stories (LIKE public.ranked_stories INCLUDING ALL)")
        conn.execute("INSERT INTO radar_test.ranked_stories SELECT * FROM public.ranked_stories WHERE score = 94")
    other = PostgresFeedRepository(Settings(database_url=URL, db_schema="radar_test"))
    assert [s.score for s in other.list_ranked(50)] == [94]
