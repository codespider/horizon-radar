from typing import Protocol

from api.settings import Settings
from radar_db import RankedStory, StoryRepository

__all__ = ["FeedRepository", "PostgresFeedRepository", "RankedStory"]


class FeedRepository(Protocol):
    def list_ranked(self, limit: int, min_score: int) -> list[RankedStory]: ...


class PostgresFeedRepository:
    """One connection per call: simple, and avoids stale DSQL tokens/connections."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def list_ranked(self, limit: int, min_score: int) -> list[RankedStory]:
        with StoryRepository.open(self._settings) as repo:
            return repo.list_ranked(limit=limit, min_score=min_score)
