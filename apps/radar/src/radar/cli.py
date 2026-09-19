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
from radar.writer import write_report

app = typer.Typer()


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


@app.command()
def scan() -> None:
    settings = get_settings()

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
        for index, story in enumerate(stories):
            result = evaluate_story(story, system_prompt, candidates)
            if result is None:
                if index == 0:
                    typer.secho(
                        "Every candidate provider/model failed on the first story — "
                        "treating this as a systemic failure (providers down or bad API "
                        "key) rather than a per-story fluke.",
                        fg=typer.colors.RED,
                    )
                    raise typer.Exit(1)
                continue
            scored.append(result)

        useful = [item for item in scored if item.score.score > settings.radar.score_threshold]
        path = write_report(useful, settings.output_dir, date.today())

        models_used = sorted({item.model_used for item in scored})
        typer.echo(f"Scored {len(scored)}/{len(stories)} stories, {len(useful)} useful.")
        typer.echo(f"Models used: {', '.join(models_used) or 'none'}")
        typer.echo(f"Wrote {path}")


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
