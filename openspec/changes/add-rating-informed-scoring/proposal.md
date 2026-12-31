# Proposal

## Why

Ratings are collected but do not change what gets picked: a Skip should make similar stories rank lower next time. See `_docs/prds/radar/PRD-ratings.md`, phase 3.

## What Changes

- The scanner adds the reader's recent ratings (title, domain, rating, reason) to the scoring prompt as examples of taste.
- A Skip lowers similar stories without blocking a topic.
- Each story records how many examples were used.
- The number of examples is configurable; 0 turns the feature off.

## Capabilities

### New Capabilities
- `preference-learning`: how past ratings influence new scores.

### Modified Capabilities
<!-- none -->

## Impact

`apps/radar` (scan, settings, evals), `libs/db` (one column, a ratings query), a SELECT grant on ratings for `radar_ingestion`. Depends on `add-reader-ratings` and `add-content-aware-scoring`. Rating titles are sent to the model providers.
