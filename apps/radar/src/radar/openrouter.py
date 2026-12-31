import httpx
from pydantic import BaseModel

from radar.providers import ProviderError, log_usage

BASE_URL = "https://openrouter.ai/api/v1"


class Pricing(BaseModel):
    prompt: str
    completion: str


class ModelInfo(BaseModel):
    id: str
    context_length: int | None = None
    pricing: Pricing

    @property
    def is_free(self) -> bool:
        return self.pricing.prompt == "0" and self.pricing.completion == "0"

    @property
    def is_concrete(self) -> bool:
        # "openrouter/*" ids (e.g. "openrouter/auto", "openrouter/free") are
        # routing aliases that pick a different underlying model per request.
        # We can't pin down their pricing per-call or attribute a result to a
        # specific model, so they don't count as "a guaranteed free model".
        return not self.id.startswith("openrouter/")


class OpenRouterClient:
    name = "openrouter"

    def __init__(self, client: httpx.Client, api_key: str, base_url: str = BASE_URL):
        self._client = client
        self._api_key = api_key
        self._base_url = base_url

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

    def list_free_models(self) -> list[ModelInfo]:
        resp = self._client.get(f"{self._base_url}/models", headers=self._headers())
        resp.raise_for_status()
        models = [ModelInfo.model_validate(entry) for entry in resp.json()["data"]]
        return [model for model in models if model.is_free and model.is_concrete]

    def chat_completion(self, model_id: str, system_prompt: str, user_content: str) -> str:
        payload = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "response_format": {"type": "json_object"},
        }
        try:
            resp = self._client.post(
                f"{self._base_url}/chat/completions",
                headers=self._headers(),
                json=payload,
                timeout=60,
            )
        except httpx.TimeoutException as exc:
            raise ProviderError(f"timeout calling {model_id}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"network error calling {model_id}: {exc}", retryable=True) from exc

        if resp.status_code == 429 or resp.status_code >= 500:
            raise ProviderError(f"HTTP {resp.status_code} from {model_id}", retryable=True)
        if resp.status_code >= 400:
            raise ProviderError(
                f"HTTP {resp.status_code} from {model_id}: {resp.text}", retryable=False
            )

        data = resp.json()
        log_usage(self.name, model_id, data, "prompt_tokens", "completion_tokens")
        return data["choices"][0]["message"]["content"]
