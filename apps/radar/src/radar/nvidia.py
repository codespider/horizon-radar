import httpx

from radar.providers import ProviderError, log_usage

BASE_URL = "https://integrate.api.nvidia.com/v1"


class NvidiaClient:
    name = "nvidia"

    def __init__(self, client: httpx.Client, api_key: str, base_url: str = BASE_URL):
        self._client = client
        self._api_key = api_key
        self._base_url = base_url

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"}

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
