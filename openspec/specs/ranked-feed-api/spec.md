# ranked-feed-api Specification

## Purpose

Serve the ranked stories stored in Postgres over HTTP so they can be viewed from a browser or another client, whether running locally or as an AWS Lambda.

## Requirements

### Requirement: Plain-text ranked list
`GET /` SHALL respond `200` with `text/plain` listing stored stories ordered by score descending then scored-at descending, one story per entry including rank, score, title and url.

#### Scenario: Stories are ranked by score
- **WHEN** the database holds stories scored 90, 70 and 85 and `GET /` is called
- **THEN** the body lists them in the order 90, 85, 70 with ranks 1, 2, 3

#### Scenario: Empty database
- **WHEN** no stories are stored and `GET /` is called
- **THEN** the response is `200` and the body says there are no stories yet

### Requirement: JSON ranked list
`GET /feed` SHALL respond `200` with a JSON array of the same ranked stories, each with source, external id, title, url, points, comments, score, reasoning, provider, model and scored-at.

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
