"""Server-rendered HTML for the ranked feed.

Templates live in `api/templates/` and are rendered with Jinja2 autoescaping on, so
every `{{ value }}` that comes from a source or a model is escaped by default. The
helpers below are registered as template filters; links are only made for http(s)
URLs, so a hostile title or URL cannot add markup or script. `now` is passed in so
relative ages are deterministic in tests.
"""

import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from jinja2 import Environment, FileSystemLoader

from api.repository import RankedStory

HN_ITEM_URL = "https://news.ycombinator.com/item?id="

# No scripts, fonts, images or other hosts; the stylesheets are served from this origin.
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; style-src 'self'; base-uri 'none'; form-action 'none'"
)

TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"


def safe_url(url: str | None) -> str | None:
    """The URL if it is an absolute http(s) URL, else None (never javascript:, data:, ...)."""
    if not url:
        return None
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme in ("http", "https") and parts.netloc:
        return url.strip()
    return None


def domain(url: str | None) -> str | None:
    link = safe_url(url)
    if link is None:
        return None
    host = urlsplit(link).hostname or ""
    return host.removeprefix("www.") or None


def discussion_url(story: RankedStory) -> str | None:
    """HN discussion link, built only from a plain numeric id of a hackernews story."""
    if story.source == "hackernews" and re.fullmatch(r"[0-9]+", story.external_id, re.ASCII):
        return HN_ITEM_URL + story.external_id
    return None


def badge_class(score: int) -> str:
    if score >= 80:
        return "hi"
    if score >= 65:
        return "mid"
    return "lo"


def age(scored_at: datetime, now: datetime) -> str:
    seconds = int((now - scored_at).total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


_env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=True,
    trim_blocks=True,
    lstrip_blocks=True,
)
_env.filters.update(
    safe_url=safe_url,
    domain=domain,
    discussion_url=discussion_url,
    badge_class=badge_class,
    age=age,
)


def render_page(stories: list[RankedStory], now: datetime) -> str:
    return _env.get_template("feed.html").render(stories=stories, now=now)
