import logging
from urllib.parse import urlsplit

import httpx
import psycopg
import typer

from radar.openrouter import OpenRouterClient
from radar.providers import validate_api_url
from radar.scan import ScanError, check_scan_config, run_scan
from radar.settings import Settings, get_settings
from radar.store import Store
from radar_db import ConfigError

app = typer.Typer()

logger = logging.getLogger(__name__)


def _open_store(settings: Settings) -> Store:
    # Connect before fetching sources or calling any model. Messages never echo
    # driver errors: they can carry hosts, users or tokens.
    try:
        return Store.open(settings)
    except ConfigError as exc:
        typer.secho(f"Database not configured: {exc}", fg=typer.colors.RED)
        raise typer.Exit(1)
    except psycopg.Error as exc:
        typer.secho(
            f"Cannot connect to the database ({type(exc).__name__}). "
            "Check DATABASE_URL or DSQL_ENDPOINT and that the database is running.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(1)


def _use_production(settings: Settings) -> None:
    """Treat DATABASE_URL as an Aurora DSQL cluster + role and connect with an IAM token."""
    settings.database_iam = True
    if "db_schema" not in settings.model_fields_set:
        settings.db_schema = "radar"  # DSQL keeps the tables in the radar schema
    if not settings.database_url:
        typer.secho("--production needs DATABASE_URL (postgresql://<role>@<cluster>.dsql.<region>.on.aws/postgres)", fg=typer.colors.RED)
        raise typer.Exit(1)
    host = urlsplit(settings.database_url).hostname
    typer.secho(f"PRODUCTION: scanning into Aurora DSQL at {host}, schema {settings.db_schema}", fg=typer.colors.YELLOW)


@app.command()
def scan(
    production: bool = typer.Option(
        False,
        "--production",
        help="Write to Aurora DSQL: DATABASE_URL names the cluster and role; connects with an IAM token.",
    ),
) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = get_settings()
    if production:
        _use_production(settings)
    try:
        check_scan_config(settings)
        store = _open_store(settings)
        try:
            summary = run_scan(settings, store, report_dir=settings.output_dir)
        finally:
            store.close()
    except ScanError as exc:
        typer.secho(str(exc), fg=typer.colors.RED)
        raise typer.Exit(1) from None

    if summary.attempted:
        typer.echo(f"Scored {summary.scored}/{summary.attempted} stories, {summary.useful} useful.")
    else:
        typer.echo(f"No new stories to score, {summary.useful} useful in feed.")
    typer.echo(f"Skipped {summary.skipped} already scored.")
    typer.echo(f"Models used: {', '.join(summary.models_used) or 'none'}")
    typer.echo(f"Wrote {summary.report_path}")


def _dash(value: object) -> str:
    return "-" if value is None else str(value)


@app.command()
def feed(
    threshold: int | None = typer.Option(
        None, "--threshold", help="Minimum score (inclusive); defaults to radar.score_threshold."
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
        typer.echo(f"    url: {_dash(story.url)}")
        typer.echo(
            f"    source: {story.source} | points: {_dash(story.points)} | "
            f"comments: {_dash(story.comments)}"
        )
        typer.echo(f"    model: {item.provider}:{item.model} | scored_at: {row.scored_at.isoformat()}")
    if not rows:
        typer.echo(f"No stories with score >= {threshold}.")


@app.command("list-free-models")
def list_free_models() -> None:
    settings = get_settings()
    key = settings.provider_key("openrouter")
    if not key:
        typer.secho("Set OPENROUTER_API_KEY to list OpenRouter's free models.", fg=typer.colors.RED)
        raise typer.Exit(1)
    base_url = settings.llm.openrouter.base_url
    try:
        validate_api_url(base_url, "openrouter.ai")
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED)
        raise typer.Exit(1) from None

    with httpx.Client(timeout=30, trust_env=False) as client:
        openrouter = OpenRouterClient(client, key, base_url=base_url)
        for model in openrouter.list_free_models():
            typer.echo(f"{model.id}\tcontext={model.context_length}")


if __name__ == "__main__":
    app()
