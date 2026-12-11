# horizon-radar
Horizon Radar — A personal intelligence system for high-signal technical awareness.

See `_docs/vision.md` for where this is headed — today it's one CLI
(`apps/radar`) scanning one source; the roadmap covers more sources,
persistence, configurable scoring, a web UI, and scheduling.

A uv workspace monorepo. Python today; see `_docs/adr/0001-domain-first-polyglot-monorepo.md`
for how other languages plug in later.

## Layout

```
apps/radar/   CLI that scans content sources, scores relevance via free LLM
              providers, stores every scored story in a local SQLite file, and writes
              useful ones to a dated markdown report
_docs/        ADRs, design docs, and per-app PRDs
```

## Setup

```
cp .env.example .env   # fill in OPENROUTER_API_KEY, NVIDIA_API_KEY
just sync               # uv sync --all-packages
```

## Usage

```
just run-radar scan               # score new stories, store them, write output/news_YYYY_MM_DD.md
just run-radar feed               # print stored stories above the score threshold (no LLM calls)
just run-radar feed --threshold 50  # same, with a different threshold (no rescan needed)
just run-radar list-free-models   # list OpenRouter's current free-tier catalog
```

Scored stories are stored in `data/radar.sqlite` (relative to the working directory, gitignored;
override with the `DB_PATH` env var). Every scored story is kept, including ones under the
threshold; the threshold is applied when reading. A re-run of `scan` does not re-score stories
already stored, and the markdown report is regenerated from the stored feed, so it includes
stories scored in earlier runs. See `_docs/prds/radar/PRD-persistence.md`.

Non-secret config (which sources/providers/models, score threshold, story limit) lives in
`apps/radar/config/settings.toml` — see `_docs/prds/radar/PRD.md` for the design behind it.

## Other commands

```
just lock     # re-resolve dependencies, update uv.lock
just build    # build distributions for every workspace member
just clean    # remove build artifacts and the workspace virtualenv
just security # run all local security scans (audit, gitleaks, Ruff, Semgrep, zizmor)
```
