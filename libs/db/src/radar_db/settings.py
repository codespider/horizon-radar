from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class DbSettings(BaseSettings):
    """Connection mode is chosen by what is configured: a plain URL (local
    Postgres) wins; otherwise a DSQL endpoint (IAM token auth). Apps subclass
    this so one set of env vars works for both the API and the scanner."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str | None = None
    # True: DATABASE_URL names an Aurora DSQL cluster and role (postgresql://<role>@<cluster>.dsql.<region>.on.aws/postgres)
    # and the connection uses a short-lived IAM token instead of a password (set by `radar scan --production`).
    database_iam: bool = False
    dsql_endpoint: str | None = None
    # Schema holding ranked_stories (local Docker uses public; DSQL uses radar).
    db_schema: str = "public"
    # "admin" uses the admin token (needs dsql:DbConnectAdmin); any other name is a
    # custom database role and uses the normal token (needs dsql:DbConnect).
    dsql_user: str = "admin"
    # Lambda sets AWS_REGION itself; DSQL_REGION overrides it.
    dsql_region: str | None = Field(
        default=None, validation_alias=AliasChoices("DSQL_REGION", "AWS_REGION")
    )
