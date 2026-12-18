from functools import lru_cache

from radar_db import DbSettings


class Settings(DbSettings):
    """DB connection fields come from radar_db. The threshold decides which
    stored stories the feed shows (score >= threshold); keep it in step with
    radar's `score_threshold` if you want the web view to match `radar feed`."""

    score_threshold: int = 50


@lru_cache
def get_settings() -> Settings:
    return Settings()
