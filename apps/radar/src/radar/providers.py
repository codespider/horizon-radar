import logging
from typing import Protocol
from urllib.parse import urlsplit

import httpx

logger = logging.getLogger(__name__)


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


class LLMProvider(Protocol):
    name: str

    def chat_completion(self, model_id: str, system_prompt: str, user_content: str) -> str: ...


def validate_api_url(base_url: str, host: str) -> None:
    try:
        url = httpx.URL(base_url)
        if url.scheme == "https" and url.host == host and not url.userinfo and "@" not in urlsplit(base_url).netloc:
            return
    except (httpx.InvalidURL, ValueError):
        pass
    raise ValueError(f"Expected an HTTPS base URL for {host} without credentials")


def post_json(client: httpx.Client, url: str, headers: dict, payload: dict) -> dict:
    try:
        response = client.post(url, headers=headers, json=payload, timeout=60, follow_redirects=False)
    except httpx.HTTPError:
        raise ProviderError("Provider request failed", retryable=True) from None
    status = response.status_code
    if not response.is_success:
        raise ProviderError(f"HTTP {status} from provider", retryable=status == 429 or status >= 500)
    try:
        data = response.json()
    except ValueError:
        raise ProviderError("Invalid JSON response from provider", retryable=True) from None
    if not isinstance(data, dict):
        raise ProviderError("Invalid JSON response from provider", retryable=True)
    return data


def log_usage(provider: str, model_id: str, data: dict, input_key: str, output_key: str) -> None:
    """Log the token counts a provider reported for one call (tokens only; no prices)."""
    usage = data.get("usage")
    if not isinstance(usage, dict):
        return
    logger.info("%s:%s tokens in=%s out=%s", provider, model_id, usage.get(input_key), usage.get(output_key))
