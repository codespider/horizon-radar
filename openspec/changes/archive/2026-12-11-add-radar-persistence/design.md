# Design

## Context

`cli.scan` currently fetches stories, calls `evaluate_story` for each, filters in memory, and passes only this run's useful `ScoredStory` list to `write_report`. `Story.external_id` is already a required `str`; `Settings` keeps code-level defaults for `output_dir` and `prompt_path`. See `proposal.md` for motivation and `specs/` for requirements; the PRD (`_docs/prds/radar/PRD-persistence.md`) carries the full schema SQL.

## Goals / Non-Goals

**Goals:**
- One small `store.py` owning all SQL; `cli.py` has none.
- Re-runs cost zero LLM calls for already-scored stories and never shrink the report.

**Non-Goals:**
- Migrations, concurrency control, rescoring, a persistence pydantic model layer, a second settings model so `feed` works without API keys.

## Data model

### Relationships

```
┌──────────────┐       ┌────────────────────────┐       ┌──────────────────┐
│    users     │ 1   n │        stories         │ 1   1 │   evaluations    │
├──────────────┤◄──────┤────────────────────────┤◄──────┤──────────────────┤
│ id        PK │       │ id                  PK │       │ id            PK │
│ username     │       │ user_id        FK ─────┘       │ story_id FK,UQ ──┘
│ created_at   │       │ source, external_id    │       │ score, reasoning │
└──────────────┘       │ title, url, points ... │       │ provider, model  │
                       └────────────────────────┘       │ scored_at        │
                                                        └──────────────────┘
```

A user has many stories. A story has at most one evaluation (unique `story_id`); a story with no evaluation was never successfully scored.

### `users`

| Column | Type | Null | Constraints |
|---|---|---|---|
| `id` | INTEGER | no | PRIMARY KEY |
| `username` | TEXT | no | UNIQUE |
| `created_at` | TEXT | no | UTC ISO-8601 |

One row is seeded: `username = 'default'`.

### `stories`

| Column | Type | Null | Constraints |
|---|---|---|---|
| `id` | INTEGER | no | PRIMARY KEY |
| `user_id` | INTEGER | no | FK → `users(id)` |
| `source` | TEXT | no | e.g. `hackernews` |
| `external_id` | TEXT | no | the source's own id; blank rejected in code, not in SQL |
| `title` | TEXT | no | refreshed on re-run |
| `url` | TEXT | yes | Ask HN has none; refreshed on re-run |
| `points` | INTEGER | yes | refreshed on re-run |
| `comments` | INTEGER | yes | refreshed on re-run |
| `first_seen_at` | TEXT | no | UTC ISO-8601, set on insert only |
| `updated_at` | TEXT | no | UTC ISO-8601, bumped on refresh |

Table constraint: `UNIQUE (user_id, source, external_id)`.

### `evaluations`

| Column | Type | Null | Constraints |
|---|---|---|---|
| `id` | INTEGER | no | PRIMARY KEY |
| `story_id` | INTEGER | no | FK → `stories(id)`, UNIQUE |
| `score` | INTEGER | no | `CHECK (score >= 0 AND score <= 100)` |
| `reasoning` | TEXT | no | |
| `provider` | TEXT | no | e.g. `openrouter`, `nvidia` |
| `model` | TEXT | no | provider's model id; may itself contain `:` |
| `scored_at` | TEXT | no | UTC ISO-8601 |

### Indexes

No explicit `CREATE INDEX`. SQLite auto-creates indexes from the unique constraints: `stories(user_id, source, external_id)` serves the "already scored?" lookup, and `evaluations(story_id)` serves the join. `radar feed` filters and sorts on `score` / `scored_at` without an index; a full scan is fine at local scale, so add one only if the feed gets slow.

### Not enforced by the schema

- Foreign keys need `PRAGMA foreign_keys=ON` per connection (set in code).
- Blank `external_id` is rejected in `store.py`; the column is only `NOT NULL`.
- No `ON DELETE CASCADE`; nothing deletes rows in this slice.

## Decisions

