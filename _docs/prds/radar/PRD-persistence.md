# PRD: radar — persist scored stories

Date: 2026-12-11
Status: Draft
Parent: `_docs/vision.md` phase 2, `_docs/prds/radar/PRD.md` (v1, shipped)

This is the persistence slice only. It does not start multi-source scanning,
DB-backed prompts, a web UI, or Airflow.

## 1. Problem

`radar scan` fetches Hacker News, scores each story, writes stories over
`score_threshold` to `output/news_YYYY_MM_DD.md`, and throws the rest away.
The next run starts over: no history, no dedup, and another LLM call for
every story, including ones already scored. The markdown file is a snapshot
of one invocation, not a record that later phases can read.

v1's non-goal "no persistence beyond the flat markdown file" is what this
slice replaces. The rest of that PRD still holds: one CLI, one source, a
static prompt file, NVIDIA then OpenRouter.

## 2. Goals

- After a successful LLM call, store the story and its evaluation in a local
  SQLite file. Store every scored story, including ones at or under the
  threshold.
- Read that store back with `radar feed`. Filtering happens at read time.
  The read path never calls a model.
- Dedup on `(user, source, external_id)`. A re-run does not spend an LLM
  call on a story that already has an evaluation.
- `external_id` stays mandatory and non-empty. A story without one is not a
  `Story`, is not scored, and is not stored.
- Keep the markdown writer for this slice, so today's report does not
  disappear in the same change.
- Carry a user column from day one, populated by a single seeded
  default user. The CLI does not pick or create users.
- No new library. SQLite via the stdlib.

## 3. Non-goals

- No import of existing `output/news_*.md` files. They are snapshots, not a
  source of truth to migrate.
- No second source, no Airflow, no web UI, no API.
- No DB-backed or versioned prompts. Scoring still reads `prompt_path`.
- No rescoring. Changing the prompt or the threshold does not invalidate
  stored evaluations. Threshold changes are a read filter only.
- No evaluation history. One evaluation per story. A later slice can add
  rescore; this one does not.
- No Postgres, no migration tool, no multi-user CLI.
- Do not make `external_id` optional. Do not hash a title or URL into a
  stand-in id.

## 4. User flow

```
$ radar scan
→ loads settings, prompt file, and the SQLite file (creates it if missing)
→ fetches N recent HN stories (unchanged)
→ for each story:
    if (user, source, external_id) already has an evaluation:
      update mutable story fields (title, url, points, comments)
      skip the LLM call
    else:
      score it (unchanged provider chain)
      on success, insert the story and its evaluation in one transaction
      on failure, store nothing for that story and continue
        (first-story systemic failure still exits, per v1)
→ writes ./output/news_YYYY_MM_DD.md from the stored feed, not from
  "stories newly scored in this invocation" alone
→ prints the same summary, plus how many stories were skipped as already scored

$ radar feed
→ queries stored evaluations for the default user
→ keeps score >= score_threshold (override with --threshold)
→ prints title, url, score, source, points, comments, provider, model, scored_at
→ does not call a provider, and does not write the markdown file
```

`radar list-free-models` is unchanged and does not touch the database.

## 5. Design

### 5.1 What gets stored, and when

A row is written only after the model returns a `RelevanceScore` that
validates. The read path must not need the model, so the evaluation is
stored with the story:

- story: `source`, `external_id`, `title`, `url`, `points`, `comments`
- evaluation: `score` (0–100), `reasoning`, `provider`, `model`
  (`ScoredStory` carries them as two fields instead of one
  `provider:model` string), `scored_at`

`is_useful` is not stored. v1 already treats it as a sanity check; the
threshold in config is the source of truth, applied when reading.

Stories the model never scored are absent. A skipped RSS story, a story the
provider chain failed on, and a story not fetched yet cannot show up in
`radar feed`.

The threshold is not stored on the row. The same rows can be re-filtered
later without a rescan and without a rewrite.

