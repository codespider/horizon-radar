import os

import httpx
import psycopg
import pytest
import respx
import typer
from fakes import FakeStoryRepository
from helpers import (
    ALGOLIA_URL,
    CHAT_URL,
    FREE_MODELS_RESPONSE,
    MODELS_URL,
    NVIDIA_CHAT_URL,
    _chat,
    _hit,
    _mock_hn,
    _settings,
)
from pydantic import SecretStr
from typer.testing import CliRunner

import radar.cli as cli_module
from radar.cli import app
from radar.settings import Settings
from radar.store import Store

runner = CliRunner()
OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"
ANTHROPIC_CHAT_URL = "https://api.anthropic.com/v1/messages"


@pytest.fixture(autouse=True)
def memory_store(monkeypatch):
    """One in-memory repository per test, shared across CLI invocations like a database."""
    repo = FakeStoryRepository()
    monkeypatch.setattr(Store, "open", classmethod(lambda cls, settings: cls(repo)))
    return repo


@pytest.fixture
def direct_settings(tmp_path, monkeypatch):
    settings = Settings(
        _env_file=None, openai_api_key="fake", anthropic_api_key="fake",
        nvidia_api_key="fake", openrouter_api_key="fake", output_dir=tmp_path,
    )
    monkeypatch.setattr(cli_module, "get_settings", lambda: settings)
    return settings


@respx.mock
def test_openai_precedes_all_fallbacks(direct_settings):
    respx.get(ALGOLIA_URL).respond(json={"hits": [_hit("1", "Story")]})
    respx.post(OPENAI_CHAT_URL).mock(return_value=_chat(90))

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 0, result.exception
    assert "Models used: openai:gpt-4.1-mini" in result.output
    assert [call.request.url.host for call in respx.calls] == ["hn.algolia.com", "api.openai.com"]


@respx.mock
def test_scan_retries_openai_and_falls_back_to_claude(direct_settings):
    respx.get(ALGOLIA_URL).respond(json={"hits": [_hit("1", "Story")]})
    openai = respx.post(OPENAI_CHAT_URL).respond(429)
    claude = respx.post(ANTHROPIC_CHAT_URL).respond(json={"content": [
        {"type": "text", "text": '{"score": 90, "is_useful": true, "reasoning": "relevant"}'},
    ]})

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 0, result.exception
    assert "Models used: anthropic:claude-haiku-5-5" in result.output
    assert openai.call_count == 2 and claude.call_count == 1


@respx.mock
def test_blank_or_missing_keys_are_skipped_and_catalog_is_reused(direct_settings):
    direct_settings.openai_api_key = SecretStr("  ")
    direct_settings.anthropic_api_key = None
    direct_settings.nvidia_api_key = None
    direct_settings.llm.openrouter.models = ["free/model-a:free"]
    _mock_hn(_hit("1", "First story"), _hit("2", "Second story"))
    chat = respx.post(CHAT_URL).mock(return_value=_chat(90))

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 0, result.exception
    assert chat.call_count == 2
    assert sum(str(call.request.url) == MODELS_URL for call in respx.calls) == 1


@respx.mock
def test_no_provider_key_fails_before_database_or_http(direct_settings, monkeypatch):
    direct_settings.llm.provider_order = ["openai"]
    direct_settings.openai_api_key = None
    monkeypatch.setattr(cli_module, "_open_store", lambda settings: pytest.fail("no DB call expected"))

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 1
    assert "OPENAI_API_KEY" in result.output
    assert "fake" not in result.output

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
    _mock_hn(_hit("1", "Story"))
    chat = respx.post(CHAT_URL).mock(return_value=_chat(90))

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 1
    assert "not in the current free catalog" in result.output
    assert chat.call_count == 0  # fails before any OpenRouter call that could charge


@respx.mock
def test_stale_openrouter_model_does_not_block_scan_handled_by_nvidia(tmp_path, monkeypatch):
    monkeypatch.setattr(
        cli_module,
        "get_settings",
        lambda: _settings(
            tmp_path, providers=["nvidia", "openrouter"], openrouter_model_id="not-free/model"
        ),
    )
    _mock_hn(_hit("1", "Story"))
    nvidia = respx.post(NVIDIA_CHAT_URL).mock(return_value=_chat(90))
    openrouter_chat = respx.post(CHAT_URL).mock(return_value=_chat(90))

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 0, result.output
    assert nvidia.call_count == 1
    assert openrouter_chat.call_count == 0


