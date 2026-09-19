import httpx
import respx
from typer.testing import CliRunner

import radar.cli as cli_module
from radar.cli import app
from radar.settings import Settings

runner = CliRunner()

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
    prompt_path = tmp_path / "prompt.md"
    prompt_path.write_text("system prompt")
    return Settings(
        openrouter_api_key="test-key",
        nvidia_api_key="test-nvidia-key",
        output_dir=tmp_path / "output",
        prompt_path=prompt_path,
        radar={"score_threshold": score_threshold, "story_limit": story_limit},
        sources={"hackernews": {"enabled": True, "backend": hn_backend, "base_url": ALGOLIA_BASE_URL}},
        llm={
            "provider_order": list(providers),
            "nvidia": {"base_url": NVIDIA_BASE_URL, "models": list(nvidia_model_ids)},
            "openrouter": {"base_url": OPENROUTER_BASE_URL, "models": [openrouter_model_id]},
        },
    )


def _hit(object_id: str, title: str) -> dict:
    return {"objectID": object_id, "title": title, "url": f"https://{object_id}.example.com", "points": 1, "num_comments": 0}


@respx.mock
def test_scan_writes_useful_stories(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))

    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json=FREE_MODELS_RESPONSE))
    respx.get(ALGOLIA_URL).mock(
        return_value=httpx.Response(
            200,
            json={"hits": [_hit("1", "Useful story"), _hit("2", "Not useful story")]},
        )
    )
    respx.post(CHAT_URL).mock(
        side_effect=[
            httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"score": 90, "is_useful": true, "reasoning": "great"}'}}]},
            ),
            httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"score": 30, "is_useful": false, "reasoning": "meh"}'}}]},
            ),
        ]
    )

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 0, result.output
    assert "Scored 2/2 stories, 1 useful." in result.output
    assert "Models used: openrouter:free/model-a:free" in result.output

    output_files = list((tmp_path / "output").glob("news_*.md"))
    assert len(output_files) == 1
    content = output_files[0].read_text()
    assert "Useful story" in content
    assert "Not useful story" not in content


@respx.mock
def test_scan_fails_fast_when_openrouter_model_not_free(tmp_path, monkeypatch):
    monkeypatch.setattr(
        cli_module, "get_settings", lambda: _settings(tmp_path, openrouter_model_id="not-free/model")
    )
    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json=FREE_MODELS_RESPONSE))

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 1
    assert "not in the current free catalog" in result.output


@respx.mock
def test_scan_aborts_on_systemic_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))

    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json=FREE_MODELS_RESPONSE))
    respx.get(ALGOLIA_URL).mock(
        return_value=httpx.Response(200, json={"hits": [_hit("1", "Story")]})
    )
    respx.post(CHAT_URL).mock(return_value=httpx.Response(500))

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 1
    assert "systemic failure" in result.output


@respx.mock
def test_list_free_models(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))
    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json=FREE_MODELS_RESPONSE))

    result = runner.invoke(app, ["list-free-models"])

    assert result.exit_code == 0
    assert "free/model-a:free" in result.output
    assert "free/model-b:free" in result.output


@respx.mock
def test_scan_falls_back_to_openrouter_when_all_nvidia_models_fail(tmp_path, monkeypatch):
    monkeypatch.setattr(
        cli_module,
        "get_settings",
        lambda: _settings(
            tmp_path,
            providers=["nvidia", "openrouter"],
            nvidia_model_ids=["nvidia/model-a", "nvidia/model-b"],
        ),
    )

    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json=FREE_MODELS_RESPONSE))
    respx.get(ALGOLIA_URL).mock(
        return_value=httpx.Response(200, json={"hits": [_hit("1", "Story")]})
    )
    nvidia_route = respx.post(NVIDIA_CHAT_URL).mock(return_value=httpx.Response(500))
    respx.post(CHAT_URL).mock(
        return_value=httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"score": 90, "is_useful": true, "reasoning": "great"}'}}]},
        )
    )

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 0, result.output
    assert "Models used: openrouter:free/model-a:free" in result.output
    # both configured NVIDIA models were tried (2 attempts each) before falling through
    assert nvidia_route.call_count == 4


@respx.mock
def test_scan_tries_second_nvidia_model_before_falling_to_openrouter(tmp_path, monkeypatch):
    monkeypatch.setattr(
        cli_module,
        "get_settings",
        lambda: _settings(
            tmp_path,
            providers=["nvidia", "openrouter"],
            nvidia_model_ids=["nvidia/model-a", "nvidia/model-b"],
        ),
    )

    respx.get(MODELS_URL).mock(return_value=httpx.Response(200, json=FREE_MODELS_RESPONSE))
    respx.get(ALGOLIA_URL).mock(
        return_value=httpx.Response(200, json={"hits": [_hit("1", "Story")]})
    )
    respx.post(NVIDIA_CHAT_URL).mock(
        side_effect=[
            httpx.Response(500),
            httpx.Response(500),
            httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"score": 90, "is_useful": true, "reasoning": "great"}'}}]},
            ),
        ]
    )

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 0, result.output
    assert "Models used: nvidia:nvidia/model-b" in result.output
