from datetime import UTC, datetime, timedelta

import pytest

from api.page import (
    CONTENT_SECURITY_POLICY,
    STATIC_DIR,
    TEMPLATES_DIR,
    age,
    badge_class,
    discussion_url,
    domain,
    render_page,
    safe_url,
)
from api.repository import RankedStory

NOW = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)


def story(score=90, **kw) -> RankedStory:
    base = {
        "source": "hackernews", "external_id": "50940325", "title": f"Story {score}",
        "url": "https://www.example.com/post", "points": 120, "comments": 45, "score": score,
        "reasoning": "Concrete engineering substance.", "provider": "nvidia",
        "model": "nvidia/nemotron-3.5-bolt-e4b", "prompt_version": "5b5ee8f60c80",
        "scored_at": NOW - timedelta(hours=3),
    }
    base.update(kw)
    return RankedStory(**base)


# --- ranking, content, empty state ------------------------------------------------

def test_stories_keep_the_order_they_are_given():
    html = render_page([story(90), story(85), story(70)], NOW)
    assert html.index("Story 90") < html.index("Story 85") < html.index("Story 70")


def test_full_story_shows_everything_the_reader_needs():
    html = render_page([story()], NOW)
    assert '>90</div>' in html                                   # score as text
    assert '<a href="https://www.example.com/post" rel="noopener noreferrer">Story 90</a>' in html
    assert "(example.com)" in html                               # domain without www.
    assert "Concrete engineering substance." in html             # the model's reasoning
    assert "120 points" in html
    assert ('<a href="https://news.ycombinator.com/item?id=50940325" '
            'rel="noopener noreferrer">45 comments</a>') in html
    assert ">3h ago</time>" in html
    assert 'datetime="2026-12-19T09:00:00+00:00"' in html
    assert "nvidia:nvidia/nemotron-3.5-bolt-e4b" in html
    assert "prompt 5b5ee8f60c80" in html


def test_empty_state():
    html = render_page([], NOW)
    assert "No stories yet." in html
    assert "<ol" not in html


def test_story_without_url_has_unlinked_title():
    html = render_page([story(url=None)], NOW)
    assert "Story 90" in html
    assert 'rel="noopener noreferrer">Story 90' not in html
    assert "domain" not in html


def test_missing_points_and_comments_never_print_none():
    html = render_page([story(points=None, comments=None, prompt_version=None)], NOW)
    assert "None" not in html
    assert "points" not in html and "comments" not in html
    assert "prompt " not in html


def test_comments_without_a_discussion_link_are_plain_text():
    html = render_page([story(source="lobsters", comments=7)], NOW)
    assert "7 comments" in html
    assert "news.ycombinator.com" not in html


def test_page_is_self_contained_and_responsive():
    html = render_page([story()], NOW)
    assert 'name="viewport"' in html and 'name="color-scheme" content="light dark"' in html
    assert html.count("<script") == 1 and '<script src="/static/rate.js" defer></script>' in html
    assert 'href="/static/vendor/pico.min.css"' in html and 'href="/static/radar.css"' in html


def test_stylesheets_exist_and_cover_both_themes():
    assert (STATIC_DIR / "vendor" / "pico.min.css").is_file()
    css = (STATIC_DIR / "radar.css").read_text()
    assert "prefers-color-scheme: dark" in css
    assert (TEMPLATES_DIR / "feed.html").is_file()


# --- helpers ------------------------------------------------------------------------

@pytest.mark.parametrize("score,band", [(100, "hi"), (80, "hi"), (79, "mid"), (65, "mid"),
                                        (64, "lo"), (0, "lo")])
def test_badge_bands(score, band):
    assert badge_class(score) == band


@pytest.mark.parametrize("delta,text", [
    (timedelta(seconds=5), "just now"), (timedelta(seconds=-30), "just now"),
    (timedelta(minutes=5), "5m ago"), (timedelta(hours=3, minutes=59), "3h ago"),
    (timedelta(days=2, hours=5), "2d ago"),
])
def test_relative_age(delta, text):
    assert age(NOW - delta, NOW) == text


def test_domain_strips_www_and_ignores_bad_urls():
    assert domain("https://www.nature.com/x") == "nature.com"
    assert domain("http://sub.example.org:8080/p") == "sub.example.org"
    assert domain("javascript:alert(1)") is None and domain(None) is None


# --- safety: story data is untrusted -----------------------------------------------

def test_markup_in_title_and_reasoning_is_escaped():
    html = render_page([story(title="<script>alert(1)</script>",
                              reasoning="<img src=x onerror=alert(1)>")], NOW)
    assert html.count("<script") == 1  # only rate.js
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<img" not in html and "&lt;img" in html


def test_markup_in_other_fields_is_escaped():
    html = render_page([story(provider="<b>p</b>", model='"><i>m', prompt_version="<u>v")], NOW)
    assert "<b>" not in html and "<i>" not in html and "<u>" not in html


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "JaVaScRiPt:alert(1)", " javascript:alert(1)",
    "data:text/html,<script>alert(1)</script>", "vbscript:x", "//evil.example.com/x", "/relative",
    "https://", "ftp://example.com/x",
])
def test_non_http_urls_render_no_link(url):
    assert safe_url(url) is None
    html = render_page([story(url=url)], NOW)
    assert "Story 90</a>" not in html
    assert "javascript:" not in html.lower() and "data:text" not in html


def test_quotes_in_url_cannot_break_out_of_the_attribute():
    html = render_page([story(url='https://example.com/x" onmouseover="alert(1)')], NOW)
    assert 'onmouseover="alert(1)"' not in html
    assert "&#34;" in html


def test_every_external_link_carries_noopener_noreferrer():
    html = render_page([story(), story(score=70, external_id="1")], NOW)
    assert html.count('<a href="http') == html.count('rel="noopener noreferrer"') > 0


@pytest.mark.parametrize("external_id", ["abc", "123abc", "12 3", "1/../x", "٣٤", "", "1\n2"])
def test_discussion_link_only_for_plain_numeric_hn_ids(external_id):
    assert discussion_url(story(external_id=external_id)) is None
    assert "news.ycombinator.com" not in render_page([story(external_id=external_id)], NOW)


def test_discussion_link_for_numeric_hn_id():
    assert discussion_url(story(external_id="42")) == "https://news.ycombinator.com/item?id=42"


def test_csp_forbids_inline_scripts_and_other_hosts():
    assert "default-src 'none'" in CONTENT_SECURITY_POLICY
    assert "script-src 'self';" in CONTENT_SECURITY_POLICY and "'unsafe-inline'" not in CONTENT_SECURITY_POLICY
