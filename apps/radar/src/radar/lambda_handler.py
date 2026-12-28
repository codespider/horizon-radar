"""AWS Lambda entrypoint: one invocation runs one scan and stores the results.

The database is the output (no markdown report). Any exception fails the
invocation so the scheduler / CloudWatch show it; error messages are built here
from field names and exception types only, never from values, so no key,
password or token can reach the logs."""

import logging
import os
from typing import Any

import boto3
import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import ValidationError

from radar.scan import ScanError, check_scan_config, run_scan
from radar.settings import Settings, get_settings
from radar.store import Store
from radar_db import ConfigError, check_configured

logger = logging.getLogger(__name__)


# Settings field -> (env var that wins, SSM parameter suffix under RADAR_SSM_PREFIX)
_SSM_SETTINGS = {
    "openrouter_api_key": ("OPENROUTER_API_KEY", "openrouter-api-key"),
    "nvidia_api_key": ("NVIDIA_API_KEY", "nvidia-api-key"),
    "openai_api_key": ("OPENAI_API_KEY", "openai-api-key"),
    "anthropic_api_key": ("ANTHROPIC_API_KEY", "anthropic-api-key"),
    "database_url": ("DATABASE_URL", "database-url"),
}


def _ssm_client() -> Any:
    return boto3.client("ssm")


def _settings_from_ssm() -> dict[str, str]:
    """Fetch keys and a database URL not set as nonblank env vars from SecureStrings
    under RADAR_SSM_PREFIX, in one request. Missing parameters are optional.
    No prefix, no SSM call. Request errors name the AWS error code, never a value."""
    prefix = os.environ.get("RADAR_SSM_PREFIX")
    if not prefix:
        return {}
    wanted = {
        field: f"{prefix.rstrip('/')}/{suffix}"
        for field, (env_var, suffix) in _SSM_SETTINGS.items()
        if not os.environ.get(env_var, "").strip()
    }
    if not wanted:
        return {}
    try:
        response = _ssm_client().get_parameters(Names=list(wanted.values()), WithDecryption=True)
    except (BotoCoreError, ClientError) as exc:
        code = exc.response["Error"]["Code"] if isinstance(exc, ClientError) else type(exc).__name__
        raise ScanError(f"Cannot read configuration from SSM ({code})") from None
    values = {p["Name"]: p["Value"] for p in response.get("Parameters", [])}
    return {field: values[name] for field, name in wanted.items() if name in values}


def _load_settings() -> Settings:
    overrides = _settings_from_ssm()  # before any source, provider or database call
    try:
        settings = get_settings(**overrides)
        if settings.database_url is not None and not settings.database_url.strip():
            settings.database_url = None
        return settings
    except ValidationError as exc:
        # pydantic's own message echoes the raw input values (possibly the other
        # API key), so report only which settings are missing or invalid.
        fields = sorted({".".join(str(part) for part in err["loc"]) for err in exc.errors()})
        raise ScanError(f"Invalid or missing settings: {', '.join(fields)}") from None


def _dry_run(settings: Settings, check_db: bool) -> dict[str, Any]:
    """Validate configuration. With check_db, also connect and verify the role's
    privileges (changes nothing). Never calls a source or provider."""
    try:
        check_configured(settings)
    except ConfigError as exc:
        raise ScanError(f"Database not configured: {exc}") from None
    try:
        settings.prompt_path.read_text()
    except OSError:
        raise ScanError(f"Cannot read the prompt file {settings.prompt_path.name}") from None
    if not check_db:
        return {"dry_run": True, "ok": True}
    store = _open_store(settings)
    try:
        store.check_access()
    except psycopg.Error as exc:
        raise ScanError(
            f"Database access check failed ({type(exc).__name__}): the role needs "
            "SELECT, INSERT and UPDATE on ranked_stories"
        ) from None
    finally:
        store.close()
    return {"dry_run": True, "ok": True, "db_checked": True}


def _open_store(settings: Settings) -> Store:
    try:
        return Store.open(settings)
    except ConfigError as exc:
        raise ScanError(f"Database not configured: {exc}") from None
    except psycopg.Error as exc:
        raise ScanError(f"Cannot connect to the database ({type(exc).__name__})") from None


def handler(event: dict[str, Any] | None, context: Any) -> dict[str, Any]:
    logging.getLogger().setLevel(logging.INFO)
    settings = _load_settings()
    check_scan_config(settings)

    event = event or {}
    if event.get("dry_run") is True:
        return _dry_run(settings, check_db=event.get("check_db") is True)

    store = _open_store(settings)  # fails before any source or provider call
    try:
        summary = run_scan(settings, store, report_dir=None)
    finally:
        store.close()

    logger.info("scan finished: %s", summary.model_dump(mode="json", exclude={"report_path"}))
    return summary.model_dump(mode="json", exclude={"report_path"})