1. **Stdlib `sqlite3`, schema via `CREATE TABLE IF NOT EXISTS` on open.** Three tables, defined in Data model below. Alternatives (SQLAlchemy/Alembic) rejected by the PRD; the file is disposable. `PRAGMA foreign_keys=ON` per connection. Timestamps are UTC ISO-8601 text.

2. **`Store` class wrapping one connection**, opened by a `Store.open(path)` that creates the parent dir, applies the schema, and seeds `default` if `users` is empty. API: `has_evaluation(story)`, `refresh_story(story)` (UPDATE fields + `updated_at`), `save(scored: ScoredStory)` (upsert story + insert evaluation in one `with conn:` transaction), `list_feed(threshold) -> list[FeedRow]`. `FeedRow` is a small dataclass/pydantic model local to `store.py` = `ScoredStory` + `scored_at`. User id is resolved once on open (the seeded user); no user parameter leaks into the CLI.

3. **Blank `external_id` guard lives in `save`/`refresh_story`** (`ValueError` if `not external_id.strip()`). Scan checks the same condition *before* evaluating so no LLM call is spent on a story the store would reject; such stories are logged and skipped, not counted as scored. `Story` is not relaxed or changed.

4. **Upsert by SELECT-then-INSERT/UPDATE inside the transaction**, not `INSERT OR REPLACE` (which would delete the row and orphan or cascade the evaluation). Unique constraint is only a backstop. Covers the "story stored, evaluation missing" crash case by reusing the existing story row.

5. **Scan loop.** For each story: if `has_evaluation` → `refresh_story`, `skipped += 1`, continue; else `evaluate_story`; on `None`, exit 1 only if this is the first story *that needed scoring* (replace `index == 0` with a counter of attempted evaluations, so skipped stories don't count); else `save`. After the loop, read `list_feed(settings.radar.score_threshold)` and hand it to `write_report`. Summary adds "N skipped (already scored)"; "useful" is the feed length.

6. **`ScoredStory` carries `provider` and `model` instead of `model_used`.** `evaluator.py` builds it from `client.name` and `model_id` rather than joining them, so the store never parses a composite string (model ids can contain `:`). `cli.py` rebuilds `provider:model` for the "Models used" summary line, so that output is unchanged. Alternative (keep `model_used`, split on first `:` in the store) rejected: couples the store to a string format.

7. **Writer unchanged in format.** `list_feed` rows yield `ScoredStory` objects (`is_useful` reconstructed as `score > threshold`, since it is not stored) so `write_report` keeps its signature and output.

8. **`radar feed [--threshold N]`** loads settings (still requires keys, per PRD), opens the store, prints one block per row, never constructs an HTTP client. Ordering `score DESC, scored_at DESC`.

9. **`Settings.db_path: Path = Path("data/radar.sqlite")`**, a code-level default next to `output_dir`; pydantic-settings gives the env override for free, and tests pass `db_path=tmp_path/...`. `data/` added to `.gitignore`.

10. **Corrupt DB fails loudly.** `Store.open` lets `sqlite3.DatabaseError` propagate after the first schema statement; the CLI catches it, prints a red message naming the path, exits 1. We never delete or recreate the file.

11. **Lazy OpenRouter free-model check.** `cli.py` wraps the OpenRouter client in `_FreeCheckedProvider`, which runs the existing stale-model check once before the first `chat_completion` and raises `typer.Exit(1)` if it fails. The catalog fetch stays up front (free, needed for fallback candidates). Alternative (drop stale curated models and continue) rejected: it would hide a model that went paid; failing before any OpenRouter call keeps the v1 no-silent-charge guarantee.

## Risks / Trade-offs

- [Stale scores after prompt/threshold changes] → intentional; rescore is a later PRD. Threshold is a read filter.
- [Schema change later has no migration] → file is local and disposable; revisit when real data matters.
- [Report content semantics change (stored feed, not this run)] → called out in proposal; covered by a CLI test.
- [`is_useful` reconstruction is synthetic] → only consumed by the writer, which ignores it.
- [Concurrent scans] → out of scope; SQLite default locking.

## Migration Plan

None: new file created on first run; old markdown reports are not imported. Rollback is deleting `data/radar.sqlite` and reverting the code.
