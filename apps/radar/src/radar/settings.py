from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

PACKAGE_DIR = Path(__file__).resolve().parent
APP_DIR = PACKAGE_DIR.parents[1]
REPO_ROOT = APP_DIR.parents[1]

DEFAULT_ENV_PATH = REPO_ROOT / ".env"
DEFAULT_TOML_PATH = APP_DIR / "config" / "settings.toml"
DEFAULT_PROMPT_PATH = APP_DIR / "config" / "prompt.md"


ProviderName = Literal["nvidia", "openrouter"]
HackerNewsBackend = Literal["algolia", "rss"]


class RadarConfig(BaseModel):
    score_threshold: int
    story_limit: int


class HackerNewsConfig(BaseModel):
    enabled: bool
    backend: HackerNewsBackend
    base_url: str


class SourcesConfig(BaseModel):
    hackernews: HackerNewsConfig


class LLMProviderConfig(BaseModel):
    base_url: str
    # Manually curated, tried in order. Required non-empty — an enabled
    # provider with no models would otherwise silently contribute nothing
    # to the candidate chain instead of failing loudly at settings load.
    models: list[str] = Field(min_length=1)


class LLMConfig(BaseModel):
    # Tried in order; falls to the next provider once the current one's
    # candidates (its curated models, plus for openrouter its live free
    # catalog) are exhausted — see evaluator.py and PRD §5.2.
    provider_order: list[ProviderName] = Field(min_length=1)
    nvidia: LLMProviderConfig
    openrouter: LLMProviderConfig


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_PATH,
        env_file_encoding="utf-8",
        toml_file=DEFAULT_TOML_PATH,
        extra="ignore",
    )

    # Secrets — from .env / env var only, never from the checked-in TOML.
    # SecretStr means print(settings), repr(settings), logging it, and
    # model_dump(mode="json") all show "**********" instead of the real
    # value — call .get_secret_value() explicitly where the raw key is
    # actually needed (only in each provider client's construction).
    openrouter_api_key: SecretStr
    nvidia_api_key: SecretStr

    # Non-secret config — no fallback defaults here on purpose.
    # config/settings.toml is the single source of truth for these; a
    # code-level default would silently drift from it (it already had:
    # this used to default to a model id that's no longer free). Missing
    # from the TOML should be a loud validation error, not a stale fallback.
    radar: RadarConfig
    sources: SourcesConfig
    llm: LLMConfig

    # These intentionally keep code defaults — see config/settings.toml's
    # comment on why they're not meant to live there.
    output_dir: Path = Path("output")
    db_path: Path = Path("data/radar.sqlite")
    prompt_path: Path = DEFAULT_PROMPT_PATH

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            TomlConfigSettingsSource(settings_cls),
            file_secret_settings,
        )


def get_settings() -> Settings:
    return Settings()
