# Spec Delta

## MODIFIED Requirements

### Requirement: JSON ranked list
`GET /feed` SHALL respond `200` with a JSON array of the same ranked stories, each with source, external id, title, url, points, comments, score, reasoning, provider, model, prompt version (null for rows scored before versioning), read value and content status (null for older rows) and scored-at.

#### Scenario: JSON matches the ranking
- **WHEN** `GET /feed` is called with stories stored
- **THEN** the array order equals the order shown by `GET /`

### Requirement: Page shows what makes a story worth reading
For each story the page SHALL show its score, its title as a link to the story (to the Hacker News discussion when the read value is `discussion`, saying so, with the story still linked from its domain), the story's domain, its points and comment count, the model's one-line reasoning, and how long ago it was scored. For stories from Hacker News it SHALL link the comment count to the Hacker News discussion of that story. The model, provider and prompt version SHALL be shown as secondary information. A missing url, points or comment count SHALL be omitted or shown as "-", never as "None".

#### Scenario: Full story
- **WHEN** a Hacker News story with a url, points, comments and reasoning is listed
- **THEN** its entry shows the score, a linked title, the domain, points, a comment count linking to `https://news.ycombinator.com/item?id=<external id>`, the reasoning and a relative age

#### Scenario: Story without a url
- **WHEN** a story has no url
- **THEN** its title is shown without a link and the entry still renders

#### Scenario: Missing counts
- **WHEN** a story has no points or no comment count
- **THEN** the page shows "-" or omits them and never prints "None"

#### Scenario: Discussion is the value
- **WHEN** a Hacker News story with read value `discussion` is listed
- **THEN** its title links to the thread, it is labelled as a discussion read, and the domain links to the story
