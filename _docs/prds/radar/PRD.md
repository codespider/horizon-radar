# PRD: radar — relevance scanner for a senior engineer

Date: 2026-09-19
Status: Draft — libraries pending approval (see §6)

## 1. Problem

Hacker News front page is noisy relative to what's useful for one specific
reader (a senior engineer). This tool scans content sources — HN first, more
to follow in later iterations — asks a free LLM (via OpenRouter) to judge
relevance/usefulness per item, and writes only the items that clear a
threshold to a local dated markdown file.

## 2. Goals

- Discover currently available **free** models on OpenRouter at runtime
  (the free catalog changes weekly — do not hardcode a model id as "the"
  answer; see §7 Open Question 1).
- Pull recent items from configured sources (HN first: title, url, points,
  comments, HN item id).
- Source-agnostic core — scoring, filtering, and writing don't know which
  source an item came from, so adding a new source later is one new module,
  not a pipeline change.
- Score each item 0–100 for "useful/relevant to a senior engineer" using a
  free OpenRouter model.
- Classify score > 80 as **useful**.
- Write useful items to `news_YYYY_MM_DD.md` locally.
- Ship as a CLI (Typer), not a service/API.
- Config and the evaluation prompt live outside the codebase and outside git.

## 3. Non-goals (v1)

- No scheduling/cron — invoked manually (`just` recipe or direct CLI call).
- No web UI or API server.
- No persistence beyond the flat markdown file (no DB).
- No multi-user / auth concerns.

## 4. User flow

```
$ radar scan
→ loads .env (OPENROUTER_API_KEY) + prompt file (path from settings)
→ fetches free model catalog from OpenRouter, picks configured model
  (falls back / errors clearly if that model id is no longer free)
→ fetches N recent HN stories
→ for each story: calls the model with the configurable prompt, parses a
  structured {score, is_useful, reasoning} response
→ filters score > 80
→ writes ./output/news_2026_09_19.md with the useful stories + scores
→ prints a summary table to the terminal
```

Optional secondary command: `radar list-free-models` — prints the live
free-tier catalog (id, context length, provider) so the model id in config
can be picked/updated deliberately instead of guessed.

## 5. Design

### 5.1 HN as the first source

Two viable options, evaluated during research:

| Option | Pros | Cons |
|---|---|---|
| **Algolia HN Search API** (`hn.algolia.com/api`) — official Algolia-powered HN API, JSON | Structured JSON, includes points/comments (lets us pre-filter noise before spending an LLM call), stable, no RSS parsing needed | Not literally "RSS" |
| Native HN RSS (`news.ycombinator.com/rss`) | Zero dependency, maintained by YC directly | Front page only, ~30 items, no points/comment metadata, no filtering |
| `hnrss.org` (third-party, Algolia-backed) | Rich filtering via query params (points, keyword, count up to 100) | Third-party dependency, RSS parsing overhead for something already available as JSON |

**Recommendation:** Algolia HN Search API as primary (direct hit, JSON, gives
points/comments for a cheap pre-filter before the LLM call). Native RSS
(`news.ycombinator.com/rss`) as a documented fallback since the user
explicitly allowed "RSS if they have one" and it has zero third-party
dependency. Both are read-only, unauthenticated, no API key needed.

### 5.2 Multi-provider scoring

Two free LLM providers, tried in order per `llm.provider_order` (default
`["nvidia", "openrouter"]`) — NVIDIA first since it measured ~5x faster
per call in practice; OpenRouter as fallback once NVIDIA's candidates are
exhausted. Both speak the same OpenAI-compatible chat-completions shape, so
`radar/providers.py` defines one small `LLMProvider` protocol
(`chat_completion(model_id, system_prompt, user_content) -> str`) and one
shared `ProviderError(retryable: bool)`; `openrouter.py` and `nvidia.py`
each implement it, each constructed with the `base_url` from its
`llm.<provider>.base_url` setting rather than a hardcoded constant.
`evaluator.py` doesn't know or care which provider a candidate belongs to —
it just walks an ordered `list[tuple[LLMProvider, str]]` built by `cli.py`
from `llm.provider_order`.

