## Why

`radar scan` scores every fetched story with an LLM, writes the ones over the threshold to a markdown file, and discards the rest. Each run starts from nothing: no history, no dedup, and a repeat LLM call for stories already scored. Later phases (more sources, prompts, UI) need a durable record to read. Source: `_docs/prds/radar/PRD-persistence.md`.

## What Changes

- Split `ScoredStory.model_used` into separate `provider` and `model` fields (evaluator builds them directly; the scan summary still prints `provider:model`).
- Make the v1 "curated OpenRouter models are still free" check lazy: it runs just before the first OpenRouter call instead of at scan start, so a stale OpenRouter entry no longer blocks scans NVIDIA fully handles. It still fails fast before any OpenRouter call. Also replaces the stale curated model in `settings.toml` with `meta/muse-ember-1.1:free`.
- Add a local SQLite store (stdlib `sqlite3`, no new dependency) holding every successfully scored story together with its evaluation (score, reasoning, model, timestamp), including below-threshold scores.
- `radar scan` skips the LLM call for any `(user, source, external_id)` that already has an evaluation, refreshes that story's title/url/points/comments, and writes new story + evaluation in a single transaction after a successful score. Failed scores store nothing.
- Add `radar feed`: reads stored evaluations, filters `score > threshold` at read time (`--threshold` override), prints stored fields, never calls a provider.
- The markdown report becomes an export of the stored feed at the configured threshold, so a re-run no longer overwrites it with a near-empty file.
- Stories carry a user column, populated by one seeded `default` user. No CLI user flag.
- `external_id` stays mandatory and non-empty; the store rejects blank ids and no id is ever synthesized.
- Scan summary additionally reports how many stories were skipped as already scored.
- `data/radar.sqlite` is the default path (code-level default, gitignored).
- Non-goals: importing old markdown, rescoring, evaluation history, migrations, second source, DB-backed prompts.

## Capabilities

### New Capabilities
- `story-store`: durable storage of scored stories and evaluations, user scoping, dedup key, scan-time skip/refresh/atomic-write behavior.
- `radar-feed`: reading the stored feed (`radar feed`) and exporting the markdown report from it.

### Modified Capabilities
<!-- None: openspec/specs is empty; v1 behavior is not yet captured as specs. -->

## Impact

- Code: new `apps/radar/src/radar/store.py`; edits to `models.py` and `evaluator.py` (`provider`/`model` fields) and their tests; edits to `config/settings.toml` (curated OpenRouter model); edits to `cli.py` (lazy free-model check, scan flow, new `feed` command, summary string), `settings.py` (`db_path` default); `writer.py` input source changes (same format).
- Tests: new `apps/radar/tests/test_store.py`; additions to `test_cli.py`; test settings gain a temp `db_path`.
- Config/repo: `.gitignore` entry for `data/`; no new TOML keys, no new secrets, no new dependencies.
- Behavior: markdown report content changes from "scored this run" to "stored feed above threshold".
