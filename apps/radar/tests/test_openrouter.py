import httpx
import pytest
import respx

from radar.openrouter import OpenRouterClient
from radar.providers import ProviderError

MODELS_URL = "https://openrouter.ai/api/v1/models"
CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"


def _model(id_: str, prompt_price: str, context_length: int = 8192) -> dict:
    return {
        "id": id_,
        "context_length": context_length,
        "pricing": {"prompt": prompt_price, "completion": prompt_price},
    }


@respx.mock
def test_list_free_models_filters_paid():
    respx.get(MODELS_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    _model("free/model-a:free", "0"),
                    _model("paid/model-b", "0.0002"),
                    _model("free/model-c:free", "0", context_length=32768),
                ]
            },
        )
    )

    with httpx.Client() as client:
        models = OpenRouterClient(client, "key").list_free_models()

    assert {m.id for m in models} == {"free/model-a:free", "free/model-c:free"}


@respx.mock
def test_list_free_models_excludes_router_aliases():
    respx.get(MODELS_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    _model("free/model-a:free", "0"),
                    _model("openrouter/free", "0"),
                    _model("openrouter/auto", "0"),
                ]
            },
        )
    )

    with httpx.Client() as client:
        models = OpenRouterClient(client, "key").list_free_models()

    assert {m.id for m in models} == {"free/model-a:free"}


@respx.mock
def test_chat_completion_returns_content():
    respx.post(CHAT_URL).mock(
        return_value=httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"score": 90}'}}]},
        )
    )

    with httpx.Client() as client:
        content = OpenRouterClient(client, "key").chat_completion("m", "system", "user")

    assert content == '{"score": 90}'


@respx.mock
def test_chat_completion_rate_limit_is_retryable():
    respx.post(CHAT_URL).mock(return_value=httpx.Response(429))

    with httpx.Client() as client:
        with pytest.raises(ProviderError) as exc_info:
            OpenRouterClient(client, "key").chat_completion("m", "system", "user")

    assert exc_info.value.retryable is True


@respx.mock
def test_chat_completion_bad_request_is_not_retryable():
    respx.post(CHAT_URL).mock(return_value=httpx.Response(400, text="bad request"))

    with httpx.Client() as client:
        with pytest.raises(ProviderError) as exc_info:
            OpenRouterClient(client, "key").chat_completion("m", "system", "user")

    assert exc_info.value.retryable is False
