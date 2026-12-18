# Spec Delta

## MODIFIED Requirements

### Requirement: Feed command lists stored stories
`radar feed` SHALL list stored stories from the Postgres database with `score >= threshold`, ordered by score descending then scored-at descending, printing title, url, score, source, points, comments, provider, model, and scored-at. The default threshold SHALL be the configured `score_threshold`; `--threshold` SHALL override it for that invocation.

#### Scenario: Threshold excludes equal scores
- **WHEN** a story scored 80 is stored and the threshold is 80
- **THEN** `radar feed` does not list it

#### Scenario: Lowering the threshold reveals stored rows
- **WHEN** `radar feed --threshold 50` runs after stories scored 60 were stored
- **THEN** those stories are listed without any rescan

#### Scenario: Ordering
- **WHEN** two stories scored 90 and 85 are stored
- **THEN** the 90 story is listed first
