from datetime import date
from pathlib import Path

from radar.models import ScoredStory


def write_report(scored_stories: list[ScoredStory], output_dir: Path, run_date: date) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"news_{run_date:%Y_%m_%d}.md"

    lines = [f"# Useful stories — {run_date:%Y-%m-%d}", ""]
    for item in scored_stories:
        lines.append(f"## [{item.story.title}]({item.story.url}) — {item.score.score}")
        lines.append(
            f"Source: {item.story.source} | Points: {item.story.points} | "
            f"Comments: {item.story.comments}"
        )
        lines.append("")
        lines.append(item.score.reasoning)
        lines.append("")

    path.write_text("\n".join(lines))
    return path
