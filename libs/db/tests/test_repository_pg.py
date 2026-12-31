"""Integration tests against a real Postgres. Skipped unless TEST_DATABASE_URL is set,
e.g. TEST_DATABASE_URL=postgresql://radar:radar@127.0.0.1:5433/radar_test (after `just db up`).
The URL must name the local, disposable `radar_test` database; the fixtures refuse anything else."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import psycopg.conninfo
import psycopg.errors
import pytest

from radar_db import DbSettings, RankedStory, Rating, StoryRepository

URL = os.environ.get("TEST_DATABASE_URL")
API_SQL = Path(__file__).parents[3] / "apps" / "api" / "sql"

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")

T0 = datetime(2026, 12, 13, 8, 0, tzinfo=UTC)


def story(external_id="1", score=90, source="hackernews", minutes=0, **kw) -> RankedStory:
    base = {
        "source": source, "external_id": external_id, "title": f"T{external_id}",
        "url": f"https://{external_id}.example.com", "points": 10, "comments": 2, "score": score,
        "reasoning": "because", "provider": "nvidia", "model": "m",
        "scored_at": T0 + timedelta(minutes=minutes),
    }
    base.update(kw)
    return RankedStory(**base)


@pytest.fixture
def repo(fresh_schema):
    r = StoryRepository.open(DbSettings(database_url=URL))
    yield r
    r.close()


def test_save_then_read_back_intact(repo):
    s = story(score=77, url=None, points=None)
    repo.save(s)
    assert repo.list_ranked() == [s]


def test_prompt_version_round_trips_and_is_overwritten(repo):
    repo.save(story("1", prompt_version="aaa111"))
    assert repo.list_ranked()[0].prompt_version == "aaa111"
    repo.save(story("1", prompt_version="bbb222"))
    assert [s.prompt_version for s in repo.list_ranked()] == ["bbb222"]


def test_prompt_version_is_optional_for_legacy_rows(repo):
    repo.save(story("1"))
    assert repo.list_ranked()[0].prompt_version is None


def test_double_save_keeps_one_row(repo):
    repo.save(story(score=70))
    repo.save(story(score=70))
    assert len(repo.list_ranked()) == 1


def test_same_external_id_in_two_sources(repo):
    repo.save(story("1", source="hackernews"))
    repo.save(story("1", source="lobsters"))
    assert len(repo.list_ranked()) == 2


def test_has_story(repo):
    assert not repo.has_story("hackernews", "1")
    repo.save(story("1"))
    assert repo.has_story("hackernews", "1")
    assert not repo.has_story("lobsters", "1")


def test_refresh_changes_only_metadata(repo):
    repo.save(story("1", score=66))
    repo.refresh("hackernews", "1", "New title", "https://new", 99, 7)
    (row,) = repo.list_ranked()
    assert (row.title, row.url, row.points, row.comments) == ("New title", "https://new", 99, 7)
    assert (row.score, row.reasoning, row.provider, row.model, row.scored_at) == (
        66, "because", "nvidia", "m", T0,
    )


def test_refresh_of_unknown_story_creates_nothing(repo):
    repo.refresh("hackernews", "nope", "t", None, None, None)
    assert repo.list_ranked() == []


def test_below_threshold_story_is_stored(repo):
    repo.save(story("1", score=10))
    assert [s.score for s in repo.list_ranked()] == [10]


def test_ordering_score_then_scored_at(repo):
    repo.save(story("a", score=80, minutes=0))
    repo.save(story("b", score=90, minutes=0))
    repo.save(story("c", score=80, minutes=5))
    assert [s.external_id for s in repo.list_ranked()] == ["b", "c", "a"]


def test_min_score_is_inclusive_and_limit_applies(repo):
    for i, score in enumerate([50, 51, 60, 70]):
        repo.save(story(str(i), score=score))
    assert [s.score for s in repo.list_ranked(min_score=50)] == [70, 60, 51, 50]
    assert [s.score for s in repo.list_ranked(limit=2, min_score=50)] == [70, 60]


def test_reads_from_configured_schema(repo):
    repo.save(story("1", score=94))
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("CREATE SCHEMA IF NOT EXISTS radar_test")
        conn.execute("DROP TABLE IF EXISTS radar_test.ranked_stories")
        conn.execute("CREATE TABLE radar_test.ranked_stories (LIKE public.ranked_stories INCLUDING ALL)")
        conn.execute("INSERT INTO radar_test.ranked_stories SELECT * FROM public.ranked_stories")
    with StoryRepository.open(DbSettings(database_url=URL, db_schema="radar_test")) as other:
        assert [s.score for s in other.list_ranked()] == [94]


def test_seed_is_rerunnable(repo):
    with psycopg.connect(URL, autocommit=True) as conn:
        for _ in range(2):
            conn.execute((API_SQL / "seed.sql").read_text())
    assert len(repo.list_ranked()) == 7


def _role_url(role: str) -> str:
    parts = psycopg.conninfo.conninfo_to_dict(URL)
    parts.update(user=role, password="pw")
    return psycopg.conninfo.make_conninfo(**parts)


@pytest.fixture
def roles(repo):
    """A SELECT-only role and a SELECT/INSERT/UPDATE role, dropped afterwards."""
    with psycopg.connect(URL, autocommit=True) as conn:
        for role, grants in (("radar_ro_test", "SELECT"), ("radar_rw_test", "SELECT, INSERT, UPDATE")):
            if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
                conn.execute(f"DROP OWNED BY {role}")
                conn.execute(f"DROP ROLE {role}")
            conn.execute(f"CREATE ROLE {role} LOGIN PASSWORD 'pw'")
            conn.execute(f"GRANT {grants} ON ranked_stories TO {role}")
    yield
    with psycopg.connect(URL, autocommit=True) as conn:
        for role in ("radar_ro_test", "radar_rw_test"):
            conn.execute(f"DROP OWNED BY {role}")
            conn.execute(f"DROP ROLE {role}")


def test_check_access_passes_for_a_writer_and_changes_nothing(repo, roles):
    repo.save(story("1", score=70))
    with StoryRepository.open(DbSettings(database_url=_role_url("radar_rw_test"))) as writer:
        writer.check_access()
    assert [s.score for s in repo.list_ranked()] == [70]


def test_check_access_fails_for_a_read_only_role(repo, roles):
    with StoryRepository.open(DbSettings(database_url=_role_url("radar_ro_test"))) as reader:
        assert reader.list_ranked() == []  # reading works
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            reader.check_access()


def test_rating_is_stored_with_the_story_values_and_replaced(repo):
    repo.save(story("1", score=85, prompt_version="abc"))
    assert repo.rate("hackernews", "1", "okay", "thin content")
    assert repo.rate("hackernews", "1", "bullseye", None)
    assert repo.list_ratings() == {("hackernews", "1"): Rating(rating="bullseye")}
    with psycopg.connect(URL) as conn:
        rows = conn.execute("SELECT score_at_rating, model, prompt_version FROM story_ratings").fetchall()
    assert rows == [(85, "m", "abc")]


def test_rating_an_unknown_story_writes_nothing(repo):
    assert not repo.rate("hackernews", "nope", "skip", None)
    assert repo.list_ratings() == {}


def test_skipped_stories_are_left_out_before_the_limit(repo):
    for i, score in enumerate([90, 80, 70]):
        repo.save(story(str(i), score=score))
    repo.rate("hackernews", "0", "skip", None)
    repo.rate("hackernews", "1", "okay", None)
    assert [s.score for s in repo.list_ranked(limit=2, min_score=50, include_skipped=False)] == [80, 70]
    assert [s.score for s in repo.list_ranked(limit=2)] == [90, 80]


def test_scanner_writes_leave_ratings_alone(repo):
    repo.save(story("1", score=60))
    repo.rate("hackernews", "1", "okay", None)
    repo.refresh("hackernews", "1", "New", None, 1, 1)
    repo.save(story("1", score=10))
    assert repo.list_ratings() == {("hackernews", "1"): Rating(rating="okay")}


def test_api_grants_allow_rating_but_not_changing_stories(repo):
    repo.save(story("1"))
    grants = (API_SQL / "role.sql").read_text().replace("radar.", "public.")
    with psycopg.connect(URL, autocommit=True) as conn:
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'radar_app'").fetchone():
            conn.execute("DROP OWNED BY radar_app")
            conn.execute("DROP ROLE radar_app")
        conn.execute("CREATE ROLE radar_app LOGIN PASSWORD 'pw'")
        for statement in grants.split(";"):
            lines = [x for x in statement.splitlines() if x.strip() and not x.startswith("--")]
            sql_text = " ".join(lines)
            if sql_text.endswith("TO radar_app") and "ON public." in sql_text:
                conn.execute(sql_text)
    try:
        with StoryRepository.open(DbSettings(database_url=_role_url("radar_app"))) as app:
            assert app.rate("hackernews", "1", "okay", None)
            assert app.rate("hackernews", "1", "skip", None)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                app.refresh("hackernews", "1", "x", None, None, None)
    finally:
        with psycopg.connect(URL, autocommit=True) as conn:
            conn.execute("DROP OWNED BY radar_app")
            conn.execute("DROP ROLE radar_app")
