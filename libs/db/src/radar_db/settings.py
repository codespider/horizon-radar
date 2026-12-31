from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DbSettings(BaseSettings):
    """One setting names the database: DATABASE_URL. A plain URL is local Postgres;
    a URL whose host is an Aurora DSQL cluster (<id>.dsql.<region>.on.aws) connects
    with a short-lived IAM token instead of a password (see radar_db.db). Apps subclass
    this so the same variable works for the API and the scanner."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str | None = None
    # Override for the schema holding ranked_stories. Unset: `radar` on DSQL, `public` otherwise.
    db_schema: str | None = None

    @field_validator("database_url", mode="before")
    @classmethod
    def _blank_url_is_unset(cls, value: object) -> object:
        # A whitespace-only value must not count as configured (libpq would read it as an empty
        # connection string and fall back to a default local connection).
        if isinstance(value, str):
            return value.strip() or None
        return value

    @property
    def schema_name(self) -> str:
        if self.db_schema:
            return self.db_schema
        from radar_db.db import is_dsql_url

        return "radar" if self.database_url and is_dsql_url(self.database_url) else "public"
