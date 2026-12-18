from collections.abc import Callable
from typing import Any

import boto3
import psycopg
from psycopg.rows import dict_row

from radar_db.settings import DbSettings

DSQL_ADMIN_USER = "admin"
DSQL_DATABASE = "postgres"
DSQL_PORT = 5432


class ConfigError(RuntimeError):
    """The service is not configured with any database."""


def _dsql_client(region: str | None) -> Any:
    return boto3.client("dsql", region_name=region)


def check_configured(settings: DbSettings) -> None:
    """Fail fast if no database is configured. Opens no connection and makes no
    AWS call, so it is safe to run at startup."""
    if not (settings.database_url or settings.dsql_endpoint):
        raise ConfigError("Set DATABASE_URL (local) or DSQL_ENDPOINT (Aurora DSQL).")


def connect(
    settings: DbSettings,
    dsql_client: Callable[[str | None], Any] = _dsql_client,
) -> psycopg.Connection:
    """Open a connection: plain URL if configured, else Aurora DSQL with a
    short-lived IAM token generated now. The token is never stored or logged."""
    check_configured(settings)
    if settings.database_url:
        return psycopg.connect(settings.database_url, row_factory=dict_row)
    client = dsql_client(settings.dsql_region)
    if settings.dsql_user == DSQL_ADMIN_USER:
        token = client.generate_db_connect_admin_auth_token(
            settings.dsql_endpoint, settings.dsql_region
        )
    else:
        token = client.generate_db_connect_auth_token(
            settings.dsql_endpoint, settings.dsql_region
        )
    return psycopg.connect(
        host=settings.dsql_endpoint,
        port=DSQL_PORT,
        dbname=DSQL_DATABASE,
        user=settings.dsql_user,
        password=token,
        sslmode="require",
        row_factory=dict_row,
    )
