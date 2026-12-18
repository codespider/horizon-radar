# radar-feed Specification

## Purpose
Read-side access to stored evaluations: the `radar feed` command, read-time threshold filtering, and the markdown report exported from the stored feed.

## Requirements

### Requirement: Feed command lists stored stories
`radar feed` SHALL list stored evaluations for the default user with `score >= threshold`, ordered by score descending then scored-at descending, printing title, url, score, source, points, comments, provider, model, and scored-at. The default threshold SHALL be the configured `score_threshold`; `--threshold` SHALL override it for that invocation.

#### Scenario: Threshold excludes equal scores
- **WHEN** a story scored 80 is stored and the threshold is 80
- **THEN** `radar feed` does not list it

#### Scenario: Lowering the threshold reveals stored rows
- **WHEN** `radar feed --threshold 50` runs after stories scored 60 were stored
- **THEN** those stories are listed without any rescan

#### Scenario: Ordering
- **WHEN** two stories scored 90 and 85 are stored
- **THEN** the 90 story is listed first

### Requirement: Feed never scores or fetches
`radar feed` SHALL NOT fetch sources, call any model provider, or write the markdown report.

#### Scenario: No network access
- **WHEN** `radar feed` runs with all HTTP calls disallowed
- **THEN** it succeeds and prints stored stories

### Requirement: Markdown report exports the stored feed
After a scan, the report at `output/news_YYYY_MM_DD.md` SHALL contain the stored feed at the configured threshold (ignoring any `--threshold`, which `scan` does not accept), including stories scored in earlier runs, in the existing report format.

#### Scenario: Re-run keeps the report complete
- **WHEN** a scan scores no new stories because all fetched ones are already stored
- **THEN** the report still lists every stored story above the threshold