NVIDIA (`build.nvidia.com`) has no programmatically discoverable free-tier
catalog — investigated directly: the catalog page's data endpoints
(`/models.md`, and the RSC endpoint with `rsc: 1`) both sit behind an AWS
WAF JS challenge (HTTP 202, empty body, `x-amzn-waf-action: challenge`),
not bypassable without either a headless browser solving that challenge or
copied session/WAF tokens — both ruled out. The `/v1/models` inference API
(the one this app actually calls) returns the full catalog with no
pricing/tier metadata at all, so it can't distinguish free from paid
either. The only documented workaround is probing every model with a real
inference call, which was also ruled out (real spend/quota just to check
availability). Given that, `llm.nvidia.models` is a manually curated,
ordered list instead of a discovered one — tried in sequence, same
retry-then-next-candidate handling as OpenRouter's fallback models. Once
the whole list is exhausted, the chain moves to the next provider.

#### OpenRouter free model discovery

`GET https://openrouter.ai/api/v1/models`, filter to entries where
`pricing.prompt == "0"`. The catalog is volatile (confirmed via research —
free-tier listings changed from 20 → 14 → 23 models across a few weeks in
2026), so:
- `llm.openrouter.models` (curated, ordered) is a **setting**, not a
  constant in code, and is **not assumed to stay free** — nothing in
  OpenRouter guarantees that, which is exactly why the next two points
  exist instead of trusting the setting.
- `list-free-models` lets the curated list be refreshed deliberately.
- At scan time, verify every model in `llm.openrouter.models` is still in
  the free list; fail fast with a clear message naming the stale ones (not
  a silent paid-tier charge) if any aren't.
- The curated list is supplemented, not replaced, by the live free catalog
  (sorted by context length) as further fallback candidates — so a model
  disappearing from the catalog degrades to "try the next free model,"
  while a curated model going *paid* is still caught by the check above.
- Routing aliases (`openrouter/*` ids, e.g. `openrouter/auto`,
  `openrouter/free`) are excluded from the free list entirely — they pick a
  different underlying model per request, so neither their per-call pricing
  nor "which model actually served this" can be pinned down or reported.
  Not a guaranteed free model, so not a valid candidate.

**Per-request failure handling** (rate limit / 5xx / timeout on a scoring
call, distinct from a model going paid) — provider-agnostic, applies to the
whole ordered candidate chain across both providers:
- Retry once on the same candidate with backoff for retryable errors (429,
  5xx, timeout).
- Still failing → fall back to the next candidate (next OpenRouter model by
  context length, or the next provider entirely), and retry once more.
- Still failing → skip that one story (log a warning with the HN item id),
  don't abort the run — one bad story shouldn't cost the rest of the scan.
- If the very first story fails on every candidate across every provider
  (all providers down, both API keys bad) → fail the whole run fast and
  loud, since that signals a systemic problem, not a per-story fluke.
- Terminal summary reports which `provider:model` actually served each
  story (e.g. `nvidia:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`), so a
  silent fallback is still visible.

### 5.3 Config & prompt

Split by sensitivity — only the actual secret is gitignored; everything else
is reviewable config and belongs in git like any other setting:

- **Secrets** (`.env`, gitignored at repo root): `openrouter_api_key`,
  `nvidia_api_key`. Both `SecretStr` in `settings.py` — never appear in
  `repr()`/`str()`/`model_dump()`, only unwrapped via `.get_secret_value()`
  at each provider client's construction. `.env.example` is committed at
  repo root documenting both required keys.
- **Config** (`config/settings.toml`, **checked in**), grouped into nested
  sections rather than one flat namespace — pydantic sub-models
  (`RadarConfig`, `SourcesConfig`/`HackerNewsConfig`, `LLMConfig`/
  `LLMProviderConfig`) mirror the TOML's own `[section]` nesting:
  - `[radar]`: `score_threshold` (default 80), `story_limit`.
  - `[sources.hackernews]`: `enabled`, `backend` (`algolia` | `rss`),
    `base_url`. One block per source — adding a new source later means one
    new nested config model + one new TOML section, not new flat fields.
  - `[llm]`: `provider_order` (ordered list, default
    `["nvidia", "openrouter"]`).
  - `[llm.nvidia]` / `[llm.openrouter]`: each provider's `base_url` and its
    curated `models` (ordered list, non-empty — enforced by
    `Field(min_length=1)` so an enabled provider with zero models is a
    validation error, not a silently-empty candidate list).
  - `output_dir`, `prompt_path` stay flat, top-level (see below).

  None of this is secret, so hiding it in a gitignored file just makes runs
  non-reproducible and diffs invisible in review. Every field above is
  **required** (no code-level default) — a missing key is a loud validation
  error at startup, not a silently stale fallback.
- **Typed settings** — `pydantic-settings.BaseSettings` reading both:
  `env_file=".env"` for the secret, plus its `TomlConfigSettingsSource`
  pointed at `config/settings.toml` for everything else (needs the
  `pydantic-settings[toml]` extra). Env vars still override either for
  one-off runs.
