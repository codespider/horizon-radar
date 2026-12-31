import logging
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import boto3
import psycopg
from psycopg.rows import dict_row

from radar_db.settings import DbSettings

logger = logging.getLogger(__name__)

DSQL_ADMIN_USER = "admin"
DSQL_DATABASE = "postgres"
DSQL_PORT = 5432

# The whole host: one nonempty cluster label, then .dsql[-suffix].<region>.on.aws.
_DSQL_HOST = re.compile(r"[a-z0-9][a-z0-9-]*\.dsql[a-z-]*\.([a-z0-9-]+)\.on\.aws")


class ConfigError(RuntimeError):
    """The service is not configured with a database."""


def _dsql_client(region: str | None) -> Any:
    return boto3.client("dsql", region_name=region)


def is_dsql_url(url: str) -> bool:
    """True when the URL's host is an Aurora DSQL cluster endpoint."""
    try:
        return bool(_DSQL_HOST.fullmatch(urlsplit(url).hostname or ""))
    except ValueError:
        return False


def _caller_identity() -> str:
    """The AWS identity that signs the token, to show which principal needs the IAM-to-role mapping.
    Best effort, only called after a failed connect; never raises."""
    try:
        return str(boto3.client("sts").get_caller_identity()["Arn"])
    except Exception as exc:  # noqa: BLE001 - diagnostics must not mask the real error
        return f"unknown ({type(exc).__name__})"


def check_configured(settings: DbSettings) -> None:
    """Fail fast if no database is configured. Opens no connection and makes no
    AWS call, so it is safe to run at startup."""
    if not settings.database_url:
        raise ConfigError("Set DATABASE_URL (a Postgres URL, or an Aurora DSQL URL such as postgresql://<role>@<cluster>.dsql.<region>.on.aws/postgres).")


def dsql_target(url: str) -> tuple[str, int, str, str, str]:
    """Cluster host, port, database, role and region from a DSQL DATABASE_URL. A password
    in the URL is ignored. Errors never echo the URL (it may carry a password)."""
    try:
        parts = urlsplit(url)
        host, port, user = parts.hostname or "", parts.port or DSQL_PORT, parts.username or ""
    except ValueError:
        raise ConfigError("DATABASE_URL is not a valid URL") from None
    if parts.scheme not in ("postgres", "postgresql"):
        raise ConfigError("DATABASE_URL must be a postgresql:// URL")
    found = _DSQL_HOST.fullmatch(host)
    if not found:
        raise ConfigError("DATABASE_URL is not an Aurora DSQL cluster (<id>.dsql.<region>.on.aws)")
    if not user:
        raise ConfigError("An Aurora DSQL DATABASE_URL must name the database role (postgresql://<role>@<cluster>/postgres)")
    return host, port, parts.path.lstrip("/") or DSQL_DATABASE, user, found.group(1)


def connect(
    settings: DbSettings,
    dsql_client: Callable[[str | None], Any] = _dsql_client,
) -> psycopg.Connection:
    """Open a connection to DATABASE_URL. A DSQL cluster URL uses an IAM token generated
    now (any password in the URL is ignored); anything else is a plain Postgres URL.
    The token is never stored or logged."""
    check_configured(settings)
    url = settings.database_url
    assert url is not None
    if not is_dsql_url(url):
        return psycopg.connect(url, row_factory=dict_row)
    host, port, dbname, user, region = dsql_target(url)
    client = dsql_client(region)
    make_token = (
        client.generate_db_connect_admin_auth_token
        if user == DSQL_ADMIN_USER
        else client.generate_db_connect_auth_token
    )
    try:
        token = make_token(host, region)
    except Exception as exc:
        logger.warning("DSQL sign-in failed before connecting (role %s, region %s): %s", user, region, type(exc).__name__)
        raise
    try:
        return psycopg.connect(
            host=host,
            port=port,
            dbname=dbname,
            user=user,
            password=token,
            sslmode="require",
            row_factory=dict_row,
        )
    except psycopg.Error as exc:
        # A rejected login usually means this AWS identity is not mapped to the role
        # (`AWS IAM GRANT <role> TO '<arn>'`) or lacks dsql:DbConnect. Never log the token.
        logger.warning(
            "DSQL connect failed: host=%s db=%s role=%s region=%s aws_identity=%s: %s: %s",
            host, dbname, user, region, _caller_identity(), type(exc).__name__, exc,
        )
        raise
