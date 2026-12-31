from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient

import api.app as app_module
from api.app import app, get_repository
from api.repository import RankedStory, Rating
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
        self.ratings: dict[tuple[str, str], Rating] = {}

    def list_ratings(self) -> dict[tuple[str, str], Rating]:
        return self.ratings

    def rate(self, source: str, external_id: str, rating: str, reason: str | None) -> bool:
        if self.error:
            raise self.error
        if not any((s.source, s.external_id) == (source, external_id) for s in self.stories):
            return False
        self.ratings[source, external_id] = Rating(rating=rating, reason=reason)
        return True

    def list_ranked(self, limit: int, min_score: int, include_skipped: bool = True) -> list[RankedStory]:
        self.limits.append(limit)
        self.min_scores.append(min_score)
        if self.error:
            raise self.error
        kept = [s for s in self.stories if s.score >= min_score]
        if not include_skipped:
            skipped = {key for key, r in self.ratings.items() if r.rating == "skip"}
            kept = [s for s in kept if (s.source, s.external_id) not in skipped]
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
    assert "script-src 'self';" in resp.headers["content-security-policy"]
    assert "unsafe" not in resp.headers["content-security-policy"]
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
    assert body.count("<script") == 1 and "alert(1)</script>" not in body  # only rate.js
    assert "javascript:" not in body


@pytest.mark.parametrize("path,kind", [("/static/radar.css", "text/css"),
                                       ("/static/vendor/pico.min.css", "text/css"),
                                       ("/static/rate.js", "text/javascript")])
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


# --- ratings -------------------------------------------------------------------------

def _rate(client: TestClient, score: int, rating: str, query: str = "", **form: str):
    data = {"source": "hackernews", "external_id": f"id-{score}-0", "rating": rating, **form}
    return client.post(f"/rate{query}", data=data, follow_redirects=False)


def test_rate_stores_and_redirects_to_the_story(client_with):
    repo = FakeRepo([_story(90)])
    resp = _rate(client_with(repo), 90, "okay", reason="thin content")
    assert resp.status_code == 303
    assert resp.headers["location"] == "/#story-hackernews-id-90-0"
    assert repo.ratings["hackernews", "id-90-0"] == Rating(rating="okay", reason="thin content")


def test_rating_again_replaces_and_bullseye_drops_the_reason(client_with):
    repo = FakeRepo([_story(90)])
    client = client_with(repo)
    _rate(client, 90, "okay")
    _rate(client, 90, "bullseye", reason="thin content")
    assert list(repo.ratings.values()) == [Rating(rating="bullseye")]


def test_skip_hides_the_story_from_the_page_only(client_with):
    client = client_with(FakeRepo([_story(90), _story(70)]))
    resp = _rate(client, 90, "skip", next="story-hackernews-id-70-0")
    assert resp.headers["location"] == "/#story-hackernews-id-70-0"
    assert "Story 90" not in client.get("/").text
    assert "Story 90" in client.get("/?show=all").text
    assert [s["score"] for s in client.get("/feed").json()] == [90, 70]


def test_redirect_keeps_the_view_and_ignores_a_hostile_anchor(client_with):
    client = client_with(FakeRepo([_story(90)]))
    resp = _rate(client, 90, "skip", "?limit=10&min_score=20", next="x\r\nSet-Cookie: a=b")
    assert resp.headers["location"] == "/?limit=10&min_score=20"


@pytest.mark.parametrize("form", [{"rating": "great"}, {"rating": "okay", "reason": "nope"},
                                  {"rating": "okay", "external_id": ""}])
def test_invalid_rating_is_rejected(client_with, form):
    repo = FakeRepo([_story(90)])
    data = {"source": "hackernews", "external_id": "id-90-0", **form}
    assert client_with(repo).post("/rate", data=data).status_code == 422
    assert repo.ratings == {}


def test_rating_an_unknown_story_is_404(client_with):
    repo = FakeRepo([])
    assert _rate(client_with(repo), 90, "skip").status_code == 404


def test_oversized_form_is_rejected(client_with):
    assert client_with(FakeRepo([])).post("/rate", content=b"a" * 5000).status_code == 413


def test_rating_database_failure_is_503_without_details(client_with):
    error = psycopg.OperationalError("connection to 10.1.2.3 failed")
    resp = _rate(client_with(FakeRepo([_story(90)], error=error)), 90, "skip")
    assert resp.status_code == 503 and "10.1.2.3" not in resp.text


def test_page_shows_controls_current_rating_and_is_not_cached(client_with):
    repo = FakeRepo([_story(90)])
    repo.ratings["hackernews", "id-90-0"] = Rating(rating="okay", reason="thin content")
    resp = client_with(repo).get("/")
    assert resp.headers["cache-control"] == "no-store"
    assert "form-action 'self'" in resp.headers["content-security-policy"]
    assert 'value="okay" aria-pressed="true"' in resp.text
    assert 'value="bullseye" aria-pressed="false"' in resp.text
    assert '<option value="thin content" selected>' in resp.text
