import re

import httpx

from radar.providers import ProviderError, log_usage, post_json, validate_api_url

BASE_URL = "https://api.anthropic.com/v1"

# Claude sometimes wraps its JSON answer in a ```json ... ``` block.
_CODE_FENCE = re.compile(r"\A\s*```[\w-]*\s*\n(.*?)\n?\s*```\s*\Z", re.DOTALL)


class AnthropicClient:
    name = "anthropic"

    def __init__(self, client: httpx.Client, api_key: str, base_url: str = BASE_URL):
        validate_api_url(base_url, "api.anthropic.com")
        self._client = client
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    def chat_completion(self, model_id: str, system_prompt: str, user_content: str) -> str:
        data = post_json(
            self._client,
            f"{self._base_url}/messages",
            {"x-api-key": self._api_key, "anthropic-version": "2023-06-01"},
            {
                "model": model_id,
                "max_tokens": 512,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_content}],
            },
        )
        log_usage(self.name, model_id, data, "input_tokens", "output_tokens")
        blocks = data.get("content")
        if isinstance(blocks, list):
            text = "".join(
                block["text"]
                for block in blocks
                if isinstance(block, dict) and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            )
            if fenced := _CODE_FENCE.match(text):
                text = fenced.group(1)
            if text.strip():
                return text
        raise ProviderError("No text in Anthropic response", retryable=True)
