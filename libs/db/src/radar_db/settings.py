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

    @property
    def schema_name(self) -> str:
        if self.db_schema:
            return self.db_schema
        from radar_db.db import is_dsql_url

        return "radar" if self.database_url and is_dsql_url(self.database_url) else "public"
