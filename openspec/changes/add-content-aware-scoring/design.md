# Design

## Context

`run_scan` fetches front-page stories, skips stored ones and calls `evaluate_story`, which sends title, URL and counts. The HN source already uses Algolia. `outbound-egress` requires an exact host allowlist, but no code enforcing it was found in `apps/radar`. The model order in `settings.toml` was chosen from title-only evals.

## Goals / Non-Goals

**Goals:** judge on content; never fail a scan because a page is unreadable; no SSRF from story links.

**Non-Goals:** PDFs, video, JavaScript rendering, rescoring stored rows, using ratings, implementing the API-host allowlist (a separate gap to fix in its own change).

## Decisions

- **Extraction with `trafilatura`.** A stdlib HTML-to-text pass keeps navigation and boilerplate, which wastes the token budget.
- **Separate `httpx` client for articles**: `trust_env=False`, no auth, redirects followed by hand (max 5), 10 s timeout, 2 MB cap, `text/*` and XHTML only.
- **Address pinning**: resolve the host, reject if any address is not global, then connect to the checked IP with the original `Host` header and TLS server name. Checking and then letting the client resolve again would allow DNS rebinding.
- **Comments in Hacker News's own ranking.** The official API (`hacker-news.firebaseio.com/v0/item/{id}.json`) lists a story's `kids` best first. Take the top-ranked ones with their first replies, plus a few of the newest, until the budget is full. Algolia was rejected for this: it gives no ranking or votes. The new host joins the source API allowlist.
- **Budgets by characters** (about 24,000 article, 8,000 comments, set in `settings.toml`), approximating 6,000 and 2,000 tokens without a tokenizer.
- **The headline cap is applied in code** (`min(score, threshold - 1)`), not trusted to the prompt. The model's raw score is logged.
- **Schema**: nullable `read_hint` and `content_status` on `ranked_stories` (migration script), new `story_content(source, external_id, article_text, comments_text, fetched_at)`. Content is written before the story row, so a failure leaves at most an unused content row.
- **Prompt** uses the four PRD stories as worked examples. They are excluded from eval sets.
- **Evals** replay stored content and take labels from ratings: `bullseye` and `okay` useful, `skip` not. Report Skips at or above the threshold and Bullseyes below it, old prompt against new.

## Risks / Trade-offs

- [Inputs about 80 times larger hit free-tier limits or time out] → Eval latency and failures per model before reordering; reruns skip stored stories.
- [Small non-reasoning model judges long input poorly] → Eval chooses the order and threshold.
- [`trafilatura` and `lxml` push the zip over 50 MB] → Check in task 1.1 before building on it.
- [Early scans see thin discussions] → Accepted; stories are scored once.
- [Some sites block the fetch] → Falls back to discussion or title.

## Migration Plan

1. Run the column migration, create `story_content`, grant `radar_ingestion` SELECT, INSERT, UPDATE on it.
2. Deploy the API, then the scanner.

Rollback: redeploy the previous zips; new columns and table can stay.
