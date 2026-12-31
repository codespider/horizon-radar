import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from api.page import CONTENT_SECURITY_POLICY, STATIC_DIR, render_page, story_anchor
from api.repository import FeedRepository, PostgresFeedRepository, RankedStory
from api.settings import get_settings
from radar_db import RATINGS, REASONS, ConfigError, check_configured, is_dsql_url

logger = logging.getLogger("api")

MAX_FORM_BYTES = 4096


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    # Fail fast on a missing database config (cold start / server start), but do
    # not connect: DSQL tokens are short-lived, so each request connects itself.
    settings = get_settings()
    check_configured(settings)
    if settings.database_url and is_dsql_url(settings.database_url):
        # Host only, never the URL. Visible when run locally so a production target is never a surprise.
        logger.warning("Using Aurora DSQL at %s, schema %s", urlsplit(settings.database_url).hostname, settings.schema_name)
    yield


app = FastAPI(title="radar api", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def get_repository() -> FeedRepository:
    return PostgresFeedRepository(get_settings())


Repo = Annotated[FeedRepository, Depends(get_repository)]
Limit = Annotated[int, Query(ge=1, le=200)]
MinScore = Annotated[int | None, Query(ge=0, le=100)]
Show = Literal["all"] | None


def _unavailable(exc: Exception, operation: str) -> HTTPException:
    # The detail goes to the private logs only (never the response). The
    # DSQL token is a connect password and is not part of driver errors.
    # exc_info adds the traceback, which shows whether connecting or the query failed.
    logger.error("database request failed in %s: %s: %s", operation, type(exc).__name__, exc, exc_info=exc)
    return HTTPException(status_code=503, detail="Feed temporarily unavailable")


def _load(
    repo: FeedRepository, limit: int, min_score: int | None, include_skipped: bool = True
) -> list[RankedStory]:
    if min_score is None:
        min_score = get_settings().score_threshold
    try:
        return repo.list_ranked(limit, min_score, include_skipped)
    except (psycopg.Error, ConfigError, OSError) as exc:
        raise _unavailable(exc, "list_ranked") from None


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
def ranked_page(
    repo: Repo, limit: Limit = 50, min_score: MinScore = None, show: Show = None
) -> HTMLResponse:
    stories = _load(repo, limit, min_score, include_skipped=show == "all")
    try:
        ratings = repo.list_ratings()
    except (psycopg.Error, ConfigError, OSError) as exc:
        raise _unavailable(exc, "list_ratings") from None
    return HTMLResponse(
        render_page(
            stories,
            datetime.now(UTC),
            ratings,
            query=_page_query(limit, min_score, show),
            show_all=show == "all",
        ),
        headers={
            "Content-Security-Policy": CONTENT_SECURITY_POLICY,
            "X-Content-Type-Options": "nosniff",
            # Ratings change the page, so neither the browser nor the CDN may reuse it.
            "Cache-Control": "no-store",
        },
    )


def _page_query(limit: int, min_score: int | None, show: Show) -> str:
    """The page's own non-default parameters, so rating a story returns to the same view."""
    params: dict[str, int | str] = {}
    if limit != 50:
        params["limit"] = limit
    if min_score is not None:
        params["min_score"] = min_score
    if show:
        params["show"] = show
    return urlencode(params)


async def _form(request: Request) -> dict[str, str]:
    """A urlencoded form body, parsed with the stdlib (no multipart dependency)."""
    body = await request.body()
    if len(body) > MAX_FORM_BYTES:
        raise HTTPException(status_code=413, detail="Form too large")
    return dict(parse_qsl(body.decode("utf-8", errors="replace")))


@app.post("/rate")
def rate_story(
    repo: Repo,
    form: Annotated[dict[str, str], Depends(_form)],
    limit: Limit = 50,
    min_score: MinScore = None,
    show: Show = None,
) -> RedirectResponse:
    source = form.get("source", "")
    external_id = form.get("external_id", "")
    rating = form.get("rating", "")
    reason = form.get("reason") or None
    if not source or not external_id or rating not in RATINGS or reason not in (None, *REASONS):
        raise HTTPException(status_code=422, detail="Invalid rating")
    if rating == "bullseye":
        reason = None
    try:
        found = repo.rate(source, external_id, rating, reason)
    except (psycopg.Error, ConfigError, OSError) as exc:
        raise _unavailable(exc, "rate") from None
    if not found:
        raise HTTPException(status_code=404, detail="Unknown story")

    # Return to the rated story, or to the one after it when this one is now hidden.
    anchor = story_anchor(source, external_id)
    if rating == "skip" and show != "all":
        anchor = form.get("next", "")
    query = _page_query(limit, min_score, show)
    url = "/" + (f"?{query}" if query else "")
    if re.fullmatch(r"story-[A-Za-z0-9_-]+", anchor):
        url += f"#{anchor}"
    return RedirectResponse(url, status_code=303)


@app.get("/text", response_class=PlainTextResponse)
def ranked_text(repo: Repo, limit: Limit = 50, min_score: MinScore = None) -> str:
    return render_text(_load(repo, limit, min_score))


@app.get("/feed")
def ranked_json(repo: Repo, limit: Limit = 50, min_score: MinScore = None) -> list[RankedStory]:
    return _load(repo, limit, min_score)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
