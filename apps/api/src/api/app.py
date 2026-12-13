import logging
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import PlainTextResponse

from api.db import ConfigError
from api.repository import FeedRepository, PostgresFeedRepository, RankedStory
from api.settings import get_settings

logger = logging.getLogger("api")

app = FastAPI(title="radar api")


def get_repository() -> FeedRepository:
    return PostgresFeedRepository(get_settings())


Repo = Annotated[FeedRepository, Depends(get_repository)]
Limit = Annotated[int, Query(ge=1, le=200)]


def _load(repo: FeedRepository, limit: int) -> list[RankedStory]:
    try:
        return repo.list_ranked(limit)
    except (psycopg.Error, ConfigError, OSError) as exc:
        # The detail goes to the private logs only (never the response). The
        # DSQL token is a connect password and is not part of driver errors.
        logger.error("feed query failed: %s: %s", type(exc).__name__, exc)
        raise HTTPException(status_code=503, detail="Feed temporarily unavailable") from None


def render_text(stories: list[RankedStory]) -> str:
    if not stories:
        return "No stories yet.\n"
    lines = [f"Ranked stories ({len(stories)})", ""]
    for rank, s in enumerate(stories, start=1):
        lines.append(f"{rank}. [{s.score}] {s.title}")
        lines.append(f"   {s.url or '-'}")
        lines.append(
            f"   {s.source} | points {s.points if s.points is not None else '-'}"
            f" | comments {s.comments if s.comments is not None else '-'}"
            f" | {s.provider}:{s.model} | {s.scored_at.isoformat()}"
        )
        lines.append("")
    return "\n".join(lines)


@app.get("/", response_class=PlainTextResponse)
def ranked_text(repo: Repo, limit: Limit = 50) -> str:
    return render_text(_load(repo, limit))


@app.get("/feed")
def ranked_json(repo: Repo, limit: Limit = 50) -> list[RankedStory]:
    return _load(repo, limit)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
