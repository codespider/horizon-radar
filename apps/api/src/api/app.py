import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from api.page import CONTENT_SECURITY_POLICY, STATIC_DIR, render_page
from api.repository import FeedRepository, PostgresFeedRepository, RankedStory
from api.settings import get_settings
from radar_db import ConfigError, check_configured

logger = logging.getLogger("api")



@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Fail fast on a missing database config (cold start / server start), but do
    # not connect: DSQL tokens are short-lived, so each request connects itself.
    check_configured(get_settings())
    yield


app = FastAPI(title="radar api", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def get_repository() -> FeedRepository:
    return PostgresFeedRepository(get_settings())


Repo = Annotated[FeedRepository, Depends(get_repository)]
Limit = Annotated[int, Query(ge=1, le=200)]
MinScore = Annotated[int | None, Query(ge=0, le=100)]


def _load(repo: FeedRepository, limit: int, min_score: int | None) -> list[RankedStory]:
    if min_score is None:
        min_score = get_settings().score_threshold
    try:
        return repo.list_ranked(limit, min_score)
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


@app.get("/", response_class=HTMLResponse)
def ranked_page(repo: Repo, limit: Limit = 50, min_score: MinScore = None) -> HTMLResponse:
    stories = _load(repo, limit, min_score)
    return HTMLResponse(
        render_page(stories, datetime.now(UTC)),
        headers={
            "Content-Security-Policy": CONTENT_SECURITY_POLICY,
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get("/text", response_class=PlainTextResponse)
def ranked_text(repo: Repo, limit: Limit = 50, min_score: MinScore = None) -> str:
    return render_text(_load(repo, limit, min_score))


@app.get("/feed")
def ranked_json(repo: Repo, limit: Limit = 50, min_score: MinScore = None) -> list[RankedStory]:
    return _load(repo, limit, min_score)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
