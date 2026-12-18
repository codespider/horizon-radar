from datetime import UTC, datetime
from typing import Self

from pydantic import BaseModel

from radar.models import RelevanceScore, ScoredStory, Story
from radar_db import DbSettings, RankedStory, StoryRepository


class FeedRow(BaseModel):
    scored: ScoredStory
    scored_at: datetime


def has_usable_external_id(story: Story) -> bool:
    return bool(story.external_id and story.external_id.strip())


class Store:
    """The scanner's view of the shared ranked_stories table (Postgres / DSQL)."""

    def __init__(self, repo: StoryRepository) -> None:
        self._repo = repo

    @classmethod
    def open(cls, settings: DbSettings) -> Self:
        """Connect using the shared DB settings. Raises radar_db.ConfigError when
        nothing is configured and psycopg.Error when the database is unreachable."""
        return cls(StoryRepository.open(settings))

    def close(self) -> None:
        self._repo.close()

    def check_access(self) -> None:
        """Raise psycopg.Error unless the role can read, insert and update. No data changes."""
        self._repo.check_access()

    def has_evaluation(self, story: Story) -> bool:
        return self._repo.has_story(story.source, story.external_id)

    def refresh_story(self, story: Story) -> None:
        _require_external_id(story)
        self._repo.refresh(
            story.source, story.external_id, story.title, story.url, story.points, story.comments
        )

    def save(self, scored: ScoredStory, prompt_version: str | None = None) -> None:
        """Write the story and its evaluation as one row (single statement)."""
        story = scored.story
        _require_external_id(story)
        self._repo.save(
            RankedStory(
                source=story.source,
                external_id=story.external_id,
                title=story.title,
                url=story.url,
                points=story.points,
                comments=story.comments,
                score=scored.score.score,
                reasoning=scored.score.reasoning,
                provider=scored.provider,
                model=scored.model,
                prompt_version=prompt_version,
                scored_at=datetime.now(UTC),
            )
        )

    def list_feed(self, threshold: int) -> list[FeedRow]:
        return [
            FeedRow(
                scored=ScoredStory(
                    story=Story(
                        source=r.source, external_id=r.external_id, title=r.title, url=r.url,
                        points=r.points, comments=r.comments,
                    ),
                    # is_useful is not stored; the threshold is the source of truth.
                    score=RelevanceScore(score=r.score, is_useful=True, reasoning=r.reasoning),
                    provider=r.provider,
                    model=r.model,
                ),
                scored_at=r.scored_at,
            )
            for r in self._repo.list_ranked(min_score=threshold)
        ]


def _require_external_id(story: Story) -> None:
    if not has_usable_external_id(story):
        raise ValueError("story has a missing or blank external_id; refusing to store it")
