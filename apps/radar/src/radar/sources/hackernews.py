import logging
from typing import Literal
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree

import httpx

from radar.models import Story

logger = logging.getLogger(__name__)

ALGOLIA_BASE_URL = "https://hn.algolia.com/api/v1"
# RSS is a fixed, well-known fallback host, not a configurable API base —
# unlike Algolia it has no separate "base_url" in the source config.
RSS_URL = "https://news.ycombinator.com/rss"


class HackerNewsSource:
    name = "hackernews"

    def __init__(
        self,
        client: httpx.Client,
        backend: Literal["algolia", "rss"] = "algolia",
        base_url: str = ALGOLIA_BASE_URL,
    ):
        self._client = client
        self._backend = backend
        self._base_url = base_url

    def fetch(self, limit: int) -> list[Story]:
        if self._backend == "rss":
            return self._fetch_rss(limit)
        try:
            return self._fetch_algolia(limit)
        except httpx.HTTPError:
            logger.warning("Algolia HN API unavailable, falling back to RSS")
            return self._fetch_rss(limit)

    def _fetch_algolia(self, limit: int) -> list[Story]:
        resp = self._client.get(
            f"{self._base_url}/search",
            params={"tags": "front_page", "hitsPerPage": limit},
        )
        resp.raise_for_status()
        hits = resp.json().get("hits", [])
        stories = []
        for hit in hits[:limit]:
            object_id = hit["objectID"]
            stories.append(
                Story(
                    source=self.name,
                    external_id=object_id,
                    title=hit["title"],
                    url=hit.get("url") or f"https://news.ycombinator.com/item?id={object_id}",
                    points=hit.get("points"),
                    comments=hit.get("num_comments"),
                )
            )
        return stories

    def _fetch_rss(self, limit: int) -> list[Story]:
        resp = self._client.get(RSS_URL)
        resp.raise_for_status()
        root = ElementTree.fromstring(resp.text)
        stories = []
        for item in root.iter("item"):
            if len(stories) >= limit:
                break
            title = item.findtext("title", default="")
            link = item.findtext("link", default="")
            comments_url = item.findtext("comments", default="")
            object_id = _extract_item_id(comments_url) or _extract_item_id(link)
            if object_id is None:
                continue
            stories.append(
                Story(
                    source=self.name,
                    external_id=object_id,
                    title=title,
                    url=link or None,
                )
            )
        return stories


def _extract_item_id(url: str) -> str | None:
    if not url:
        return None
    query = parse_qs(urlparse(url).query)
    values = query.get("id")
    return values[0] if values else None
