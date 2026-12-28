import os
from pathlib import Path

import httpx
import psycopg
import pytest
import respx
from fakes import FakeStoryRepository
from helpers import CHAT_URL, _chat, _hit, _mock_hn, _settings, _settings_kwargs

import radar.lambda_handler as lh
from radar.scan import ScanError
from radar.settings import Settings
from radar.store import Store


@pytest.fixture
def repo(monkeypatch):
    repo = FakeStoryRepository()
    monkeypatch.setattr(Store, "open", classmethod(lambda cls, settings: cls(repo)))
    return repo


@pytest.fixture
def settings(tmp_path, monkeypatch):
    s = _settings(tmp_path)
    monkeypatch.setattr(lh, "get_settings", lambda **kw: s)
    return s


@respx.mock
def test_scan_returns_summary_and_writes_nothing_else(repo, settings, tmp_path):
    _mock_hn(_hit("1", "Useful"), _hit("2", "Meh"))
    respx.post(CHAT_URL).mock(side_effect=[_chat(95), _chat(10)])

    result = lh.handler({}, None)

    assert result == {
        "scored": 2, "attempted": 2, "skipped": 0, "useful": 1,
        "models_used": ["openrouter:free/model-a:free"],
    }
    assert len(repo.rows) == 2
    assert not settings.output_dir.exists()  # no markdown report on Lambda


@respx.mock
def test_rerun_skips_stored_stories_without_model_calls(repo, settings):
    _mock_hn(_hit("1", "Useful"))
    respx.post(CHAT_URL).mock(side_effect=[_chat(95)])
    lh.handler({}, None)

    respx.reset()
    _mock_hn(_hit("1", "Useful"))
    chat = respx.post(CHAT_URL).mock(side_effect=[])
    result = lh.handler({}, None)

    assert chat.call_count == 0
    assert (result["scored"], result["skipped"]) == (0, 1)
    assert len(repo.rows) == 1


@respx.mock
def test_systemic_failure_fails_the_invocation(repo, settings):
    _mock_hn(_hit("1", "First"))
    respx.post(CHAT_URL).mock(return_value=httpx.Response(500))
    with pytest.raises(ScanError, match="systemic failure"):
        lh.handler({}, None)


@respx.mock
def test_one_flaky_story_does_not_fail_the_invocation(repo, settings):
    _mock_hn(_hit("1", "First"), _hit("2", "Flaky"))
    calls = iter([_chat(90)])
    respx.post(CHAT_URL).mock(side_effect=lambda request: next(calls, httpx.Response(500)))

    result = lh.handler({}, None)

    assert (result["scored"], result["attempted"]) == (1, 2)
    assert len(repo.rows) == 1  # nothing stored for the flaky story


@respx.mock
def test_no_database_configured_fails_before_any_http_call(settings, monkeypatch):
    monkeypatch.undo()  # keep the real Store.open
    monkeypatch.setattr(lh, "get_settings", lambda **kw: settings)

    with pytest.raises(ScanError, match="Database not configured"):
        lh.handler({}, None)  # respx.mock fails the test on any HTTP call


@respx.mock
def test_unreachable_database_fails_without_leaking_details(settings, monkeypatch):
    def boom(cls, s):
        raise psycopg.OperationalError("connection to 10.1.2.3 user admin password=sekret failed")

    monkeypatch.setattr(Store, "open", classmethod(boom))

    with pytest.raises(ScanError) as err:
        lh.handler({}, None)
    assert "10.1.2.3" not in str(err.value) and "sekret" not in str(err.value)
    assert err.value.__cause__ is None and err.value.__suppress_context__


@respx.mock
def test_dry_run_makes_no_connection_or_network_call(settings, monkeypatch):
    def fail(cls, s):
        raise AssertionError("dry run must not open the database")

    monkeypatch.setattr(Store, "open", classmethod(fail))
    settings.database_url = "postgresql://x/y"

    assert lh.handler({"dry_run": True}, None) == {"dry_run": True, "ok": True}


@respx.mock
def test_dry_run_fails_without_database_config(settings):
    with pytest.raises(ScanError, match="Database not configured"):
        lh.handler({"dry_run": True}, None)


