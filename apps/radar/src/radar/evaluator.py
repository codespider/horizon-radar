import logging
from collections.abc import Iterable

from pydantic import ValidationError

from radar.models import RelevanceScore, ScoredStory, Story
from radar.providers import LLMProvider, ProviderError

logger = logging.getLogger(__name__)

ATTEMPTS_PER_CANDIDATE = 2


def evaluate_story(
    story: Story,
    system_prompt: str,
    candidates: Iterable[tuple[LLMProvider, str]],
) -> ScoredStory | None:
    user_content = _story_to_user_content(story)
    seen: set[tuple[str, str]] = set()

    for client, model_id in candidates:
        key = (client.name, model_id)
        if key in seen:
            continue
        seen.add(key)

        for _ in range(ATTEMPTS_PER_CANDIDATE):
            try:
                raw = client.chat_completion(model_id, system_prompt, user_content)
            except ProviderError as exc:
                if not exc.retryable:
                    break
                continue

            try:
                score = RelevanceScore.model_validate_json(raw)
            except (ValidationError, ValueError):
                continue

            return ScoredStory(story=story, score=score, provider=client.name, model=model_id)

        logger.warning(
            "candidate %s:%s failed for story %s, trying next", client.name, model_id, story.external_id
        )

    logger.warning("all candidates failed for story %s, skipping", story.external_id)
    return None


def _story_to_user_content(story: Story) -> str:
    lines = [f"Title: {story.title}"]
    if story.url:
        lines.append(f"URL: {story.url}")
    if story.points is not None:
        lines.append(f"Points: {story.points}")
    if story.comments is not None:
        lines.append(f"Comments: {story.comments}")
    return "\n".join(lines)
