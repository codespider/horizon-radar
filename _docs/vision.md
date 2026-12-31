# Vision & roadmap

Date: 2026-10-17

## North star

A personal intelligence system: scan many sources, keep only what's
actually relevant to the reader, and surface it as a fresh, personalized
feed — without the reader having to manually sift noise every day.

## Where we are today

`apps/radar` (v1, see `_docs/prds/radar/PRD.md`) is the first slice: a
manual CLI that scans Hacker News, scores stories against a free LLM
provider chain, and writes useful ones to a local markdown file. Single
source, no persistence, no UI, no scheduling — by design, per that PRD's
non-goals.

## Roadmap

Rough phase order, not a commitment to timing or exact scope — each phase
gets its own PRD (like `radar`'s) before implementation starts.

### 1. Multi-source scanning
Add more well-known sources first (think: Lobsters, Reddit tech subs,
specific blogs/RSS feeds, arXiv, GitHub trending — exact list TBD),
reusing the `Source` protocol already in `apps/radar`. Open-ended internet
scanning (arbitrary URLs, crawling) comes later — well-known sources are
the tractable, lower-risk step first.

### 2. Persistence
Move scan results into a database instead of flat markdown files. Enables
history, dedup across runs, and is the foundation phases 3-5 build on —
can't have configurable/DB-backed prompts or a feed UI without somewhere
to store state. Schema includes a user/owner column from the start (even
though nothing populates it but a single default user until phase 4) —
cheap to add now, expensive to retrofit once there's a UI and real data
depending on it.

Slice PRD: `_docs/prds/radar/PRD-persistence.md`. Local SQLite, store every
scored item (score included), `external_id` mandatory, `radar feed` reads
it back. Not implemented yet.

### 3. Configurable relevancy ranking
Score with a free LLM model against prompts pulled from the database
instead of a static local file — so scoring criteria can change without a
code deploy, and eventually differ per area/user (phase 4).

### 4. Web UI
Login, user-defined "areas," a mix of built-in and custom sources,
per-area prompts for scoring, and a presented feed. This is where the
system stops being "one person's CLI tool" and becomes multi-user /
multi-area — a significant jump from everything before it. Hosting/stack
for this is intentionally undecided for now — figure it out when we get
there, not before.

### 5. Scheduling — Apache Airflow
Locked in: Airflow. Partly a deliberate learning choice, and it also fits
the job well once phase 1 lands multiple sources — independent
per-source scan tasks fan in to shared scoring and persistence steps,
which is a natural DAG shape rather than a single cron entry pretending
to be one task.

Rough DAG sketch (one task per source once phase 1 ships; today it'd just
be a single `scan_hackernews` task feeding straight into `score`):

```
scan_hackernews   \
scan_lobsters      }---> score ---> persist
scan_reddit        /
```

- `scan_<source>` — one task per enabled source, run in parallel, each
  wrapping that source's existing `Source.fetch` (`apps/radar/src/radar/sources/`).
- `score` — fans in every source's results, runs the evaluator/provider
  fallback chain per item (phase 3's DB-backed prompts once that lands;
  the current static prompt file until then).
- `persist` — writes results to the database (phase 2) instead of a flat
  markdown file.
- Scheduled `@daily` via a single Airflow DAG.
- Local/learning setup: `airflow standalone` (bundled scheduler +
  webserver + SQLite metadata) is enough to build and run this personally
  — no Postgres/Celery/Kubernetes executor needed just to learn Airflow or
  run a single daily DAG. Revisit only if this needs to run somewhere
  other than a personal machine.

## Scoring quality & automated evals

Scoring quality is the product: a feed is only as good as the model's
judgment. We stopped picking models by size/reputation after a manual
bake-off (2026-12-18).

Setup: 44 live HN stories hand-labeled useful / not useful against the
prompt's rubric (33 clear, 11 ambiguous excluded), scored by each NVIDIA
free-tier candidate with the real prompt. Labels were by one person from
title/URL only, so directional, not rigorous.

What we learned:
- **Bigger / reasoning is not better for this task.** It's one-shot
  classification of a headline. `nemotron-3.5-bolt-e4b` (non-reasoning):
  AUC 0.97, 0 failures, ~1s. `120b-vl`: AUC 0.99 but ~7s and very strict —
  at `score_threshold = 50` it drops over half the useful stories.
  `lightning-30b` (reasoning): 7/44 failures (null/truncated output), ~23s,
  and false positives. The 550b model hung past the 60s timeout.
- **Each model has its own score scale**, so a fixed `score_threshold` means
  different things per model. Fallback models make the threshold
  inconsistent; judge calibration per model, not just ranking.
- **`is_useful` is less precise than the score threshold** (bolt: 3 false
  positives vs. 0). The score is the signal to trust.
- **Model IDs rot**: the 120b ID we had was end-of-life (HTTP 410). The
  curated list needs a health check.

Outcome: the model order is now bolt, 120b-vl, lightning, 550b. A rewritten
prompt (anchored score bands, tells the model it only sees the title and
domain, excludes policy/politics, `is_useful` iff score >= 50) raised recall
at threshold 50 from 0.80 to 0.90 (bolt) and 0.50 to 0.90 (120b-vl) on a
holdout labeled before scoring, and made the two models' scales agree. The
labeled sets, prompt variants and runner now live in `apps/radar/evals/`.

Direction: automate this eval so scoring stays consistently good as models,
prompts and sources change.
- Keep a versioned labeled set of stories (title, URL, label) in the repo,
  grown from real scan output, with ambiguous items tracked separately.
- A repeatable command runs every configured candidate over the set and
  reports per-model AUC, precision/recall at the configured threshold,
  failure rate and latency.
- Run it on any change to the prompt, threshold or model list (and
  periodically, since free-tier models change), and use it to choose model
  order and per-model thresholds instead of by hand.
- Also check model availability (catch EOL IDs like the 410 above).
- Open: labeling is one person's taste today. Phase 4's per-user areas and
  prompts will need per-area labeled sets.

### Feedback loop: thumbs up / down

Hand-labeling doesn't scale, but reading the feed already is a judgment.
Capture it:
- Add thumbs up / thumbs down on each story in the feed, stored in the
  database (one vote per story, changeable), keyed to the story and to the
  `prompt_version` and model that scored it.
- Votes are the labeled set that grows by itself: export them into the eval
  data in `apps/radar/evals/` so the automated eval above runs on real
  taste, not just the hand-labeled sets.
- Next round of tuning uses them: compare votes against scores to find where
  the prompt, per-model thresholds or `score_threshold` disagree with the
  reader (high-scored thumbs-down, low-scored thumbs-up), then revise the
  prompt and re-run the eval before shipping.
- Open: the feed is read-only and unauthenticated today, so writing votes
  needs a small authenticated endpoint (the React frontend or phase 4's
  login may be the natural place); with several users, votes become
  per-user.

## Eventually

- Eventually, we can create a separate CloudFront behavior for /static/* with caching enabled.

## Open questions

- Exact source list for phase 1.
- Hosting/stack for phase 4's web UI — explicitly deferred, not a current
  blocker.
