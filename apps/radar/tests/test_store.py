"""Store tests run against an in-memory repository always, and against a real
Postgres too when TEST_DATABASE_URL is set (after `just db-up db-schema`)."""

import os
from pathlib import Path

import psycopg
import pytest
from fakes import FakeStoryRepository

from radar.models import RelevanceScore, ScoredStory, Story
from radar.store import Store
from radar_db import DbSettings, StoryRepository

URL = os.environ.get("TEST_DATABASE_URL")
SCHEMA = Path(__file__).parents[3] / "libs" / "db" / "sql" / "schema.sql"


def _scored(external_id="1", score=90, points=10, title="T", source="hackernews") -> ScoredStory:
    return ScoredStory(
        story=Story(source=source, external_id=external_id, title=title,
                    url=f"https://{external_id}.example.com", points=points, comments=2),
        score=RelevanceScore(score=score, is_useful=score >= 50, reasoning="because"),
        provider="openrouter",
        model="free/model-a:free",
    )


@pytest.fixture(
    params=["memory", pytest.param("postgres", marks=pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set"))]
)
def store(request):
    if request.param == "memory":
        s = Store(FakeStoryRepository())
    else:
        with psycopg.connect(URL, autocommit=True) as conn:
            conn.execute("DROP TABLE IF EXISTS ranked_stories")
            conn.execute(SCHEMA.read_text())
        s = Store(StoryRepository.open(DbSettings(database_url=URL)))
    yield s
    s.close()


def test_save_then_read_back_all_fields(store):
    store.save(_scored(score=77))
    (row,) = store.list_feed(threshold=0)
    assert row.scored.story.external_id == "1"
    assert row.scored.story.title == "T"
    assert row.scored.score.score == 77
    assert row.scored.score.reasoning == "because"
    assert (row.scored.provider, row.scored.model) == ("openrouter", "free/model-a:free")
    assert row.scored_at


def test_below_threshold_story_is_stored_and_filtered_on_read(store):
    store.save(_scored("low", score=40))
    assert store.has_evaluation(_scored("low").story)
    assert store.list_feed(threshold=80) == []
    assert [r.scored.score.score for r in store.list_feed(threshold=30)] == [40]


def test_save_records_prompt_version(store):
    store.save(_scored("1"), prompt_version="abc123")
    store.save(_scored("2"))
    versions = {r.external_id: r.prompt_version for r in store._repo.list_ranked()}
    assert versions == {"1": "abc123", "2": None}


def test_has_evaluation(store):
    scored = _scored()
    assert not store.has_evaluation(scored.story)
    store.save(scored)
    assert store.has_evaluation(scored.story)


def test_same_external_id_other_source_is_a_different_story(store):
    store.save(_scored("1", source="hackernews"))
    assert not store.has_evaluation(_scored("1", source="lobsters").story)


def test_saving_twice_keeps_one_row(store):
    store.save(_scored(score=70))
    store.save(_scored(score=70))
    assert len(store.list_feed(threshold=0)) == 1


def test_refresh_updates_metadata_and_leaves_score_untouched(store):
    store.save(_scored(score=77, title="Old", points=1))
    store.refresh_story(_scored(title="Renamed", points=500).story)
    (row,) = store.list_feed(threshold=0)
    assert row.scored.story.title == "Renamed" and row.scored.story.points == 500
    assert row.scored.score.score == 77
    assert (row.scored.provider, row.scored.model) == ("openrouter", "free/model-a:free")


def test_threshold_is_inclusive_and_ordering_is_score_desc(store):
    for i, score in enumerate([80, 90, 85]):
        store.save(_scored(str(i), score=score))
    assert [r.scored.score.score for r in store.list_feed(threshold=80)] == [90, 85, 80]


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_external_id_is_rejected(store, blank):
    with pytest.raises(ValueError):
        store.save(_scored(external_id=blank))
    with pytest.raises(ValueError):
        store.refresh_story(_scored(external_id=blank).story)
    assert store.list_feed(threshold=0) == []
