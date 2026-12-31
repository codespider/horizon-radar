"""The scan itself, shared by the CLI and the Lambda handler. No Typer here:
failures that must stop the run raise ScanError and the caller decides how to
report them (exit code for the CLI, a failed invocation for Lambda)."""

import hashlib
import logging
from collections.abc import Callable, Iterator
from datetime import date
from functools import cache
from pathlib import Path

import httpx
from pydantic import BaseModel

from radar.anthropic import AnthropicClient
from radar.evaluator import evaluate_story
from radar.models import Story
from radar.nvidia import NvidiaClient
from radar.openai import OpenAIClient
from radar.openrouter import ModelInfo, OpenRouterClient
from radar.providers import LLMProvider, validate_api_url
from radar.settings import ProviderName, Settings
from radar.sources.hackernews import HackerNewsSource
from radar.store import Store, has_usable_external_id
from radar.writer import write_report

logger = logging.getLogger(__name__)

_PROVIDERS = {
    "openai": (OpenAIClient, "api.openai.com"),
    "anthropic": (AnthropicClient, "api.anthropic.com"),
    "nvidia": (NvidiaClient, "integrate.api.nvidia.com"),
    "openrouter": (OpenRouterClient, "openrouter.ai"),
}


class ScanError(RuntimeError):
    """The scan cannot continue (not a per-story failure). The message is safe to show."""


class ScanSummary(BaseModel):
    scored: int
    attempted: int
    skipped: int
    useful: int
    models_used: list[str]
    report_path: Path | None = None


def check_scan_config(settings: Settings) -> None:
    enabled = [provider for provider in settings.llm.provider_order if settings.provider_key(provider)]
    if not enabled:
        keys = ", ".join(f"{provider.upper()}_API_KEY" for provider in settings.llm.provider_order)
        raise ScanError(f"Set at least one API key for the configured providers: {keys}.")
    try:
        for provider in enabled:
            config = getattr(settings.llm, provider)
            validate_api_url(config.base_url, _PROVIDERS[provider][1])
        hn = settings.sources.hackernews
        if hn.enabled and hn.backend == "algolia":
            validate_api_url(hn.base_url, "hn.algolia.com")
    except ValueError as exc:
        raise ScanError(str(exc)) from None


def _fetch_stories(settings: Settings, client: httpx.Client) -> list[Story]:
    stories: list[Story] = []
    hn = settings.sources.hackernews
    if hn.enabled:
        source = HackerNewsSource(client, backend=hn.backend, base_url=hn.base_url)
        stories.extend(source.fetch(settings.radar.story_limit))
    return stories


def _build_candidates(
    settings: Settings,
    providers: dict[ProviderName, LLMProvider],
    openrouter_models: Callable[[], list[str]],
) -> Iterator[tuple[LLMProvider, str]]:
    for name, provider in providers.items():
        models = openrouter_models() if name == "openrouter" else getattr(settings.llm, name).models
        yield from ((provider, model_id) for model_id in models)


def _check_openrouter_models_are_free(settings: Settings, openrouter_free_models: list[ModelInfo]) -> None:
    free_ids = {m.id for m in openrouter_free_models}
    stale = [m for m in settings.llm.openrouter.models if m not in free_ids]
    if stale:
        raise ScanError(
            f"Configured llm.openrouter.models {stale!r} are not in the current free "
            "catalog. Run `radar list-free-models` and update config/settings.toml."
        )


def prompt_version(prompt: str) -> str:
    """Short, stable id of the scoring prompt text, stored with every score so rows
    from different prompts (whose scales differ) can be told apart."""
    return hashlib.sha256(prompt.encode()).hexdigest()[:12]


def run_scan(settings: Settings, store: Store, report_dir: Path | None) -> ScanSummary:
    """Fetch, score and store new stories. Writes the markdown report only when
    `report_dir` is given. Raises ScanError on a systemic failure."""
    check_scan_config(settings)
    with httpx.Client(timeout=30, trust_env=False) as client:
        providers = {
            name: _PROVIDERS[name][0](client, key, base_url=getattr(settings.llm, name).base_url)
            for name in settings.llm.provider_order
            if (key := settings.provider_key(name))
        }

        @cache
        def openrouter_models() -> list[str]:
            openrouter = providers.get("openrouter")
            assert isinstance(openrouter, OpenRouterClient)
            try:
                catalog = openrouter.list_free_models()
            except (httpx.HTTPError, KeyError, TypeError, ValueError):
                logger.warning("Cannot load OpenRouter's free catalog; skipping OpenRouter")
                return []
            _check_openrouter_models_are_free(settings, catalog)
            curated = settings.llm.openrouter.models
            fallback = sorted(catalog, key=lambda m: m.context_length or 0, reverse=True)
            return [*curated, *(model.id for model in fallback if model.id not in curated)]

        system_prompt = settings.prompt_path.read_text()
        version = prompt_version(system_prompt)
        stories = _fetch_stories(settings, client)

        scored = []
        skipped = 0
        attempted = 0
        for position, story in enumerate(stories, 1):
            if not has_usable_external_id(story):
                logger.warning("story %r has no external_id, skipping", story.title)
                continue
            if store.has_evaluation(story):
                store.refresh_story(story)
                skipped += 1
                continue

            attempted += 1
            logger.info("[%d/%d] scoring %s", position, len(stories), story.external_id)
            result = evaluate_story(story, system_prompt, _build_candidates(settings, providers, openrouter_models))
            if result is None:
                if attempted == 1:
                    raise ScanError(
                        "Every candidate provider/model failed on the first story — "
                        "treating this as a systemic failure (providers down or bad API "
                        "key) rather than a per-story fluke."
                    )
                continue
            store.save(result, version)
            scored.append(result)
            logger.info(
                "[%d/%d] scored %s with %s:%s (%d scored, %d skipped so far)",
                position, len(stories), story.external_id, result.provider, result.model, len(scored), skipped,
            )

        feed = store.list_feed(settings.radar.score_threshold)
        report_path = (
            write_report([row.scored for row in feed], report_dir, date.today())
            if report_dir is not None
            else None
        )

    return ScanSummary(
        scored=len(scored),
        attempted=attempted,
        skipped=skipped,
        useful=len(feed),
        models_used=sorted({f"{item.provider}:{item.model}" for item in scored}),
        report_path=report_path,
    )