### 5.2 `external_id` is mandatory

`Story.external_id` is already a required `str`. This slice keeps that and
tightens the store boundary: empty string is not an id. The store refuses
to insert a story whose `external_id` is missing or blank.

What the source does when the upstream payload has no id stays the
source's problem, before a `Story` exists:

- Prefer the source's own stable id. For Hacker News that is Algolia
  `objectID`, or the `?id=` on the RSS comments/item link.
- If there is no stable id, skip that story and log it. Do not invent one
  from the title or URL. A synthesized id breaks dedup the moment the title
  or link changes, and the next run spends another LLM call on the same
  story.
- RSS already skips a story with no `?id=`. Keep that. Algolia already
  requires `objectID`; a hit without it fails the fetch (`KeyError`), which
  is acceptable for this slice — Algolia always sends it, and failing closed
  is better than storing an unkeyable row.

Ask HN posts have no article URL. URL is not a key. Title changes. The
source id does not. Uniqueness is `(user_id, source, external_id)`.

### 5.3 Schema

One SQLite file. Tables created with `CREATE TABLE IF NOT EXISTS` on open.
No migration framework in this slice; the file is local and disposable
until a later PRD needs to change the schema under real data.

```sql
CREATE TABLE users (
    id         INTEGER PRIMARY KEY,
    username   TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE stories (
    id           INTEGER PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users(id),
    source       TEXT NOT NULL,
    external_id  TEXT NOT NULL,
    title        TEXT NOT NULL,
    url          TEXT,
    points       INTEGER,
    comments     INTEGER,
    first_seen_at TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    UNIQUE (user_id, source, external_id)
);

CREATE TABLE evaluations (
    id         INTEGER PRIMARY KEY,
    story_id    INTEGER NOT NULL UNIQUE REFERENCES stories(id),
    score      INTEGER NOT NULL CHECK (score >= 0 AND score <= 100),
    reasoning  TEXT NOT NULL,
    provider   TEXT NOT NULL,
    model      TEXT NOT NULL,
    scored_at  TEXT NOT NULL
);
```

`evaluations.story_id` is unique: one score per story. A missing evaluation
means "never successfully scored," which is the signal to call the LLM.
Timestamps are UTC ISO-8601 text. SQLite has no native datetime type worth
adopting here.

On first open, seed one user (`username = 'default'`) if `users` is empty.
Every story row uses that user's id. The column exists so phase 4 does not
have to retrofit a user onto a populated table. Nothing in the CLI
accepts a user flag.

### 5.4 Re-run

For each fetched story, look up `(user, source, external_id)`.

- Evaluation exists: update `title`, `url`, `points`, `comments`, and
  `updated_at`. Do not insert another evaluation. Do not call the LLM.
  Points and title drift between runs; the score does not, until a future
  rescore command exists.
- No evaluation: score, then insert the story (or update it, if a previous
  attempt stored the story and crashed before the evaluation) and the
  evaluation in one transaction. A crash between the two must not be
  possible; the next run would otherwise either rescore a stored evaluation
  or skip an unscored story.
- Score failed (`evaluate_story` returns `None`): write nothing. The next
  run will try again. v1's "every candidate failed on the first story →
  exit 1" rule is unchanged. A story skipped as already scored does not
  count as that first story.

Dedup is per story, not per calendar day. Yesterday's score is still the
score.

### 5.5 Read path

`radar feed` selects evaluations for the default user with
`score >= threshold`, ordered by `score` descending, then `scored_at`
descending. Default threshold is `radar.score_threshold`. `--threshold`
overrides it for that invocation so dropping 80 → 50 is a flag, not a
rescan and not an edit followed by a rescan.

The command prints stored fields only. It does not fetch sources, does not
open a provider client, and does not require the API keys to be used — but
this slice does not special-case settings loading. If `get_settings()`
already requires the keys, `radar feed` may keep requiring them. Do not add
a second settings model just to make `feed` runnable without keys.

