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

## Open questions

- Exact source list for phase 1.
- Hosting/stack for phase 4's web UI — explicitly deferred, not a current
  blocker.
