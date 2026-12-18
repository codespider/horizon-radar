# Spec Delta

## ADDED Requirements

### Requirement: Only stories above the score threshold are listed
The list endpoints SHALL return only stories with `score >= threshold`, where the threshold is configured for the API (default 50) and may be overridden per request with a `min_score` query parameter (0–100). The ranking order and `limit` rules are unchanged and apply after filtering.

#### Scenario: Below-threshold story hidden
- **WHEN** stories scored 90 and 30 are stored, the threshold is 50, and `GET /feed` is called
- **THEN** only the 90 story is returned

#### Scenario: Equal score excluded
- **WHEN** a story scored 50 is stored and the threshold is 50
- **THEN** it is not returned

#### Scenario: Request override
- **WHEN** `GET /feed?min_score=20` is called with stories scored 90 and 30 stored
- **THEN** both are returned

#### Scenario: Invalid override rejected
- **WHEN** `GET /feed?min_score=101` is called
- **THEN** the response is `422`
