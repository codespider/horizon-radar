from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient

import api.app as app_module
from api.app import app, get_repository
from api.repository import RankedStory
from api.settings import Settings
from radar_db import ConfigError


def _story(score: int, n: int = 0, url: str | None = "https://example.com/x") -> RankedStory:
    return RankedStory(
        source="hackernews", external_id=f"id-{score}-{n}", title=f"Story {score}",
        url=url, points=10, comments=None, score=score, reasoning="r",
        provider="nvidia", model="m", scored_at=datetime(2026, 12, 13, 8, n, tzinfo=UTC),
    )


class FakeRepo:
    def __init__(self, stories: list[RankedStory], error: Exception | None = None) -> None:
        self.stories = stories
        self.error = error
        self.limits: list[int] = []
        self.min_scores: list[int] = []

    def list_ranked(self, limit: int, min_score: int) -> list[RankedStory]:
        self.limits.append(limit)
        self.min_scores.append(min_score)
        if self.error:
            raise self.error
        kept = [s for s in self.stories if s.score >= min_score]
        ranked = sorted(kept, key=lambda s: (s.score, s.scored_at), reverse=True)
        return ranked[:limit]


@pytest.fixture
def client_with(monkeypatch):
    def make(repo: FakeRepo, threshold: int = 0) -> TestClient:
        monkeypatch.setattr(app_module, "get_settings", lambda: Settings(score_threshold=threshold))
        app.dependency_overrides[get_repository] = lambda: repo
        return TestClient(app)

    yield make
    app.dependency_overrides.clear()


def test_text_is_ranked_by_score(client_with):
    client = client_with(FakeRepo([_story(90), _story(70), _story(85)]))
    body = client.get("/text").text
    assert client.get("/text").headers["content-type"].startswith("text/plain")
    assert body.index("1. [90]") < body.index("2. [85]") < body.index("3. [70]")


def test_text_shows_dash_for_missing_values(client_with):
    body = client_with(FakeRepo([_story(60, url=None)])).get("/text").text
    assert "   -\n" in body
    assert "comments -" in body


def test_empty_database(client_with):
    for path in ("/", "/text"):
        resp = client_with(FakeRepo([])).get(path)
        assert resp.status_code == 200
        assert "No stories yet" in resp.text


def test_json_matches_text_order(client_with):
    client = client_with(FakeRepo([_story(40), _story(95), _story(80)]))
    assert [s["score"] for s in client.get("/feed").json()] == [95, 80, 40]
    assert {"source", "external_id", "title", "url", "points", "comments", "score",
            "reasoning", "provider", "model", "prompt_version", "scored_at"} <= set(
        client.get("/feed").json()[0])


def test_limit_applied(client_with):
    repo = FakeRepo([_story(i) for i in range(1, 61)])
    data = client_with(repo).get("/feed?limit=10").json()
    assert [s["score"] for s in data] == list(range(60, 50, -1))
    assert repo.limits == [10]


def test_default_limit_is_50(client_with):
    repo = FakeRepo([_story(10)])
    client_with(repo).get("/feed")
    assert repo.limits == [50]


@pytest.mark.parametrize("limit", ["0", "201", "1000", "abc"])
def test_invalid_limit_rejected(client_with, limit):
    assert client_with(FakeRepo([])).get(f"/feed?limit={limit}").status_code == 422


@pytest.mark.parametrize("error", [
    psycopg.OperationalError("connection to server at 10.1.2.3 user admin password=sekret failed"),
    ConfigError("nothing configured"),
    OSError("boom 10.1.2.3"),
])
def test_db_failure_is_503_without_details(client_with, error):
    client = client_with(FakeRepo([], error=error))
    for path in ("/", "/text", "/feed"):
        resp = client.get(path)
        assert resp.status_code == 503
        assert "10.1.2.3" not in resp.text and "sekret" not in resp.text
        assert "admin" not in resp.text


def test_health_does_not_touch_the_database(client_with):
    resp = client_with(FakeRepo([], error=psycopg.OperationalError("down"))).get("/health")
    assert resp.status_code == 200


def test_below_threshold_story_is_hidden_by_default(client_with):
    client = client_with(FakeRepo([_story(90), _story(30)]), threshold=50)
    assert [s["score"] for s in client.get("/feed").json()] == [90]


def test_equal_score_is_included(client_with):
    assert [s["score"] for s in client_with(FakeRepo([_story(50), _story(49)]), threshold=50).get("/feed").json()] == [50]


def test_min_score_override(client_with):
    client = client_with(FakeRepo([_story(90), _story(30)]), threshold=50)
    assert [s["score"] for s in client.get("/feed?min_score=20").json()] == [90, 30]
    assert "Story 30" in client.get("/text?min_score=20").text
    assert "Story 30" in client.get("/?min_score=20").text


@pytest.mark.parametrize("value", ["101", "-1", "abc"])
def test_invalid_min_score_rejected(client_with, value):
    assert client_with(FakeRepo([])).get(f"/feed?min_score={value}").status_code == 422


# --- HTML page, static assets -------------------------------------------------------

def test_page_is_html_in_score_order_with_security_headers(client_with):
    resp = client_with(FakeRepo([_story(90), _story(70), _story(85)])).get("/")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    assert "default-src 'none'" in resp.headers["content-security-policy"]
    assert "script-src" not in resp.headers["content-security-policy"]
    assert resp.headers["x-content-type-options"] == "nosniff"
    body = resp.text
    assert body.index("Story 90") < body.index("Story 85") < body.index("Story 70")


def test_page_applies_limit_and_min_score(client_with):
    repo = FakeRepo([_story(90), _story(85), _story(70)])
    body = client_with(repo, threshold=0).get("/?min_score=80&limit=1").text
    assert "Story 90" in body and "Story 85" not in body
    assert repo.limits == [1] and repo.min_scores == [80]


def test_page_uses_default_threshold(client_with):
    body = client_with(FakeRepo([_story(90), _story(30)]), threshold=50).get("/").text
    assert "Story 90" in body and "Story 30" not in body


def test_page_escapes_hostile_titles(client_with):
    story = _story(90)
    story = story.model_copy(update={"title": "<script>alert(1)</script>", "url": "javascript:alert(1)"})
    body = client_with(FakeRepo([story])).get("/").text
    assert "<script" not in body and "javascript:" not in body


@pytest.mark.parametrize("path,kind", [("/static/radar.css", "text/css"),
                                       ("/static/vendor/pico.min.css", "text/css")])
def test_stylesheets_are_served(client_with, path, kind):
    resp = client_with(FakeRepo([])).get(path)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(kind)
    assert len(resp.text) > 100


def test_static_does_not_expose_other_files_or_traverse(client_with):
    client = client_with(FakeRepo([]))
    assert client.get("/static/missing.css").status_code == 404
    assert client.get("/static/../app.py").status_code == 404
    assert client.get("/static/%2e%2e/app.py").status_code == 404