@respx.mock
def test_stale_openrouter_model_fails_fast_when_chain_falls_through(tmp_path, monkeypatch):
    monkeypatch.setattr(
        cli_module,
        "get_settings",
        lambda: _settings(
            tmp_path, providers=["nvidia", "openrouter"], openrouter_model_id="not-free/model"
        ),
    )
    _mock_hn(_hit("1", "Story"))
    respx.post(NVIDIA_CHAT_URL).mock(return_value=httpx.Response(500))
    openrouter_chat = respx.post(CHAT_URL).mock(return_value=_chat(90))

    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 1
    assert "not in the current free catalog" in result.output
    assert openrouter_chat.call_count == 0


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


@respx.mock
def test_rescan_skips_stored_stories_and_report_keeps_earlier_ones(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))

    _mock_hn(_hit("1", "Old story"))
    chat = respx.post(CHAT_URL).mock(side_effect=[_chat(90)])
    first = runner.invoke(app, ["scan"])
    assert first.exit_code == 0, first.output
    assert chat.call_count == 1

    # second invocation: story 1 again (with new title) plus new story 2
    respx.reset()
    _mock_hn(_hit("1", "Old story renamed"), _hit("2", "New story"))
    chat = respx.post(CHAT_URL).mock(side_effect=[_chat(95)])
    second = runner.invoke(app, ["scan"])

    assert second.exit_code == 0, second.output
    assert chat.call_count == 1  # only the unseen story was scored
    assert "Scored 1/1 stories, 2 useful." in second.output
    assert "Skipped 1 already scored." in second.output
    content = next((tmp_path / "output").glob("news_*.md")).read_text()
    assert "Old story renamed" in content  # scored previously, title refreshed
    assert "New story" in content

    # third invocation scores nothing, yet the report is not emptied
    respx.reset()
    _mock_hn(_hit("1", "Old story renamed"), _hit("2", "New story"))
    chat = respx.post(CHAT_URL).mock(side_effect=[])
    third = runner.invoke(app, ["scan"])
    assert third.exit_code == 0, third.output
    assert chat.call_count == 0
    assert "No new stories to score, 2 useful in feed." in third.output
    assert "Scored 0/0" not in third.output
    content = next((tmp_path / "output").glob("news_*.md")).read_text()
    assert "Old story renamed" in content and "New story" in content


@respx.mock
def test_failed_score_stores_nothing_and_is_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))

    _mock_hn(_hit("1", "First"), _hit("2", "Flaky"))
    # story 1 scores; every candidate then fails for story 2
    calls = iter([_chat(90)])
    respx.post(CHAT_URL).mock(side_effect=lambda request: next(calls, httpx.Response(500)))
    first = runner.invoke(app, ["scan"])
    assert first.exit_code == 0, first.output
    assert "Scored 1/2 stories" in first.output

    respx.reset()
    _mock_hn(_hit("1", "First"), _hit("2", "Flaky"))
    chat = respx.post(CHAT_URL).mock(side_effect=[_chat(85)])
    second = runner.invoke(app, ["scan"])
    assert second.exit_code == 0, second.output
    assert chat.call_count == 1
    assert "Skipped 1 already scored." in second.output


@respx.mock
def test_skipped_story_does_not_count_as_first_story_for_systemic_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))

    _mock_hn(_hit("1", "Stored"))
    respx.post(CHAT_URL).mock(side_effect=[_chat(90)])
    assert runner.invoke(app, ["scan"]).exit_code == 0

    respx.reset()
    _mock_hn(_hit("1", "Stored"), _hit("2", "Needs scoring"))
    respx.post(CHAT_URL).mock(return_value=httpx.Response(500))
    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 1
    assert "systemic failure" in result.output


@respx.mock
def test_scan_skips_story_with_blank_external_id_without_calling_llm(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))

    _mock_hn(_hit(" ", "No id"), _hit("2", "Has id"))
    chat = respx.post(CHAT_URL).mock(side_effect=[_chat(90)])
    result = runner.invoke(app, ["scan"])

    assert result.exit_code == 0, result.output
    assert chat.call_count == 1
    content = next((tmp_path / "output").glob("news_*.md")).read_text()
    assert "Has id" in content and "No id" not in content


