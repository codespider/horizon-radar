from datetime import datetime
from typing import Protocol

from psycopg import sql
from pydantic import BaseModel

from api.db import connect
from api.settings import Settings

_QUERY = sql.SQL(
    """
SELECT source, external_id, title, url, points, comments,
       score, reasoning, provider, model, scored_at
FROM {table}
ORDER BY score DESC, scored_at DESC
LIMIT %s
"""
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
    scored_at: datetime


class FeedRepository(Protocol):
    def list_ranked(self, limit: int) -> list[RankedStory]: ...


class PostgresFeedRepository:
    """One connection per call: simple, and avoids stale DSQL tokens/connections."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def list_ranked(self, limit: int) -> list[RankedStory]:
        table = sql.Identifier(self._settings.db_schema, "ranked_stories")
        with connect(self._settings) as conn:
            rows = conn.execute(_QUERY.format(table=table), (limit,)).fetchall()
        return [RankedStory.model_validate(row) for row in rows]
