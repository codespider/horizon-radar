# Design

## Context

Builds on `story_ratings` (from `add-reader-ratings`) and content-based scoring with a `read` value (from `add-content-aware-scoring`). `prompt_version` is a hash of `config/prompt.md`.

## Goals / Non-Goals

**Goals:** ratings influence the next scan with no manual step.

**Non-Goals:** fine-tuning, embeddings, rewriting the prompt file, hard topic filters, rescoring.

## Decisions

- **Few-shot examples in the prompt**, not an embedding similarity filter: no new infrastructure and the reason text is usable as is. Revisit if 30 examples prove too few.
- **Appended after the prompt file**, once per scan, so every story in a scan sees the same examples and the version hash is unchanged.
- **Selection**: newest first, up to a third per level, remaining slots filled by newest.
- **Titles and domains only**, not article text, to protect the token budget.
- **Nullable `examples_used integer`** on `ranked_stories`; NULL means before this change.
- **Ship gate**: replay rated stories newer than the examples, with and without them. Enable only if Skips at or above the threshold drop and no extra Bullseye falls below it. Otherwise leave the count at 0.

## Risks / Trade-offs

- [Narrowing: the feed only confirms past taste] → Mixed levels and no hard blocks. Stories never shown cannot be rated, so check `?min_score=0` occasionally.
- [Too few ratings for a meaningful gate] → Wait for at least 50 ratings.
- [Hostile titles act as instructions] → Delimited as data; output is schema-validated.

## Migration Plan

Run the column migration, grant `radar_ingestion` SELECT on `story_ratings`, deploy. Rollback: set the count to 0.
