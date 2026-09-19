import httpx
import pytest
import respx

from radar.nvidia import NvidiaClient
from radar.providers import ProviderError

CHAT_URL = "https://integrate.api.nvidia.com/v1/chat/completions"


@respx.mock
def test_chat_completion_returns_content():
    respx.post(CHAT_URL).mock(
        return_value=httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"score": 55}'}}]},
        )
    )

    with httpx.Client() as client:
        content = NvidiaClient(client, "key").chat_completion("m", "system", "user")

    assert content == '{"score": 55}'


@respx.mock
def test_chat_completion_rate_limit_is_retryable():
    respx.post(CHAT_URL).mock(return_value=httpx.Response(429))

    with httpx.Client() as client:
        with pytest.raises(ProviderError) as exc_info:
            NvidiaClient(client, "key").chat_completion("m", "system", "user")

    assert exc_info.value.retryable is True


@respx.mock
def test_chat_completion_bad_request_is_not_retryable():
    respx.post(CHAT_URL).mock(return_value=httpx.Response(400, text="bad request"))

    with httpx.Client() as client:
        with pytest.raises(ProviderError) as exc_info:
            NvidiaClient(client, "key").chat_completion("m", "system", "user")

    assert exc_info.value.retryable is False
