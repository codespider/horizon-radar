"""The scan itself, shared by the CLI and the Lambda handler. No Typer here:
failures that must stop the run raise ScanError and the caller decides how to
report them (exit code for the CLI, a failed invocation for Lambda)."""

import hashlib
import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx
from pydantic import BaseModel

from radar.evaluator import evaluate_story
from radar.models import Story
from radar.nvidia import NvidiaClient
from radar.openrouter import ModelInfo, OpenRouterClient
from radar.providers import LLMProvider
from radar.settings import Settings
from radar.sources.hackernews import HackerNewsSource
from radar.store import Store, has_usable_external_id
from radar.writer import write_report

logger = logging.getLogger(__name__)


class ScanError(RuntimeError):
    """The scan cannot continue (not a per-story failure). The message is safe to show."""


class ScanSummary(BaseModel):
    scored: int
    attempted: int
    skipped: int
    useful: int
    models_used: list[str]
    report_path: Path | None = None


def _fetch_stories(settings: Settings, client: httpx.Client) -> list[Story]:
    stories: list[Story] = []
    hn = settings.sources.hackernews
    if hn.enabled:
        source = HackerNewsSource(client, backend=hn.backend, base_url=hn.base_url)
        stories.extend(source.fetch(settings.radar.story_limit))
    return stories


class _FreeCheckedProvider:
    """Runs a check once, before the wrapped provider's first call."""

    def __init__(self, inner: LLMProvider, check: Callable[[], None]) -> None:
        self._inner = inner
        self._check = check
        self._checked = False
        self.name = inner.name

    def chat_completion(self, model_id: str, system_prompt: str, user_content: str) -> str:
        if not self._checked:
            self._check()  # raises ScanError if a curated model is no longer free
            self._checked = True
        return self._inner.chat_completion(model_id, system_prompt, user_content)


def _build_candidates(
    settings: Settings,
    openrouter: LLMProvider,
    nvidia: NvidiaClient,
    openrouter_free_models: list[ModelInfo],
) -> list[tuple[LLMProvider, str]]:
    candidates: list[tuple[LLMProvider, str]] = []
    for provider in settings.llm.provider_order:
        if provider == "nvidia":
            candidates.extend((nvidia, model_id) for model_id in settings.llm.nvidia.models)
        elif provider == "openrouter":
            curated = settings.llm.openrouter.models
            candidates.extend((openrouter, model_id) for model_id in curated)
            fallback_models = sorted(
                openrouter_free_models, key=lambda m: m.context_length or 0, reverse=True
            )
            candidates.extend(
                (openrouter, model.id) for model in fallback_models if model.id not in curated
            )
    return candidates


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
    with httpx.Client(timeout=30) as client:
        openrouter = OpenRouterClient(
            client, settings.openrouter_api_key.get_secret_value(), base_url=settings.llm.openrouter.base_url
        )
        nvidia = NvidiaClient(
            client, settings.nvidia_api_key.get_secret_value(), base_url=settings.llm.nvidia.base_url
        )

        # OpenRouter's free catalog is volatile enough that a model can go
        # paid without warning (§5.2). The catalog is fetched once up front
        # (free, and needed for fallback candidates), but the curated-model
        # check runs lazily, just before the first OpenRouter call, so a
        # stale entry doesn't block scans that NVIDIA fully handles. Any
        # OpenRouter use still fails fast before a call that could charge.
        openrouter_enabled = "openrouter" in settings.llm.provider_order
        openrouter_free_models = openrouter.list_free_models() if openrouter_enabled else []
        guarded_openrouter = _FreeCheckedProvider(
            openrouter, lambda: _check_openrouter_models_are_free(settings, openrouter_free_models)
        )

        system_prompt = settings.prompt_path.read_text()
        version = prompt_version(system_prompt)
        stories = _fetch_stories(settings, client)
        candidates = _build_candidates(settings, guarded_openrouter, nvidia, openrouter_free_models)

        scored = []
        skipped = 0
        attempted = 0
        for story in stories:
            if not has_usable_external_id(story):
                logger.warning("story %r has no external_id, skipping", story.title)
                continue
            if store.has_evaluation(story):
                store.refresh_story(story)
                skipped += 1
                continue

            attempted += 1
            result = evaluate_story(story, system_prompt, candidates)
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
