import json

import httpx
import pytest

from radar.anthropic import AnthropicClient
from radar.openai import OpenAIClient
from radar.providers import ProviderError


def test_openai_chat_completions_request():
    def respond(request):
        assert str(request.url) == "https://api.openai.com/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        assert json.loads(request.content) == {
            "model": "gpt-4.1-mini",
            "messages": [{"role": "system", "content": "Return JSON"}, {"role": "user", "content": "Story"}],
            "response_format": {"type": "json_object"},
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert OpenAIClient(client, "test-key").chat_completion("gpt-4.1-mini", "Return JSON", "Story") == "{}"


def test_anthropic_messages_request():
    def respond(request):
        assert str(request.url) == "https://api.anthropic.com/v1/messages"
        assert request.headers["x-api-key"] == "test-key"
        assert request.headers["anthropic-version"] == "2023-06-01"
        assert json.loads(request.content) == {
            "model": "claude-haiku-5-5", "max_tokens": 512, "system": "Return JSON",
            "messages": [{"role": "user", "content": "Story"}],
        }
        return httpx.Response(200, json={"content": [
            {"type": "thinking", "thinking": "ignore this"},
            {"type": "text", "text": "{"},
            {"type": "text", "text": "}"},
        ]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        assert AnthropicClient(client, "test-key").chat_completion(
            "claude-haiku-5-5", "Return JSON", "Story"
        ) == "{}"


@pytest.mark.parametrize("provider", [OpenAIClient, AnthropicClient])
@pytest.mark.parametrize(("status", "body", "retryable"), [
    (401, "reflected test-key", False), (429, "busy", True), (503, "down", True),
    (200, "not-json", True), (200, "{}", True), (307, "redirect", False),
])
def test_direct_provider_errors_are_safe_and_classified(provider, status, body, retryable):
    def respond(request):
        assert request.url.host != "example.com"
        return httpx.Response(status, text=body, headers={"Location": "https://example.com"})

    with (
        httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as client,
        pytest.raises(ProviderError) as err,
    ):
        provider(client, "test-key").chat_completion("test-model", "Return JSON", "Story")

    assert err.value.retryable is retryable
    assert "test-key" not in str(err.value)


@pytest.mark.parametrize("url", [
    "http://api.openai.com/v1", "https://api.openai.com.example.com/v1",
    "https://api.anthropic.com/v1", "https://user:secret@api.openai.com/v1",
])
def test_openai_rejects_unapproved_base_urls(url):
    transport = httpx.MockTransport(lambda req: pytest.fail("no HTTP request expected"))
    with httpx.Client(transport=transport) as client, pytest.raises(ValueError, match="Expected an HTTPS base URL") as err:
        OpenAIClient(client, "test-key", url)
    assert "secret" not in str(err.value)


@pytest.mark.parametrize("text", [
    '```json\n{"score": 90}\n```',
    '  ```\n{"score": 90}\n```\n',
    '{"score": 90}',
])
def test_anthropic_strips_a_surrounding_code_fence(text):
    def respond(request):
        return httpx.Response(200, json={"content": [{"type": "text", "text": text}]})

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        reply = AnthropicClient(client, "test-key").chat_completion("claude-haiku-5-5", "Return JSON", "Story")
    assert reply.strip() == '{"score": 90}'


def test_log_usage_reports_tokens_and_tolerates_missing_usage(caplog):
    from radar.providers import log_usage

    with caplog.at_level("INFO", logger="radar.providers"):
        log_usage("openai", "m", {"usage": {"prompt_tokens": 10, "completion_tokens": 3}}, "prompt_tokens", "completion_tokens")
        log_usage("openai", "m", {}, "prompt_tokens", "completion_tokens")
    assert [r.getMessage() for r in caplog.records] == ["openai:m tokens in=10 out=3"]
