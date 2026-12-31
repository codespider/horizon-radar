# Proposal

## Why

The model scores from title, URL and counts only, so it rates what a headline promises. A bullseye story and a thin status page both scored 85, and a bare CVE record scored 95. See `_docs/prds/radar/PRD-ratings.md`, phase 2.

## What Changes

- Before scoring, the scanner reads the linked page and the Hacker News comments.
- The score means "worth this reader's time to open", not topic relevance.
- The model also says where the value is: `article`, `discussion` or `headline`.
- `headline` stories, including bare CVE records, advisories and release notes, stay below the threshold.
- For `discussion` stories the page's title links to the Hacker News thread.
- The fetched text is stored so evals can replay it.
- **BREAKING** (model contract): the model returns `read` and no longer `is_useful`.
- **BREAKING** (egress): the scanner fetches from arbitrary public hosts, using a separate client with no credentials.

## Capabilities

### New Capabilities
- `content-scoring`: what the scanner reads, how it fetches it safely, and what the judgment means.

### Modified Capabilities
- `outbound-egress`: the exact host allowlist applies to API requests, not to article fetches.
- `story-store`: rows record the read hint and content status; fetched text is kept.
- `ranked-feed-api`: discussion stories link to the thread; the JSON gains two fields.

## Impact

`apps/radar` (fetching, evaluator, prompt, evals), `libs/db` (two columns, one table, migration, grants), `apps/api` (template, JSON), radar Lambda package (new dependency `trafilatura`), scan time and free-tier token use. Independent of `add-reader-ratings`, but its ratings are how this change is judged.
