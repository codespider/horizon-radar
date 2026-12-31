import httpx

from radar.providers import ProviderError, log_usage, post_json, validate_api_url

BASE_URL = "https://api.openai.com/v1"


class OpenAIClient:
    name = "openai"

    def __init__(self, client: httpx.Client, api_key: str, base_url: str = BASE_URL):
        validate_api_url(base_url, "api.openai.com")
        self._client = client
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    def chat_completion(self, model_id: str, system_prompt: str, user_content: str) -> str:
        data = post_json(
            self._client,
            f"{self._base_url}/chat/completions",
            {"Authorization": f"Bearer {self._api_key}"},
            {
                "model": model_id,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ],
                "response_format": {"type": "json_object"},
            },
        )
        log_usage(self.name, model_id, data, "prompt_tokens", "completion_tokens")
        try:
            content = data["choices"][0]["message"]["content"]
            if isinstance(content, str) and content.strip():
                return content
        except (KeyError, IndexError, TypeError):
            pass
        raise ProviderError("No text in OpenAI response", retryable=True)
