# Spec Delta

## Purpose

Uses the reader's past ratings to steer the scoring of new stories towards their taste.

## ADDED Requirements

### Requirement: Recent ratings are given to the model as examples
When scoring, the scanner SHALL include up to a configured number (default 30) of the most recent ratings, mixed across the three levels, each with title, domain, rating and reason, marked as data. With no ratings, or a configured number of 0, scoring SHALL behave as without this feature.

#### Scenario: One level dominates
- **WHEN** most recent ratings are `skip` but `bullseye` and `okay` ratings exist
- **THEN** the examples still include all three levels

#### Scenario: Ratings cannot be read
- **WHEN** reading ratings fails
- **THEN** the scan logs a warning and scores without examples

### Requirement: A skip lowers similar stories without blocking a topic
The instructions given with the examples SHALL say that a `skip` counts against similar stories, that `not my topic` concerns the subject while `headline was enough` and `thin content` concern the page, and that no rating excludes a topic outright.

#### Scenario: Better story on a skipped subject
- **WHEN** a Keycloak CVE record was skipped as `headline was enough`
- **THEN** a later Keycloak post-mortem is still judged on its content

### Requirement: Scores record the examples used
Each new score SHALL record the number of examples included. The prompt version SHALL continue to identify the prompt file alone.

#### Scenario: Comparing scores
- **WHEN** two stories are scored with the same prompt file and different ratings available
- **THEN** they share a prompt version and may differ in example count