### 5.6 Markdown writer

Keep `writer.py` and the `output/news_YYYY_MM_DD.md` path.

Change what it is given. Today `scan` passes only the stories scored in
this invocation that cleared the threshold, and `write_report` overwrites
the file. Once re-runs skip already-scored stories, that overwrite would
replace a useful report with a near-empty one.

After persist, render the report from the same rows `radar feed` would
print at the configured threshold (not a `--threshold` override; the file
follows config). Filename stays `news_{today}`. The file is an export of
the current stored feed, not a journal of stories first seen today.

### 5.7 File location and config

Database path is a code-level default, same pattern as `output_dir` and
`prompt_path`: not a required TOML key, overridable by env for tests.

- Default: `data/radar.sqlite`, relative to the process cwd (same relativity
  as `output_dir = Path("output")`).
- Gitignore the file. Do not commit a database.
- Tests use a temporary file. No test touches `data/radar.sqlite`.

No new secret. No new TOML section required for the slice to run.

### 5.8 Component layout

Still `apps/radar`. Add a small store module; do not put SQL in `cli.py`.

```
apps/radar/src/radar/store.py   # open db, ensure schema, seed user,
                                # upsert story, insert evaluation,
                                # has_evaluation, list_feed
apps/radar/tests/test_store.py
```

`cli.py` calls the store from `scan` and grows a `feed` command. `models.py`
does not grow a persistence model unless a query result needs one; returning
plain rows or a small pydantic model local to the store is fine. Do not
relax `Story.external_id`.

### 5.9 Failure and edge cases

- Empty or missing `external_id`: refuse at the store. Do not call the LLM
  for a story the store would reject. Fetch-time skip remains the normal
  path.
- Duplicate `(user, source, external_id)`: update the story, never a second
  story row. The unique constraint is the backstop, not the control flow.
- `url`, `points`, `comments` stay nullable. Ask HN and RSS already produce
  stories without them.
- Concurrent `radar scan` processes are out of scope. SQLite's default
  locking is enough for a single user; do not add a worker queue.
- A corrupt or unreadable database file fails the command loudly. Do not
  silently recreate over it.

## 6. Library choices

No new dependency. `sqlite3` is in the stdlib. Do not add SQLAlchemy,
Alembic, or a driver.

This matches v1's rule that a library is proposed before it lands in
`pyproject.toml`. Nothing is proposed here.

## 7. Decisions

1. **Store after the LLM call, score included.** A later read never calls
   the model. Below-threshold scores are kept so the threshold is a filter.
2. **`external_id` stays mandatory and non-empty.** No synthesized ids.
3. **One seeded user.** Column from day one, no user flag.
4. **Skip the LLM when an evaluation exists. Refresh story metadata anyway.**
5. **Markdown becomes an export of the stored feed** so a re-run cannot
   wipe the report. The writer stays.
6. **Do not import old markdown files.**
7. **Stdlib SQLite only.**

Left for a later PRD, not blocking this slice:

- Rescore when the prompt changes, and whether old evaluations are kept.
- DB-backed prompts (vision phase 3).
- A second source (vision phase 1). The unique key is already
  source-agnostic; Lobsters would put its own story id in `external_id`.
- Moving the file off the laptop (Postgres, hosting).

## 8. Testing

- Store tests against a temporary SQLite file: schema and seed idempotent
  across two opens; insert then read back score, reasoning, model, and
  timestamps; unique `(user, source, external_id)`; second insert of the
  same key updates points and does not add a second evaluation; blank
  `external_id` is rejected; feed filter excludes `score <= threshold` and
  includes the same row when the threshold drops.
- CLI test: a story already evaluated is not passed to the evaluator; a
  story without an evaluation is. Markdown content matches the stored
  above-threshold feed, including stories scored on a previous invocation.
- No live network. No new library. Existing `respx` / `CliRunner` patterns
  stay the ones to copy.
