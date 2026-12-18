# ranked-feed-api Specification

## Purpose

Serve the ranked stories stored in Postgres over HTTP so they can be viewed from a browser or another client, whether running locally or as an AWS Lambda.

## Requirements

### Requirement: Plain-text ranked list
`GET /text` SHALL respond `200` with `text/plain` listing stored stories ordered by score descending then scored-at descending, one story per entry including rank, score, title and url.

#### Scenario: Stories are ranked by score
- **WHEN** the database holds stories scored 90, 70 and 85 and `GET /text` is called
- **THEN** the body lists them in the order 90, 85, 70 with ranks 1, 2, 3

#### Scenario: Empty database
- **WHEN** no stories are stored and `GET /text` is called
- **THEN** the response is `200` and the body says there are no stories yet

### Requirement: JSON ranked list
`GET /feed` SHALL respond `200` with a JSON array of the same ranked stories, each with source, external id, title, url, points, comments, score, reasoning, provider, model, prompt version (null for rows scored before versioning) and scored-at.

#### Scenario: JSON matches the ranking
- **WHEN** `GET /feed` is called with stories stored
- **THEN** the array order equals the order shown by `GET /`

### Requirement: Result size limit
The list endpoints SHALL return at most `limit` stories, default 50 and never more than 200, set with a `limit` query parameter.

#### Scenario: Limit applied
- **WHEN** 60 stories are stored and `GET /feed?limit=10` is called
- **THEN** exactly the 10 highest-ranked stories are returned

#### Scenario: Invalid limit rejected
- **WHEN** `GET /feed?limit=0` or `limit=1000` is called
- **THEN** the response is `422`

### Requirement: Health check without database
`GET /health` SHALL respond `200` without opening a database connection.

#### Scenario: Database down
- **WHEN** the database is unreachable and `GET /health` is called
- **THEN** the response is still `200`

### Requirement: Database failure is reported
When the database cannot be reached or queried, the list endpoints SHALL respond `503` with a generic message and SHALL NOT include connection details, credentials or tokens in the response.

#### Scenario: Connection fails
- **WHEN** the database connection fails and `GET /` is called
- **THEN** the response is `503` and the body contains no host, user or token

### Requirement: Only stories above the score threshold are listed
The list endpoints SHALL return only stories with `score >= threshold`, where the threshold is configured for the API (default 50) and may be overridden per request with a `min_score` query parameter (0–100). The ranking order and `limit` rules are unchanged and apply after filtering.

#### Scenario: Below-threshold story hidden
- **WHEN** stories scored 90 and 30 are stored, the threshold is 50, and `GET /feed` is called
- **THEN** only the 90 story is returned

#### Scenario: Equal score included
- **WHEN** a story scored 50 is stored and the threshold is 50
- **THEN** it is returned

#### Scenario: Request override
- **WHEN** `GET /feed?min_score=20` is called with stories scored 90 and 30 stored
- **THEN** both are returned

#### Scenario: Invalid override rejected
- **WHEN** `GET /feed?min_score=101` is called
- **THEN** the response is `422`

### Requirement: HTML ranked page
`GET /` SHALL respond `200` with `text/html` showing the same stories, in the same order, as `GET /feed`, with the same `limit`, `min_score` and score-threshold rules. It SHALL show a clear message when there are no stories.

#### Scenario: Page matches the feed
- **WHEN** stories scored 90, 70 and 85 are stored and `GET /` is called
- **THEN** the page lists them in the order 90, 85, 70

#### Scenario: Query parameters apply
- **WHEN** `GET /?min_score=80&limit=1` is called with stories scored 90, 85 and 70 stored
- **THEN** only the 90 story is shown

#### Scenario: Empty database
- **WHEN** no stories are stored and `GET /` is called
- **THEN** the response is `200` and the page says there are no stories yet

### Requirement: Page shows what makes a story worth reading
For each story the page SHALL show its score, its title as a link to the story, the story's domain, its points and comment count, the model's one-line reasoning, and how long ago it was scored. For stories from Hacker News it SHALL link the comment count to the Hacker News discussion of that story. The model, provider and prompt version SHALL be shown as secondary information. A missing url, points or comment count SHALL be omitted or shown as "-", never as "None".

#### Scenario: Full story
- **WHEN** a Hacker News story with a url, points, comments and reasoning is listed
- **THEN** its entry shows the score, a linked title, the domain, points, a comment count linking to `https://news.ycombinator.com/item?id=<external id>`, the reasoning and a relative age

#### Scenario: Story without a url
- **WHEN** a story has no url
- **THEN** its title is shown without a link and the entry still renders

#### Scenario: Missing counts
- **WHEN** a story has no points or no comment count
- **THEN** the page shows "-" or omits them and never prints "None"

### Requirement: Page output is safe for untrusted story data
Everything the page prints that originates from a source or a model (title, url, reasoning, model, provider, ids) SHALL be escaped so it cannot add markup or script. Story links SHALL be rendered only for `http` and `https` URLs, and SHALL open without passing the referrer or a window handle to the target. The page SHALL be served with a Content-Security-Policy that forbids scripts and resources from other hosts, and with `X-Content-Type-Options: nosniff`.

#### Scenario: Markup in a title
- **WHEN** a story title contains `<script>alert(1)</script>`
- **THEN** the page shows it as text and the response body contains no `<script` element

#### Scenario: Script URL
- **WHEN** a story url is `javascript:alert(1)`
- **THEN** the title is shown without a link

#### Scenario: Quotes in a url
- **WHEN** a story url contains a double quote and attribute-like text
- **THEN** the attribute value is not broken out of

#### Scenario: Response headers
- **WHEN** `GET /` is called
- **THEN** the response carries a Content-Security-Policy that does not allow scripts and `X-Content-Type-Options: nosniff`

### Requirement: Page is readable on any screen and in any theme
The page SHALL need no JavaScript, web fonts or resources from other hosts (its stylesheet is served by the API itself), SHALL lay out for a narrow phone screen as well as a desktop, and SHALL follow the visitor's light or dark color-scheme preference. The score SHALL be readable as text, not only as a color.

#### Scenario: Self-contained
- **WHEN** the page is loaded
- **THEN** it makes no request to any other host, runs no script, and its stylesheet is fetched from the same host

#### Scenario: Stylesheet is served
- **WHEN** the stylesheet URL referenced by the page is requested
- **THEN** the response is `200` with `text/css`

#### Scenario: Phone and theme support
- **WHEN** the page source is inspected
- **THEN** it declares a responsive viewport, and the stylesheets style both light and dark color schemes