- **Prompt** — plain text/markdown file, path supplied via `prompt_path`
  setting, default e.g. `config/prompt.md`. This one *is* gitignored — add
  `config/prompt.md` to `.gitignore`; commit `config/prompt.example.md` as
  the template so the repo is self-documenting without leaking the tuned
  prompt.
- Rationale for text file over YAML/TOML for the prompt itself: it's one
  free-form blob, not structured data — see chat answer to Q7. Revisit if
  we need multiple named/versioned prompts later.

### 5.4 Scoring contract

LLM is asked to return structured JSON, validated through a Pydantic model
before use — reject/retry once on a validation failure rather than trusting
raw text:

```python
class RelevanceScore(BaseModel):
    score: int = Field(ge=0, le=100)
    is_useful: bool
    reasoning: str
```

(`is_useful` still derived from `score > 80` in code — the model's own
boolean is a sanity check, not the source of truth, to keep the threshold
change in one place.)

### 5.5 Proposed component layout

New uv workspace member under `apps/`, following the existing convention in
`apps/api` (own `pyproject.toml`, `src/<pkg>/` layout, `requires-python >=
3.14`, `uv_build` backend), added to the root `[tool.uv.workspace] members`
list:

```
apps/radar/                # no __init__.py anywhere — PEP 420 namespace packages
  pyproject.toml
  src/radar/
    cli.py          # Typer app: `scan`, `list-free-models`
    settings.py     # pydantic-settings BaseSettings
    sources/
      base.py       # Source protocol: fetch() -> list[Story]
      hackernews.py # Algolia fetch + RSS fallback
    providers.py     # shared LLMProvider protocol + ProviderError
    openrouter.py   # catalog discovery, chat completion call
    nvidia.py        # chat completion call (no catalog discovery)
    models.py       # Story, RelevanceScore, ScoredStory (pydantic)
    evaluator.py     # builds prompt, walks provider/model candidate chain
    writer.py         # writes news_YYYY_MM_DD.md
  tests/
    test_sources_hackernews.py
    test_openrouter.py
    test_nvidia.py
    test_evaluator.py
    test_cli.py
  config/
    settings.toml        # committed, non-secret config
    prompt.example.md    # committed template
    prompt.md             # gitignored, real prompt
```

## 6. Library choices — PROPOSED, pending approval

Per instruction, nothing gets added to any `pyproject.toml` until approved.

| Library | Purpose | Why this one |
|---|---|---|
| `typer` | CLI | explicitly requested |
| `pydantic` (v2) | data models | explicitly requested |
| `pydantic-settings[toml]` | typed config from checked-in TOML + `.env` secret | Pydantic team's own settings library; `[toml]` extra needed for `TomlConfigSettingsSource` |
| `httpx` | HTTP client (OpenRouter + Algolia HN API) | modern, sync+async, pairs with `respx` for tests, no need for the heavier `openai` SDK since OpenRouter is a plain REST call |
| `pytest` | testing | explicitly requested |
| `respx` | mock `httpx` calls in tests | avoids real network hits / burning API quota in CI |

Not proposing yet, only if native RSS path is chosen instead of Algolia JSON:
- `feedparser` — RSS parsing (only needed if we go the RSS route as primary
  rather than fallback)

Not proposing:
- `python-dotenv` — unnecessary, `pydantic-settings` already depends on it internally
- `openai` SDK — unnecessary for a single REST call to an OpenAI-compatible endpoint

## 7. Open questions

1. **Model selection heuristic** — **Resolved.** Explicit config default
   (e.g. `openai/gpt-oss-20b:free`) as the starting pick, `list-free-models`
   for manual override. It is validated (§5.2) and has an automatic fallback
   chain on failure or on going non-free, rather than a static assumption of
   permanence — see §5.2 for the fallback behavior.
2. **Re-run behavior** — **Resolved: overwrite.** Fresh scan of the current
   front page each time.
3. **Story volume vs. rate limits** — **Resolved: start with `story_limit =
   30`**, well under free-tier limits (~20 req/min, ~200/day per model).
   Revisit if this proves too low in practice.
4. Workspace member name — **Resolved: `apps/radar`**, package `radar`, CLI
   command `radar`. Drops the HN-specific name now that HN is just the first
   of several planned sources.

## 8. Testing strategy

- `respx` fixtures for both OpenRouter and HN-source HTTP calls — no live
  network access in the test suite.
- `typer.testing.CliRunner` for CLI-level tests.
- Pydantic model validation tested directly (malformed LLM JSON → rejection
  path).
