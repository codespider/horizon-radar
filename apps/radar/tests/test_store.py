import sqlite3

import pytest

from radar.models import RelevanceScore, ScoredStory, Story
from radar.store import Store


def _scored(external_id="1", score=90, points=10, title="T", source="hackernews") -> ScoredStory:
    return ScoredStory(
        story=Story(source=source, external_id=external_id, title=title,
                    url=f"https://{external_id}.example.com", points=points, comments=2),
        score=RelevanceScore(score=score, is_useful=score > 50, reasoning="because"),
        provider="openrouter",
        model="free/model-a:free",
    )


@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "data" / "radar.sqlite")
    yield s
    s.close()


def _count(store, table):
    return store._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_open_is_idempotent_and_seeds_one_default_user(tmp_path):
    path = tmp_path / "radar.sqlite"
    Store.open(path).close()
    s = Store.open(path)
    try:
        rows = s._conn.execute("SELECT username FROM users").fetchall()
        assert rows == [("default",)]
        tables = {r[0] for r in s._conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"users", "stories", "evaluations"} <= tables
    finally:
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


def test_has_evaluation(store):
    scored = _scored()
    assert not store.has_evaluation(scored.story)
    store.save(scored)
    assert store.has_evaluation(scored.story)


def test_refresh_updates_fields_without_second_row_or_evaluation(store):
    store.save(_scored(points=10, title="old"))
    store.refresh_story(_scored(points=99, title="new").story)
    assert _count(store, "stories") == 1
    assert _count(store, "evaluations") == 1
    (row,) = store.list_feed(threshold=0)
    assert row.scored.story.points == 99
    assert row.scored.story.title == "new"
    assert row.scored.score.score == 90


def test_saving_same_key_again_does_not_add_second_evaluation(store):
    store.save(_scored(points=1))
    with pytest.raises(sqlite3.IntegrityError):
        store.save(_scored(points=2))
    assert _count(store, "stories") == 1
    assert _count(store, "evaluations") == 1


def test_save_reuses_story_row_that_has_no_evaluation(store):
    story = _scored().story
    with store._conn:
        store._conn.execute(
            "INSERT INTO stories (user_id, source, external_id, title, first_seen_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'x', 'x')",
            (store._user_id, story.source, story.external_id, "stale"),
        )
    store.save(_scored(title="fresh"))
    assert _count(store, "stories") == 1
    (row,) = store.list_feed(threshold=0)
    assert row.scored.story.title == "fresh"


@pytest.mark.parametrize("bad_id", ["", "   "])
def test_blank_external_id_rejected(store, bad_id):
    with pytest.raises(ValueError):
        store.save(_scored(external_id=bad_id))
    with pytest.raises(ValueError):
        store.refresh_story(_scored(external_id=bad_id).story)
    assert _count(store, "stories") == 0


def test_failed_evaluation_insert_leaves_no_story(store):
    bad = _scored()
    bad.score = RelevanceScore.model_construct(score=500, is_useful=True, reasoning="x")
    with pytest.raises(sqlite3.IntegrityError):
        store.save(bad)
    assert _count(store, "stories") == 0
    assert _count(store, "evaluations") == 0


def test_feed_threshold_is_strict_and_reversible_and_ordered(store):
    store.save(_scored("a", score=80))
    store.save(_scored("b", score=95))
    store.save(_scored("c", score=60))
    assert [r.scored.story.external_id for r in store.list_feed(80)] == ["b"]
    assert [r.scored.story.external_id for r in store.list_feed(50)] == ["b", "a", "c"]


def test_same_external_id_in_different_sources_are_distinct(store):
    store.save(_scored("1", source="hackernews"))
    store.save(_scored("1", source="lobsters"))
    assert _count(store, "stories") == 2


def test_corrupt_file_raises_and_is_untouched(tmp_path):
    path = tmp_path / "radar.sqlite"
    path.write_bytes(b"this is not a sqlite database" * 100)
    before = path.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        Store.open(path)
    assert path.read_bytes() == before
