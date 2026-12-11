from pydantic import BaseModel, Field


class Story(BaseModel):
    source: str
    external_id: str
    title: str
    url: str | None = None
    points: int | None = None
    comments: int | None = None


class RelevanceScore(BaseModel):
    score: int = Field(ge=0, le=100)
    is_useful: bool
    reasoning: str


class ScoredStory(BaseModel):
    story: Story
    score: RelevanceScore
    provider: str
    model: str
