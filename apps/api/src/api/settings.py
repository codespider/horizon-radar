import os
from functools import lru_cache
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from radar_db import ConfigError, DbSettings


class Settings(DbSettings):
    """DB connection fields come from radar_db. The threshold decides which
    stored stories the feed shows (score >= threshold); keep it in step with
    radar's `score_threshold` if you want the web view to match `radar feed`."""

    score_threshold: int = 50


def _ssm_client() -> Any:
    return boto3.client("ssm")


def _database_url_from_ssm() -> str | None:
    """With RADAR_SSM_PREFIX set and no nonblank DATABASE_URL in the environment, read
    `<prefix>/DATABASE_URL` (a SecureString) from SSM Parameter Store. A missing or blank
    parameter gives None, so startup then fails with the usual "Set DATABASE_URL" error.
    Errors name the AWS error code only, never a value."""
    prefix = os.environ.get("RADAR_SSM_PREFIX")
    if not prefix or os.environ.get("DATABASE_URL", "").strip():
        return None
    name = f"{prefix.rstrip('/')}/DATABASE_URL"
    try:
        response = _ssm_client().get_parameter(Name=name, WithDecryption=True)
    except ClientError as exc:
        code = exc.response["Error"]["Code"]
        if code == "ParameterNotFound":
            return None
        raise ConfigError(f"Cannot read DATABASE_URL from SSM ({code})") from None
    except BotoCoreError as exc:
        raise ConfigError(f"Cannot read DATABASE_URL from SSM ({type(exc).__name__})") from None
    return str(response["Parameter"]["Value"]).strip() or None


@lru_cache
def get_settings() -> Settings:
    # Cached, so the parameter is read once per Lambda container (a failure is not cached).
    url = _database_url_from_ssm()
    return Settings(database_url=url) if url else Settings()
