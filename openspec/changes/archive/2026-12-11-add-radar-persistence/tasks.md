# Tasks

## 1. Split provider and model

- [x] 1.1 Replace `ScoredStory.model_used` with `provider` and `model` in `models.py`, build them in `evaluator.py` from `client.name` and `model_id`, and update `test_evaluator.py` assertions; verify `pytest apps/radar/tests/test_evaluator.py` passes
- [x] 1.2 Update `cli.py`'s "Models used" line to join `provider:model` and verify the existing `test_cli.py` assertions on that line pass unchanged

## 2. Store module

- [x] 2.1 Add `db_path: Path = Path("data/radar.sqlite")` to `Settings` and `data/` to `.gitignore`; verify `Settings(...)` accepts a `db_path` override and `git check-ignore data/radar.sqlite` succeeds
- [x] 2.2 Create `apps/radar/src/radar/store.py` with `Store.open` (mkdir parent, schema, FK pragma, seed `default` user idempotently); verify via `test_store.py` that two opens yield one user and the same schema
- [x] 2.3 Implement `has_evaluation`, `refresh_story`, `save` (single transaction, SELECT-then-upsert, blank `external_id` → `ValueError`) and `list_feed(threshold)` ordered `score DESC, scored_at DESC`; verify tests: round-trip of score/reasoning/model/timestamps, second save of same key updates points without a second evaluation, blank id rejected, feed excludes `score <= threshold` and includes it when threshold drops, a failed evaluation insert leaves no new story
- [x] 2.4 Verify a non-SQLite file at the path raises `sqlite3.DatabaseError` and is left untouched (test)

## 3. CLI integration

- [x] 3.1 Wire `scan`: open store, skip-and-refresh already-evaluated stories, pre-skip blank `external_id`, `save` after successful score, first-story systemic-failure rule counts only attempted evaluations; verify with CLI tests that an evaluated story is not passed to the evaluator and an unevaluated one is, and that a failed score stores nothing
- [x] 3.2 Render the markdown report from `list_feed(settings.radar.score_threshold)` and extend the summary with the skipped count; verify a CLI test where a prior-invocation story still appears in the report after a second scan scores nothing new
- [x] 3.3 Add `radar feed [--threshold N]` printing title, url, score, source, points, comments, provider, model, scored_at, with no HTTP client and no markdown write; verify a CLI test under `respx` with no routes (unmocked calls fail) and one for `--threshold` override
- [x] 3.4 Catch `sqlite3.DatabaseError` on store open in `scan` and `feed`, print a red error with the path, exit 1; verify with a CLI test using a garbage file
- [x] 3.5 Update `_settings()` in `test_cli.py` to use a temp `db_path`, and confirm no test touches `data/radar.sqlite`; verify full `pytest apps/radar` passes

## 4. Docs and integration

- [x] 4.1 Update `README.md` (and the radar app docs if present) for `radar feed`, the db location, and the changed report semantics; verify the documented commands run as written against a temp db
- [x] 4.2 Run a manual end-to-end check: scan twice against mocked/live-free sources and confirm the second run reports skips, makes no LLM calls for stored stories, and `radar feed --threshold 0` lists all stored rows

## 5. Lazy OpenRouter free-model check

- [x] 5.1 Wrap the OpenRouter provider so the curated-model free check runs before its first call, and replace the stale curated model in `settings.toml` with `meta/muse-ember-1.1:free`; verify tests: a stale model does not block a scan NVIDIA handles (zero OpenRouter calls), and it still exits 1 with no OpenRouter call when the chain falls through or OpenRouter is the only provider
- [x] 5.2 Run a live `scan` twice and `feed` against a temp db; verify the second scan reports all stories skipped and `feed` lists the stored rows
