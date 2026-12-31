from datetime import datetime
from typing import Self

import psycopg
from psycopg import sql
from pydantic import BaseModel

from radar_db.db import connect
from radar_db.settings import DbSettings

_COLUMNS = (
    "source, external_id, title, url, points, comments, "
    "score, reasoning, provider, model, prompt_version, scored_at"
)


class RankedStory(BaseModel):
    source: str
    external_id: str
    title: str
    url: str | None
    points: int | None
    comments: int | None
    score: int
    reasoning: str
    provider: str
    model: str
    prompt_version: str | None = None
    scored_at: datetime


RATINGS = ("bullseye", "okay", "skip")
REASONS = ("headline was enough", "not my topic", "thin content", "discussion was the good part")
DEFAULT_USER = "default"


class Rating(BaseModel):
    rating: str
    reason: str | None = None


class StoryRepository:
    """ranked_stories and story_ratings access over one connection.

    The connection is autocommit, so every call is its own short transaction
    (DSQL limits transaction time, and a scan can idle for minutes between
    model calls). `save` is a single statement, hence atomic."""

    def __init__(self, conn: psycopg.Connection, schema: str = "public") -> None:
        conn.autocommit = True
        self._conn = conn
        self._table = sql.Identifier(schema, "ranked_stories")
        self._ratings = sql.Identifier(schema, "story_ratings")

    @classmethod
    def open(cls, settings: DbSettings) -> Self:
        return cls(connect(settings), settings.schema_name)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def list_ranked(
        self, limit: int | None = None, min_score: int | None = None, include_skipped: bool = True
    ) -> list[RankedStory]:
        """Stories with score >= min_score (all when None), best first. With
        include_skipped=False, stories rated `skip` are left out before the limit."""
        query = sql.SQL("SELECT {cols} FROM {table} AS s").format(
            cols=sql.SQL(_COLUMNS), table=self._table
        )
        conditions: list[sql.Composable] = []
        params: list[int | str] = []
        if min_score is not None:
            conditions.append(sql.SQL("score >= %s"))
            params.append(min_score)
        if not include_skipped:
            conditions.append(
                sql.SQL(
                    "NOT EXISTS (SELECT 1 FROM {ratings} AS r WHERE r.user_id = %s "
                    "AND r.source = s.source AND r.external_id = s.external_id "
                    "AND r.rating = 'skip')"
                ).format(ratings=self._ratings)
            )
            params.append(DEFAULT_USER)
        if conditions:
            query += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conditions)
        query += sql.SQL(" ORDER BY score DESC, scored_at DESC")
        if limit is not None:
            query += sql.SQL(" LIMIT %s")
            params.append(limit)
        rows = self._conn.execute(query, params).fetchall()
        return [RankedStory.model_validate(row) for row in rows]

    def list_ratings(self) -> dict[tuple[str, str], Rating]:
        """Every rating, keyed by (source, external_id)."""
        rows = self._conn.execute(
            sql.SQL(
                "SELECT source, external_id, rating, reason FROM {ratings} WHERE user_id = %s"
            ).format(ratings=self._ratings),
            (DEFAULT_USER,),
        ).fetchall()
        return {(row["source"], row["external_id"]): Rating.model_validate(row) for row in rows}

    def rate(self, source: str, external_id: str, rating: str, reason: str | None) -> bool:
        """Set the rating of a stored story, replacing any earlier one. The score,
        model and prompt version are copied from the story row in the same
        statement. Returns False, writing nothing, when the story is not stored."""
        cursor = self._conn.execute(
            sql.SQL(
                "INSERT INTO {ratings} (user_id, source, external_id, rating, reason, "
                "score_at_rating, model, prompt_version, rated_at) "
                "SELECT %s::text, source, external_id, %s::text, %s::text, score, model, "
                "prompt_version, now() FROM {table} WHERE source = %s AND external_id = %s "
                "ON CONFLICT (user_id, source, external_id) DO UPDATE SET "
                "rating = EXCLUDED.rating, reason = EXCLUDED.reason, "
                "score_at_rating = EXCLUDED.score_at_rating, model = EXCLUDED.model, "
                "prompt_version = EXCLUDED.prompt_version, rated_at = EXCLUDED.rated_at"
            ).format(ratings=self._ratings, table=self._table),
            (DEFAULT_USER, rating, reason, source, external_id),
        )
        return cursor.rowcount == 1

    def check_access(self) -> None:
        """Raise a psycopg error unless the connected role can read, insert into and
        update the table. Changes no data: the INSERT and UPDATE match no row, but
        Postgres still checks the privileges when they execute."""
        for statement in (
            "SELECT 1 FROM {table} LIMIT 1",
            "INSERT INTO {table} SELECT * FROM {table} WHERE false",
            "UPDATE {table} SET title = title WHERE false",
        ):
            self._conn.execute(sql.SQL(statement).format(table=self._table))

    def has_story(self, source: str, external_id: str) -> bool:
        row = self._conn.execute(
            sql.SQL("SELECT 1 FROM {table} WHERE source = %s AND external_id = %s").format(
                table=self._table
            ),
            (source, external_id),
        ).fetchone()
        return row is not None

    def save(self, story: RankedStory) -> None:
        """Insert the row, or overwrite the existing row for the same key."""
        self._conn.execute(
            sql.SQL(
                "INSERT INTO {table} ({cols}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (source, external_id) DO UPDATE SET "
                "title = EXCLUDED.title, url = EXCLUDED.url, points = EXCLUDED.points, "
                "comments = EXCLUDED.comments, score = EXCLUDED.score, "
                "reasoning = EXCLUDED.reasoning, provider = EXCLUDED.provider, "
                "model = EXCLUDED.model, prompt_version = EXCLUDED.prompt_version, "
                "scored_at = EXCLUDED.scored_at"
            ).format(table=self._table, cols=sql.SQL(_COLUMNS)),
            (
                story.source, story.external_id, story.title, story.url, story.points,
                story.comments, story.score, story.reasoning, story.provider,
                story.model, story.prompt_version, story.scored_at,
            ),
        )

    def refresh(
        self,
        source: str,
        external_id: str,
        title: str,
        url: str | None,
        points: int | None,
        comments: int | None,
    ) -> None:
        """Update only the mutable source metadata; score fields are untouched."""
        self._conn.execute(
            sql.SQL(
                "UPDATE {table} SET title = %s, url = %s, points = %s, comments = %s "
                "WHERE source = %s AND external_id = %s"
            ).format(table=self._table),
            (title, url, points, comments, source, external_id),
        )
