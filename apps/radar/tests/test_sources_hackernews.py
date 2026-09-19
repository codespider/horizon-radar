import httpx
import respx

from radar.sources.hackernews import HackerNewsSource

ALGOLIA_URL = "https://hn.algolia.com/api/v1/search"
RSS_URL = "https://news.ycombinator.com/rss"


@respx.mock
def test_fetch_algolia_parses_hits():
    respx.get(ALGOLIA_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "hits": [
                    {
                        "objectID": "123",
                        "title": "A cool post",
                        "url": "https://example.com/post",
                        "points": 42,
                        "num_comments": 7,
                    },
                    {
                        "objectID": "456",
                        "title": "Ask HN: something",
                        "points": 10,
                        "num_comments": 3,
                    },
                ]
            },
        )
    )

    with httpx.Client() as client:
        source = HackerNewsSource(client, backend="algolia")
        stories = source.fetch(limit=10)

    assert len(stories) == 2
    assert stories[0].external_id == "123"
    assert stories[0].url == "https://example.com/post"
    assert stories[0].points == 42
    assert stories[1].url == "https://news.ycombinator.com/item?id=456"


@respx.mock
def test_fetch_algolia_respects_limit():
    respx.get(ALGOLIA_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "hits": [
                    {"objectID": str(i), "title": f"story {i}", "points": i, "num_comments": i}
                    for i in range(5)
                ]
            },
        )
    )

    with httpx.Client() as client:
        stories = HackerNewsSource(client, backend="algolia").fetch(limit=2)

    assert len(stories) == 2


@respx.mock
def test_algolia_failure_falls_back_to_rss():
    respx.get(ALGOLIA_URL).mock(return_value=httpx.Response(500))
    respx.get(RSS_URL).mock(
        return_value=httpx.Response(
            200,
            text="""<?xml version="1.0"?>
<rss version="2.0"><channel>
<item>
<title>RSS story</title>
<link>https://example.com/rss-story</link>
<comments>https://news.ycombinator.com/item?id=789</comments>
</item>
</channel></rss>""",
        )
    )

    with httpx.Client() as client:
        stories = HackerNewsSource(client, backend="algolia").fetch(limit=10)

    assert len(stories) == 1
    assert stories[0].external_id == "789"
    assert stories[0].title == "RSS story"


@respx.mock
def test_fetch_rss_directly():
    respx.get(RSS_URL).mock(
        return_value=httpx.Response(
            200,
            text="""<?xml version="1.0"?>
<rss version="2.0"><channel>
<item>
<title>Direct RSS</title>
<link>https://example.com/direct</link>
<comments>https://news.ycombinator.com/item?id=999</comments>
</item>
</channel></rss>""",
        )
    )

    with httpx.Client() as client:
        stories = HackerNewsSource(client, backend="rss").fetch(limit=10)

    assert len(stories) == 1
    assert stories[0].external_id == "999"
    assert stories[0].points is None
