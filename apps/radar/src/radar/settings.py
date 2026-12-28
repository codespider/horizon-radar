import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from radar_db import DbSettings

PACKAGE_DIR = Path(__file__).resolve().parent


def find_repo_root(start: Path) -> Path | None:
    """The monorepo root above `start` (the uv workspace pyproject), or None when
    the package is installed elsewhere, e.g. in a Lambda zip."""
    for parent in start.parents:
        pyproject = parent / "pyproject.toml"
        if pyproject.is_file() and "[tool.uv.workspace]" in pyproject.read_text():
            return parent
    return None


def resolve_config_dir(package_dir: Path, override: str | None) -> Path:
    """RADAR_CONFIG_DIR if set; else `config/` beside the package (the Lambda zip
    layout); else the monorepo's apps/radar/config."""
    if override:
        return Path(override)
    beside = package_dir.parent / "config"
    if beside.is_dir():
        return beside
    return package_dir.parent.parent / "config"


REPO_ROOT = find_repo_root(PACKAGE_DIR)
CONFIG_DIR = resolve_config_dir(PACKAGE_DIR, os.environ.get("RADAR_CONFIG_DIR"))

DEFAULT_ENV_PATH = REPO_ROOT / ".env" if REPO_ROOT else None
DEFAULT_TOML_PATH = CONFIG_DIR / "settings.toml"
DEFAULT_PROMPT_PATH = CONFIG_DIR / "prompt.md"


ProviderName = Literal["openai", "anthropic", "nvidia", "openrouter"]
HackerNewsBackend = Literal["algolia", "rss"]


class NonSecretTomlSettingsSource(TomlConfigSettingsSource):
    def __call__(self) -> dict[str, Any]:
        return {name: value for name, value in super().__call__().items() if name in {"radar", "llm", "sources"}}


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
    openai: LLMProviderConfig | None = None
    anthropic: LLMProviderConfig | None = None
    nvidia: LLMProviderConfig
    openrouter: LLMProviderConfig

    @model_validator(mode="after")
    def check_ordered_configs(self):
        for provider in self.provider_order:
            if getattr(self, provider) is None:
                raise ValueError(f"Missing llm.{provider} configuration")
        return self


class Settings(DbSettings):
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
    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    nvidia_api_key: SecretStr | None = None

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
    prompt_path: Path = DEFAULT_PROMPT_PATH

    def provider_key(self, provider: ProviderName) -> str:
        key = getattr(self, f"{provider}_api_key")
        return key.get_secret_value().strip() if key is not None else ""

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
            NonSecretTomlSettingsSource(settings_cls),
            file_secret_settings,
        )


def get_settings(**overrides: Any) -> Settings:
    """Overrides are init values (highest priority), e.g. secrets fetched at runtime."""
    return Settings(**overrides)
