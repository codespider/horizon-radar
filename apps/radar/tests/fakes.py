from radar_db import RankedStory


class FakeStoryRepository:
    """In-memory stand-in for radar_db.StoryRepository with the same semantics."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], RankedStory] = {}

    def close(self) -> None:
        pass

    check_error: Exception | None = None

    def check_access(self) -> None:
        if self.check_error:
            raise self.check_error

    def has_story(self, source: str, external_id: str) -> bool:
        return (source, external_id) in self.rows

    def save(self, story: RankedStory) -> None:
        self.rows[(story.source, story.external_id)] = story

    def refresh(self, source, external_id, title, url, points, comments) -> None:
        row = self.rows.get((source, external_id))
        if row is not None:
            self.rows[(source, external_id)] = row.model_copy(
                update={"title": title, "url": url, "points": points, "comments": comments}
            )

    def list_ranked(self, limit=None, min_score=None) -> list[RankedStory]:
        rows = [r for r in self.rows.values() if min_score is None or r.score >= min_score]
        rows.sort(key=lambda r: (r.score, r.scored_at), reverse=True)
        return rows[:limit]