@respx.mock
def test_feed_reads_store_without_network_and_honours_threshold(tmp_path, monkeypatch):
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))

    high = _hit("1", "High")
    high.update(url=None)
    del high["num_comments"]  # Ask HN-style: no url, no comment count
    _mock_hn(high, _hit("2", "Mid"), _hit("3", "Low"))
    respx.post(CHAT_URL).mock(side_effect=[_chat(95), _chat(60), _chat(10)])
    assert runner.invoke(app, ["scan"]).exit_code == 0
    report = next((tmp_path / "output").glob("news_*.md"))
    report.unlink()

    respx.reset()  # any HTTP call from here on fails the test
    result = runner.invoke(app, ["feed"])
    assert result.exit_code == 0, result.output
    assert "High" in result.output
    assert "Mid" not in result.output
    assert "openrouter:free/model-a:free" in result.output
    assert "None" not in result.output  # missing url/comments render as "-"
    assert "comments: -" in result.output
    assert not report.exists()  # feed does not write the markdown file

    lowered = runner.invoke(app, ["feed", "--threshold", "50"])
    assert lowered.exit_code == 0, lowered.output
    assert lowered.output.index("High") < lowered.output.index("Mid")
    assert "Low" not in lowered.output


@respx.mock
@pytest.mark.parametrize("command", ["scan", "feed"])
def test_no_database_configured_fails_before_any_network_call(tmp_path, monkeypatch, command):
    # Store.open is not patched here: the real one must reject empty settings.
    monkeypatch.undo()
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))

    result = runner.invoke(app, [command])  # respx.mock: any HTTP call fails the test

    assert result.exit_code == 1
    assert "Database not configured" in result.output


@respx.mock
@pytest.mark.parametrize("command", ["scan", "feed"])
def test_unreachable_database_fails_without_leaking_details(tmp_path, monkeypatch, command):
    def boom(cls, settings):
        raise psycopg.OperationalError("connection to 10.1.2.3 user admin password=sekret failed")

    monkeypatch.setattr(Store, "open", classmethod(boom))
    monkeypatch.setattr(cli_module, "get_settings", lambda: _settings(tmp_path))

    result = runner.invoke(app, [command])

    assert result.exit_code == 1
    assert "Cannot connect to the database" in result.output
    assert "10.1.2.3" not in result.output and "sekret" not in result.output


@respx.mock
@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
def test_scan_end_to_end_against_postgres(tmp_path, monkeypatch, fresh_schema):
    url = fresh_schema
    monkeypatch.undo()  # use the real Store.open
    settings = _settings(tmp_path)
    settings.database_url = url
    monkeypatch.setattr(cli_module, "get_settings", lambda: settings)

    _mock_hn(_hit("1", "Useful"), _hit("2", "Meh"))
    respx.post(CHAT_URL).mock(side_effect=[_chat(95), _chat(10)])
    first = runner.invoke(app, ["scan"])
    assert first.exit_code == 0, first.output
    assert "Scored 2/2 stories, 1 useful." in first.output

    respx.reset()
    _mock_hn(_hit("1", "Useful"), _hit("2", "Meh"))
    chat = respx.post(CHAT_URL).mock(side_effect=[])
    second = runner.invoke(app, ["scan"])
    assert second.exit_code == 0, second.output
    assert chat.call_count == 0
    assert "Skipped 2 already scored." in second.output

    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM ranked_stories").fetchone()[0] == 2


def test_production_flag_switches_to_iam_mode_with_the_radar_schema(direct_settings, monkeypatch):
    direct_settings.database_url = "postgresql://radar_ingestion:pw-123@abc.dsql.eu-west-1.on.aws/postgres"
    seen = {}

    def open_store(settings):
        seen["iam"], seen["schema"] = settings.database_iam, settings.db_schema
        raise typer.Exit(1)

    monkeypatch.setattr(cli_module, "_open_store", open_store)
    result = runner.invoke(app, ["scan", "--production"])

    assert result.exit_code == 1 and seen == {"iam": True, "schema": "radar"}
    assert "abc.dsql.eu-west-1.on.aws" in result.output and "pw-123" not in result.output


@respx.mock
def test_scan_without_the_flag_stays_in_url_mode(direct_settings):
    direct_settings.database_url = "postgresql://radar:radar@127.0.0.1:5433/radar"
    respx.get(ALGOLIA_URL).respond(json={"hits": []})
    result = runner.invoke(app, ["scan"])
    assert result.exit_code == 0, result.exception
    assert direct_settings.database_iam is False and direct_settings.db_schema == "public"


def test_production_flag_requires_database_url(direct_settings, monkeypatch):
    direct_settings.database_url = None
    monkeypatch.setattr(cli_module, "_open_store", lambda s: pytest.fail("no DB call expected"))
    result = runner.invoke(app, ["scan", "--production"])
    assert result.exit_code == 1 and "DATABASE_URL" in result.output
