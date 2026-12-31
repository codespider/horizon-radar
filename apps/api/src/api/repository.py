from typing import Protocol

from api.settings import Settings
from radar_db import RankedStory, Rating, StoryRepository

__all__ = ["FeedRepository", "PostgresFeedRepository", "RankedStory", "Rating"]


class FeedRepository(Protocol):
    def list_ranked(
        self, limit: int, min_score: int, include_skipped: bool = True
    ) -> list[RankedStory]: ...

    def list_ratings(self) -> dict[tuple[str, str], Rating]: ...

    def rate(self, source: str, external_id: str, rating: str, reason: str | None) -> bool: ...


class PostgresFeedRepository:
    """One connection per call: simple, and avoids stale DSQL tokens/connections."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def list_ranked(
        self, limit: int, min_score: int, include_skipped: bool = True
    ) -> list[RankedStory]:
        with StoryRepository.open(self._settings) as repo:
            return repo.list_ranked(limit=limit, min_score=min_score, include_skipped=include_skipped)

    def list_ratings(self) -> dict[tuple[str, str], Rating]:
        with StoryRepository.open(self._settings) as repo:
            return repo.list_ratings()

    def rate(self, source: str, external_id: str, rating: str, reason: str | None) -> bool:
        with StoryRepository.open(self._settings) as repo:
            return repo.rate(source, external_id, rating, reason)