@respx.mock
def test_dry_run_fails_when_prompt_is_missing(settings):
    settings.database_url = "postgresql://x/y"
    settings.prompt_path = Path(settings.prompt_path).with_name("nope.md")
    with pytest.raises(ScanError, match="nope.md"):
        lh.handler({"dry_run": True}, None)


@respx.mock
def test_no_eligible_api_key_names_the_setting_and_leaks_no_value(tmp_path, monkeypatch):
    monkeypatch.delenv("RADAR_SSM_PREFIX", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    kwargs = _settings_kwargs(tmp_path, providers=["nvidia"])
    del kwargs["nvidia_api_key"]
    kwargs["openrouter_api_key"] = "or-secret-value"
    kwargs["database_url"] = "postgresql://user:db-secret@host/db"
    monkeypatch.setattr(lh, "get_settings", lambda **kw: Settings(_env_file=None, **kwargs, **kw))

    with pytest.raises(ScanError) as err:
        lh.handler({"dry_run": True}, None)

    message = str(err.value)
    assert "NVIDIA_API_KEY" in message
    assert "or-secret-value" not in message and "db-secret" not in message


@respx.mock
@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set")
def test_handler_against_postgres(tmp_path, monkeypatch):
    url = os.environ["TEST_DATABASE_URL"]
    schema = Path(__file__).parents[3] / "libs" / "db" / "sql" / "schema.sql"
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS ranked_stories")
        conn.execute(schema.read_text())
    s = _settings(tmp_path)
    s.database_url = url
    monkeypatch.setattr(lh, "get_settings", lambda **kw: s)

    _mock_hn(_hit("1", "Useful"), _hit("2", "Meh"))
    respx.post(CHAT_URL).mock(side_effect=[_chat(95), _chat(10)])
    first = lh.handler({}, None)
    assert (first["scored"], first["useful"]) == (2, 1)

    respx.reset()
    _mock_hn(_hit("1", "Useful"), _hit("2", "Meh"))
    chat = respx.post(CHAT_URL).mock(side_effect=[])
    second = lh.handler({}, None)
    assert chat.call_count == 0 and second["skipped"] == 2

    with psycopg.connect(url) as conn:
        assert conn.execute("SELECT count(*) FROM ranked_stories").fetchone()[0] == 2


# --- runtime settings from SSM ---------------------------------------------

PREFIX = "/codespider/radar/ingestion"
OR_PARAM = f"{PREFIX}/openrouter-api-key"
NV_PARAM = f"{PREFIX}/nvidia-api-key"
OA_PARAM = f"{PREFIX}/openai-api-key"
AN_PARAM = f"{PREFIX}/anthropic-api-key"
DB_PARAM = f"{PREFIX}/database-url"


class FakeSsm:
    def __init__(self, values=None, error=None):
        self.values = values if values is not None else {
            OR_PARAM: "or-ssm-secret",
            NV_PARAM: "nv-ssm-secret",
            DB_PARAM: "postgresql://db.internal/radar",
        }
        self.error = error
        self.calls = []

    def get_parameters(self, Names, WithDecryption):
        self.calls.append((list(Names), WithDecryption))
        if self.error:
            raise self.error
        return {"Parameters": [{"Name": n, "Value": self.values[n]} for n in Names if n in self.values]}


@pytest.fixture
def ssm(tmp_path, monkeypatch):
    """Settings built like production: keys only from init overrides (SSM), none in env."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("DSQL_ENDPOINT", raising=False)
    monkeypatch.setenv("RADAR_SSM_PREFIX", PREFIX)
    kwargs = _settings_kwargs(tmp_path)
    del kwargs["openrouter_api_key"], kwargs["nvidia_api_key"]
    kwargs["database_url"] = "postgresql://x/y"
    seen = {}

    def get_settings(**overrides):
        seen.update(overrides)
        return Settings(_env_file=None, **{**kwargs, **overrides})

    monkeypatch.setattr(lh, "get_settings", get_settings)
    fake = FakeSsm()
    monkeypatch.setattr(lh, "_ssm_client", lambda: fake)
    fake.seen = seen
    fake.settings_kwargs = kwargs
    return fake


def test_keys_are_fetched_from_ssm_with_decryption(ssm):
    ssm.values.update({OA_PARAM: "oa-ssm-secret", AN_PARAM: "an-ssm-secret"})
    assert lh.handler({"dry_run": True}, None) == {"dry_run": True, "ok": True}
    assert ssm.calls == [([OR_PARAM, NV_PARAM, OA_PARAM, AN_PARAM, DB_PARAM], True)]
    assert ssm.seen == {
        "openrouter_api_key": "or-ssm-secret", "nvidia_api_key": "nv-ssm-secret",
        "openai_api_key": "oa-ssm-secret", "anthropic_api_key": "an-ssm-secret",
        "database_url": "postgresql://db.internal/radar",
    }


def test_env_var_wins_over_ssm(ssm, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "from-env")
    monkeypatch.setenv("OPENAI_API_KEY", "also-from-env")
    monkeypatch.setenv("DATABASE_URL", "postgresql://env.internal/radar")
    ssm.settings_kwargs.pop("database_url")
    lh.handler({"dry_run": True}, None)
    assert ssm.calls == [([NV_PARAM, AN_PARAM], True)]
    assert "openrouter_api_key" not in ssm.seen
    assert "openai_api_key" not in ssm.seen
    assert "database_url" not in ssm.seen
    assert lh._load_settings().database_url == "postgresql://env.internal/radar"


def test_blank_database_url_env_falls_back_to_ssm(ssm, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "  ")
    ssm.settings_kwargs.pop("database_url")

    settings = lh._load_settings()

    assert settings.database_url == "postgresql://db.internal/radar"
    assert DB_PARAM in ssm.calls[0][0]
    assert ssm.seen["database_url"] == "postgresql://db.internal/radar"


@pytest.mark.parametrize("database_value", [None, "   "])
def test_missing_or_blank_database_url_uses_dsql_when_configured(ssm, monkeypatch, database_value):
    ssm.settings_kwargs.pop("database_url")
    ssm.settings_kwargs.pop("dsql_endpoint")
    ssm.values = {OR_PARAM: "or-ssm-secret"}
    if database_value is not None:
        ssm.values[DB_PARAM] = database_value
    monkeypatch.setenv("DSQL_ENDPOINT", "cluster.dsql.us-east-1.on.aws")

    assert lh.handler({"dry_run": True}, None) == {"dry_run": True, "ok": True}


@pytest.mark.parametrize("database_value", [None, "   "])
def test_missing_or_blank_database_url_without_dsql_fails(ssm, database_value):
    ssm.settings_kwargs.pop("database_url")
    ssm.values = {OR_PARAM: "or-ssm-secret"}
    if database_value is not None:
        ssm.values[DB_PARAM] = database_value

    with pytest.raises(ScanError, match="Database not configured"):
        lh.handler({"dry_run": True}, None)


def test_no_ssm_call_without_prefix(ssm, monkeypatch):
    monkeypatch.delenv("RADAR_SSM_PREFIX")
    monkeypatch.setenv("OPENROUTER_API_KEY", "k1")
    monkeypatch.setenv("NVIDIA_API_KEY", "k2")
    monkeypatch.setattr(lh, "_ssm_client", lambda: pytest.fail("no SSM client without a prefix"))
    assert lh.handler({"dry_run": True}, None)["ok"] is True


def test_trailing_slash_in_prefix_is_tolerated(ssm, monkeypatch):
    monkeypatch.setenv("RADAR_SSM_PREFIX", PREFIX + "/")
    lh.handler({"dry_run": True}, None)
    assert ssm.calls[0][0] == [OR_PARAM, NV_PARAM, OA_PARAM, AN_PARAM, DB_PARAM]


@pytest.mark.parametrize(
    ("provider", "parameter", "field"),
    [("openrouter", OR_PARAM, "openrouter_api_key"), ("nvidia", NV_PARAM, "nvidia_api_key")],
)
def test_missing_provider_parameters_do_not_block_the_configured_provider(ssm, provider, parameter, field):
    ssm.settings_kwargs["llm"]["provider_order"] = [provider]
    ssm.values = {parameter: "provider-ssm-secret"}

    assert lh.handler({"dry_run": True}, None)["ok"] is True
    assert ssm.seen == {field: "provider-ssm-secret"}


@pytest.mark.parametrize(
    ("provider", "env_var", "parameter", "field"),
    [
        ("openrouter", "OPENROUTER_API_KEY", OR_PARAM, "openrouter_api_key"),
        ("nvidia", "NVIDIA_API_KEY", NV_PARAM, "nvidia_api_key"),
    ],
)
def test_blank_provider_env_var_falls_back_to_ssm(ssm, monkeypatch, provider, env_var, parameter, field):
    ssm.settings_kwargs["llm"]["provider_order"] = [provider]
    ssm.values = {parameter: "provider-ssm-secret"}
    monkeypatch.setenv(env_var, "  ")

    assert lh.handler({"dry_run": True}, None)["ok"] is True
    assert parameter in ssm.calls[0][0]
    assert ssm.seen == {field: "provider-ssm-secret"}


def test_no_parameters_or_env_keys_fails_cleanly(ssm):
    ssm.values = {}
    with pytest.raises(ScanError) as err:
        lh.handler({"dry_run": True}, None)
    assert "OPENROUTER_API_KEY" in str(err.value)


@respx.mock
def test_dry_run_with_only_openai_from_ssm(ssm, monkeypatch):
    ssm.values = {OA_PARAM: "oa-ssm-secret"}
    monkeypatch.setattr(lh, "get_settings", lambda **kw: Settings(_env_file=None, database_url="postgresql://x/y", **kw))
    assert lh.handler({"dry_run": True}, None)["ok"] is True


def test_access_denied_fails_with_the_error_code_only(ssm):
    from botocore.exceptions import ClientError

    ssm.error = ClientError({"Error": {"Code": "AccessDeniedException", "Message": "arn:aws:ssm:x secret-detail"}}, "GetParameters")
    with pytest.raises(ScanError) as err:
        lh.handler({}, None)
    assert "AccessDeniedException" in str(err.value)
    assert "secret-detail" not in str(err.value) and err.value.__suppress_context__


@respx.mock
def test_ssm_failure_happens_before_any_http_or_database_call(ssm, monkeypatch):
    from botocore.exceptions import EndpointConnectionError

    ssm.error = EndpointConnectionError(endpoint_url="https://ssm.example")
    monkeypatch.setattr(Store, "open", classmethod(lambda cls, s: pytest.fail("no DB call")))
    with pytest.raises(ScanError, match="Cannot read configuration from SSM"):
        lh.handler({}, None)  # respx.mock fails the test on any HTTP call


def test_keys_never_reach_the_logs(ssm, caplog):
    caplog.set_level("DEBUG")
    lh.handler({"dry_run": True}, None)
    assert "or-ssm-secret" not in caplog.text and "nv-ssm-secret" not in caplog.text


# --- dry run with the database check ----------------------------------------


@respx.mock
def test_check_db_verifies_access_without_provider_calls(repo, settings):
    settings.database_url = "postgresql://x/y"

    result = lh.handler({"dry_run": True, "check_db": True}, None)

    assert result == {"dry_run": True, "ok": True, "db_checked": True}
    assert repo.rows == {}  # respx.mock fails the test on any HTTP call


@respx.mock
def test_check_db_privilege_failure_names_the_error_type_only(repo, settings):
    settings.database_url = "postgresql://x/y"
    repo.check_error = psycopg.errors.InsufficientPrivilege(
        'permission denied for table ranked_stories user=radar_app password=sekret'
    )

    with pytest.raises(ScanError) as err:
        lh.handler({"dry_run": True, "check_db": True}, None)

    message = str(err.value)
    assert "InsufficientPrivilege" in message and "INSERT" in message
    assert "sekret" not in message and "radar_app" not in message


@respx.mock
def test_check_db_unreachable_database_fails_cleanly(settings, monkeypatch):
    settings.database_url = "postgresql://x/y"

    def boom(cls, s):
        raise psycopg.OperationalError("connection to 10.1.2.3 password=sekret failed")

    monkeypatch.setattr(Store, "open", classmethod(boom))
    with pytest.raises(ScanError) as err:
        lh.handler({"dry_run": True, "check_db": True}, None)
    assert "10.1.2.3" not in str(err.value) and "sekret" not in str(err.value)


def test_check_db_false_or_absent_never_opens_the_database(settings, monkeypatch):
    settings.database_url = "postgresql://x/y"
    monkeypatch.setattr(Store, "open", classmethod(lambda cls, s: pytest.fail("no DB without check_db")))
    assert lh.handler({"dry_run": True, "check_db": False}, None) == {"dry_run": True, "ok": True}
    assert lh.handler({"dry_run": True}, None) == {"dry_run": True, "ok": True}
