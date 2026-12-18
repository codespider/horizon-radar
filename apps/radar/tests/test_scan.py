import httpx
import pytest
import respx
from fakes import FakeStoryRepository
from helpers import CHAT_URL, _chat, _hit, _mock_hn, _settings

from radar.scan import ScanError, prompt_version, run_scan
from radar.store import Store


@respx.mock
def test_summary_counts_and_no_report_without_report_dir(tmp_path):
    store = Store(FakeStoryRepository())
    _mock_hn(_hit("1", "Useful"), _hit("2", "Meh"))
    respx.post(CHAT_URL).mock(side_effect=[_chat(95), _chat(10)])

    summary = run_scan(_settings(tmp_path), store, report_dir=None)

    assert (summary.scored, summary.attempted, summary.skipped, summary.useful) == (2, 2, 0, 1)
    assert summary.models_used == ["openrouter:free/model-a:free"]
    assert summary.report_path is None
    assert not (tmp_path / "output").exists()


@respx.mock
def test_scored_rows_record_the_prompt_version(tmp_path):
    repo = FakeStoryRepository()
    _mock_hn(_hit("1", "Useful"))
    respx.post(CHAT_URL).mock(side_effect=[_chat(95)])

    run_scan(_settings(tmp_path), Store(repo), report_dir=None)

    # helpers._settings writes the prompt text "system prompt"
    assert [r.prompt_version for r in repo.rows.values()] == [prompt_version("system prompt")]


def test_prompt_version_is_stable_short_and_changes_with_the_text():
    assert prompt_version("a") == prompt_version("a")
    assert len(prompt_version("a")) == 12
    assert prompt_version("a") != prompt_version("a ")


@respx.mock
def test_rerun_counts_skipped_and_writes_report_when_asked(tmp_path):
    store = Store(FakeStoryRepository())
    settings = _settings(tmp_path)
    _mock_hn(_hit("1", "Useful"))
    respx.post(CHAT_URL).mock(side_effect=[_chat(95)])
    run_scan(settings, store, report_dir=None)

    respx.reset()
    _mock_hn(_hit("1", "Useful"))
    chat = respx.post(CHAT_URL).mock(side_effect=[])
    summary = run_scan(settings, store, report_dir=settings.output_dir)

    assert (summary.scored, summary.attempted, summary.skipped, summary.useful) == (0, 0, 1, 1)
    assert chat.call_count == 0
    assert summary.report_path is not None and summary.report_path.exists()


@respx.mock
def test_systemic_failure_raises_scan_error(tmp_path):
    store = Store(FakeStoryRepository())
    _mock_hn(_hit("1", "First"))
    respx.post(CHAT_URL).mock(return_value=httpx.Response(500))

    with pytest.raises(ScanError, match="systemic failure"):
        run_scan(_settings(tmp_path), store, report_dir=None)


@respx.mock
def test_stale_free_model_raises_scan_error(tmp_path):
    store = Store(FakeStoryRepository())
    _mock_hn(_hit("1", "First"))

    with pytest.raises(ScanError, match="not in the current free catalog"):
        run_scan(_settings(tmp_path, openrouter_model_id="gone/model:free"), store, report_dir=None)
