import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from pydantic import BaseModel

from radar.models import RelevanceScore, ScoredStory, Story

DEFAULT_USERNAME = "default"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id         INTEGER PRIMARY KEY,
    username   TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stories (
    id            INTEGER PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    source        TEXT NOT NULL,
    external_id   TEXT NOT NULL,
    title         TEXT NOT NULL,
    url           TEXT,
    points        INTEGER,
    comments      INTEGER,
    first_seen_at TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    UNIQUE (user_id, source, external_id)
);

CREATE TABLE IF NOT EXISTS evaluations (
    id         INTEGER PRIMARY KEY,
    story_id   INTEGER NOT NULL UNIQUE REFERENCES stories(id),
    score      INTEGER NOT NULL CHECK (score >= 0 AND score <= 100),
    reasoning  TEXT NOT NULL,
    provider   TEXT NOT NULL,
    model      TEXT NOT NULL,
    scored_at  TEXT NOT NULL
);
"""


class FeedRow(BaseModel):
    scored: ScoredStory
    scored_at: str


def _now() -> str:
    return datetime.now(UTC).isoformat()


def has_usable_external_id(story: Story) -> bool:
    return bool(story.external_id and story.external_id.strip())


class Store:
    def __init__(self, conn: sqlite3.Connection, user_id: int) -> None:
        self._conn = conn
        self._user_id = user_id

    @classmethod
    def open(cls, path: Path) -> Self:
        """Open (creating if missing) the database. A corrupt file raises
        sqlite3.DatabaseError and is never recreated."""
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript(SCHEMA)
            with conn:
                conn.execute(
                    "INSERT INTO users (username, created_at) "
                    "SELECT ?, ? WHERE NOT EXISTS (SELECT 1 FROM users)",
                    (DEFAULT_USERNAME, _now()),
                )
            row = conn.execute(
                "SELECT id FROM users WHERE username = ?", (DEFAULT_USERNAME,)
            ).fetchone()
        except Exception:
            conn.close()
            raise
        return cls(conn, row[0])

    def close(self) -> None:
        self._conn.close()

    def _story_id(self, story: Story) -> int | None:
        row = self._conn.execute(
            "SELECT id FROM stories WHERE user_id = ? AND source = ? AND external_id = ?",
            (self._user_id, story.source, story.external_id),
        ).fetchone()
        return row[0] if row else None

    def has_evaluation(self, story: Story) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM evaluations e JOIN stories s ON s.id = e.story_id "
            "WHERE s.user_id = ? AND s.source = ? AND s.external_id = ?",
            (self._user_id, story.source, story.external_id),
        ).fetchone()
        return row is not None

    def refresh_story(self, story: Story) -> None:
        _require_external_id(story)
        with self._conn:
            self._update_story(story)

    def save(self, scored: ScoredStory) -> None:
        """Upsert the story and insert its evaluation in one transaction."""
        story = scored.story
        _require_external_id(story)
        with self._conn:
            story_id = self._update_story(story)
            if story_id is None:
                now = _now()
                story_id = self._conn.execute(
                    "INSERT INTO stories (user_id, source, external_id, title, url, "
                    "points, comments, first_seen_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (self._user_id, story.source, story.external_id, story.title,
                     story.url, story.points, story.comments, now, now),
                ).lastrowid
            self._conn.execute(
                "INSERT INTO evaluations (story_id, score, reasoning, provider, model, scored_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (story_id, scored.score.score, scored.score.reasoning,
                 scored.provider, scored.model, _now()),
            )

    def _update_story(self, story: Story) -> int | None:
        """Refresh mutable fields of an existing story; return its id or None."""
        story_id = self._story_id(story)
        if story_id is not None:
            self._conn.execute(
                "UPDATE stories SET title = ?, url = ?, points = ?, comments = ?, "
                "updated_at = ? WHERE id = ?",
                (story.title, story.url, story.points, story.comments, _now(), story_id),
            )
        return story_id

    def list_feed(self, threshold: int) -> list[FeedRow]:
        rows = self._conn.execute(
            "SELECT s.source, s.external_id, s.title, s.url, s.points, s.comments, "
            "e.score, e.reasoning, e.provider, e.model, e.scored_at "
            "FROM evaluations e JOIN stories s ON s.id = e.story_id "
            "WHERE s.user_id = ? AND e.score > ? "
            "ORDER BY e.score DESC, e.scored_at DESC",
            (self._user_id, threshold),
        ).fetchall()
        return [
            FeedRow(
                scored=ScoredStory(
                    story=Story(
                        source=r[0], external_id=r[1], title=r[2], url=r[3],
                        points=r[4], comments=r[5],
                    ),
                    # is_useful is not stored; the threshold is the source of truth.
                    score=RelevanceScore(score=r[6], is_useful=True, reasoning=r[7]),
                    provider=r[8],
                    model=r[9],
                ),
                scored_at=r[10],
            )
            for r in rows
        ]


def _require_external_id(story: Story) -> None:
    if not has_usable_external_id(story):
        raise ValueError("story has a missing or blank external_id; refusing to store it")
