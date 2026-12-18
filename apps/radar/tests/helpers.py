"""Shared helpers for the radar CLI / scan / lambda tests."""

import httpx
import respx

from radar.settings import Settings

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
ALGOLIA_BASE_URL = "https://hn.algolia.com/api/v1"

MODELS_URL = f"{OPENROUTER_BASE_URL}/models"
CHAT_URL = f"{OPENROUTER_BASE_URL}/chat/completions"
NVIDIA_CHAT_URL = f"{NVIDIA_BASE_URL}/chat/completions"
ALGOLIA_URL = f"{ALGOLIA_BASE_URL}/search"

FREE_MODELS_RESPONSE = {
    "data": [
        {
            "id": "free/model-a:free",
            "context_length": 8192,
            "pricing": {"prompt": "0", "completion": "0"},
        },
        {
            "id": "free/model-b:free",
            "context_length": 32768,
            "pricing": {"prompt": "0", "completion": "0"},
        },
    ]
}


def _settings(
    tmp_path,
    providers=("openrouter",),
    openrouter_model_id="free/model-a:free",
    nvidia_model_ids=("nvidia/some-model",),
    hn_backend="algolia",
    story_limit=5,
    score_threshold=80,
) -> Settings:
    return Settings(**_settings_kwargs(
        tmp_path, providers, openrouter_model_id, nvidia_model_ids, hn_backend, story_limit, score_threshold
    ))


def _settings_kwargs(
    tmp_path,
    providers=("openrouter",),
    openrouter_model_id="free/model-a:free",
    nvidia_model_ids=("nvidia/some-model",),
    hn_backend="algolia",
    story_limit=5,
    score_threshold=80,
) -> dict:
    prompt_path = tmp_path / "prompt.md"
    prompt_path.write_text("system prompt")
    return {
        "openrouter_api_key": "test-key",
        "nvidia_api_key": "test-nvidia-key",
        "output_dir": tmp_path / "output",
        "database_url": None,
        "dsql_endpoint": None,
        "prompt_path": prompt_path,
        "radar": {"score_threshold": score_threshold, "story_limit": story_limit},
        "sources": {"hackernews": {"enabled": True, "backend": hn_backend, "base_url": ALGOLIA_BASE_URL}},
        "llm": {
            "provider_order": list(providers),
            "nvidia": {"base_url": NVIDIA_BASE_URL, "models": list(nvidia_model_ids)},
            "openrouter": {"base_url": OPENROUTER_BASE_URL, "models": [openrouter_model_id]},
        },
    }


def _hit(object_id: str, title: str) -> dict:
    return {"objectID": object_id, "title": title, "url": f"https://{object_id}.example.com", "points": 1, "num_comments": 0}


def _chat(score: int, reasoning: str = "r") -> httpx.Response:
    content = f'{{"score": {score}, "is_useful": {str(score >= 50).lower()}, "reasoning": "{reasoning}"}}'
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def _mock_hn(*hits):
    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json=FREE_MODELS_RESPONSE))
    respx.get(ALGOLIA_URL).mock(return_value=httpx.Response(200, json={"hits": list(hits)}))
