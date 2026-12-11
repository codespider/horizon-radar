import logging
import sqlite3
from datetime import date

import httpx
import typer

from radar.evaluator import evaluate_story
from radar.models import ScoredStory, Story
from radar.nvidia import NvidiaClient
from radar.openrouter import ModelInfo, OpenRouterClient
from radar.providers import LLMProvider
from radar.settings import Settings, get_settings
from radar.sources.hackernews import HackerNewsSource
from radar.store import Store, has_usable_external_id
from radar.writer import write_report

app = typer.Typer()

logger = logging.getLogger(__name__)


def _fetch_stories(settings: Settings, client: httpx.Client) -> list[Story]:
    stories: list[Story] = []
    hn = settings.sources.hackernews
    if hn.enabled:
        source = HackerNewsSource(client, backend=hn.backend, base_url=hn.base_url)
        stories.extend(source.fetch(settings.radar.story_limit))
    return stories


def _build_candidates(
    settings: Settings,
    openrouter: OpenRouterClient,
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
        typer.secho(
            f"Configured llm.openrouter.models {stale!r} are not in the current free "
            "catalog. Run `radar list-free-models` and update config/settings.toml.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(1)


def _open_store(settings: Settings) -> Store:
    try:
        return Store.open(settings.db_path)
    except sqlite3.DatabaseError as exc:
        typer.secho(
            f"Cannot open database {settings.db_path}: {exc}. "
            "Fix or remove the file; it will not be recreated automatically.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(1)


@app.command()
def scan() -> None:
    settings = get_settings()
    store = _open_store(settings)
    try:
        _scan(settings, store)
    finally:
        store.close()


def _scan(settings: Settings, store: Store) -> None:
    with httpx.Client(timeout=30) as client:
        openrouter = OpenRouterClient(
            client, settings.openrouter_api_key.get_secret_value(), base_url=settings.llm.openrouter.base_url
        )
        nvidia = NvidiaClient(
            client, settings.nvidia_api_key.get_secret_value(), base_url=settings.llm.nvidia.base_url
        )

        # OpenRouter's free catalog is volatile enough that a model can go
        # paid without warning (§5.2) — verify it up front regardless of
        # provider order, since using it anywhere risks a silent charge.
        # Fetched once and reused for both the check and fallback candidates.
        openrouter_enabled = "openrouter" in settings.llm.provider_order
        openrouter_free_models = openrouter.list_free_models() if openrouter_enabled else []
        if openrouter_enabled:
            _check_openrouter_models_are_free(settings, openrouter_free_models)

        system_prompt = settings.prompt_path.read_text()
        stories = _fetch_stories(settings, client)
        candidates = _build_candidates(settings, openrouter, nvidia, openrouter_free_models)

        scored: list[ScoredStory] = []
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
                    typer.secho(
                        "Every candidate provider/model failed on the first story — "
                        "treating this as a systemic failure (providers down or bad API "
                        "key) rather than a per-story fluke.",
                        fg=typer.colors.RED,
                    )
                    raise typer.Exit(1)
                continue
            store.save(result)
            scored.append(result)

        feed = store.list_feed(settings.radar.score_threshold)
        path = write_report([row.scored for row in feed], settings.output_dir, date.today())

        models_used = sorted({f"{item.provider}:{item.model}" for item in scored})
        typer.echo(f"Scored {len(scored)}/{attempted} stories, {len(feed)} useful.")
        typer.echo(f"Skipped {skipped} already scored.")
        typer.echo(f"Models used: {', '.join(models_used) or 'none'}")
        typer.echo(f"Wrote {path}")


@app.command()
def feed(
    threshold: int | None = typer.Option(
        None, "--threshold", help="Minimum score (exclusive); defaults to radar.score_threshold."
    ),
) -> None:
    settings = get_settings()
    if threshold is None:
        threshold = settings.radar.score_threshold
    store = _open_store(settings)
    try:
        rows = store.list_feed(threshold)
    finally:
        store.close()

    for row in rows:
        item = row.scored
        story = item.story
        typer.echo(f"{item.score.score}  {story.title}")
        typer.echo(f"    url: {story.url}")
        typer.echo(
            f"    source: {story.source} | points: {story.points} | comments: {story.comments}"
        )
        typer.echo(f"    model: {item.provider}:{item.model} | scored_at: {row.scored_at}")
    if not rows:
        typer.echo(f"No stories with score > {threshold}.")


@app.command("list-free-models")
def list_free_models() -> None:
    settings = get_settings()

    with httpx.Client(timeout=30) as client:
        openrouter = OpenRouterClient(
            client, settings.openrouter_api_key.get_secret_value(), base_url=settings.llm.openrouter.base_url
        )
        for model in openrouter.list_free_models():
            typer.echo(f"{model.id}\tcontext={model.context_length}")


if __name__ == "__main__":
    app()
