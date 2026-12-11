from radar.evaluator import evaluate_story
from radar.models import Story
from radar.providers import ProviderError

STORY = Story(source="hackernews", external_id="1", title="A story", url="https://example.com")


class FakeClient:
    """responses: dict[model_id] -> list of behaviors consumed in order per call"""

    def __init__(self, name: str, responses: dict[str, list]):
        self.name = name
        self._responses = responses
        self.calls: list[str] = []

    def chat_completion(self, model_id: str, system_prompt: str, user_content: str) -> str:
        self.calls.append(model_id)
        behavior = self._responses[model_id].pop(0)
        if isinstance(behavior, Exception):
            raise behavior
        return behavior


def test_success_on_first_attempt():
    client = FakeClient("provider-a", {"primary": ['{"score": 90, "is_useful": true, "reasoning": "great"}']})

    result = evaluate_story(STORY, "system", [(client, "primary")])

    assert result is not None
    assert (result.provider, result.model) == ("provider-a", "primary")
    assert result.score.score == 90


def test_retries_same_candidate_once_on_retryable_error():
    client = FakeClient(
        "provider-a",
        {
            "primary": [
                ProviderError("rate limited", retryable=True),
                '{"score": 70, "is_useful": false, "reasoning": "meh"}',
            ]
        },
    )

    result = evaluate_story(STORY, "system", [(client, "primary")])

    assert result is not None
    assert client.calls == ["primary", "primary"]


def test_falls_back_to_next_candidate_after_exhausting_retries():
    client = FakeClient(
        "provider-a",
        {
            "primary": [
                ProviderError("down", retryable=True),
                ProviderError("down", retryable=True),
            ],
            "fallback": ['{"score": 60, "is_useful": false, "reasoning": "ok"}'],
        },
    )

    result = evaluate_story(STORY, "system", [(client, "primary"), (client, "fallback")])

    assert result is not None
    assert (result.provider, result.model) == ("provider-a", "fallback")
    assert client.calls == ["primary", "primary", "fallback"]


def test_falls_back_to_next_provider_after_exhausting_retries():
    primary_client = FakeClient(
        "nvidia",
        {
            "primary": [
                ProviderError("down", retryable=True),
                ProviderError("down", retryable=True),
            ]
        },
    )
    fallback_client = FakeClient("openrouter", {"fallback": ['{"score": 60, "is_useful": false, "reasoning": "ok"}']})

    result = evaluate_story(
        STORY, "system", [(primary_client, "primary"), (fallback_client, "fallback")]
    )

    assert result is not None
    assert (result.provider, result.model) == ("openrouter", "fallback")


def test_non_retryable_error_skips_to_next_candidate_immediately():
    client = FakeClient(
        "provider-a",
        {
            "primary": [ProviderError("bad request", retryable=False)],
            "fallback": ['{"score": 60, "is_useful": false, "reasoning": "ok"}'],
        },
    )

    result = evaluate_story(STORY, "system", [(client, "primary"), (client, "fallback")])

    assert result is not None
    assert client.calls == ["primary", "fallback"]


def test_returns_none_when_all_candidates_exhausted():
    client = FakeClient(
        "provider-a",
        {
            "primary": [
                ProviderError("down", retryable=True),
                ProviderError("down", retryable=True),
            ],
            "fallback": [
                ProviderError("down", retryable=True),
                ProviderError("down", retryable=True),
            ],
        },
    )

    result = evaluate_story(STORY, "system", [(client, "primary"), (client, "fallback")])

    assert result is None


def test_malformed_json_is_treated_as_failure_and_retried():
    client = FakeClient(
        "provider-a",
        {
            "primary": [
                "not json",
                '{"score": 50, "is_useful": false, "reasoning": "ok"}',
            ]
        },
    )

    result = evaluate_story(STORY, "system", [(client, "primary")])

    assert result is not None
    assert result.score.score == 50
