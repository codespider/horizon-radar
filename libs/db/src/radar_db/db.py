import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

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


_DSQL_HOST = re.compile(r"\.dsql[a-z-]*\.([a-z0-9-]+)\.on\.aws\Z")


def _dsql_target(url: str, region: str | None) -> tuple[str, int, str, str, str | None]:
    """Cluster host, port, database, role and region from a DATABASE_URL in IAM mode. A password
    in the URL is ignored. Errors never echo the URL (it may carry a password)."""
    try:
        parts = urlsplit(url)
        host, port, user = parts.hostname or "", parts.port or DSQL_PORT, parts.username or ""
    except ValueError:
        raise ConfigError("DATABASE_URL is not a valid URL") from None
    if parts.scheme not in ("postgres", "postgresql"):
        raise ConfigError("DATABASE_URL must be a postgresql:// URL")
    found = _DSQL_HOST.search(host)
    if not found:
        raise ConfigError("Production mode needs DATABASE_URL to point at an Aurora DSQL cluster (<id>.dsql.<region>.on.aws)")
    if not user:
        raise ConfigError("Production mode needs DATABASE_URL to name the database role (postgresql://<role>@<cluster>/postgres)")
    return host, port, parts.path.lstrip("/") or DSQL_DATABASE, user, region or found.group(1)


def connect(
    settings: DbSettings,
    dsql_client: Callable[[str | None], Any] = _dsql_client,
) -> psycopg.Connection:
    """Open a connection: plain URL if configured, else Aurora DSQL with a
    short-lived IAM token generated now. The token is never stored or logged."""
    check_configured(settings)
    if settings.database_url and settings.database_iam:
        host, port, dbname, user, region = _dsql_target(settings.database_url, settings.dsql_region)
        client = dsql_client(region)
        make_token = (
            client.generate_db_connect_admin_auth_token
            if user == DSQL_ADMIN_USER
            else client.generate_db_connect_auth_token
        )
        return psycopg.connect(
            host=host,
            port=port,
            dbname=dbname,
            user=user,
            password=make_token(host, region),
            sslmode="verify-full",
            row_factory=dict_row,
        )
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
