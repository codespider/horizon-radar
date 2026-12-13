from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Connection mode is chosen by what is configured: a plain URL (local
    Postgres) wins; otherwise a DSQL endpoint (IAM token auth)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str | None = None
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
