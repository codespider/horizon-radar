# PRD: radar — content-aware scoring and reader ratings

Date: 2026-12-19
Status: Draft
Parent: `_docs/vision.md` ("Feedback loop: thumbs up / down"), `_docs/prds/radar/PRD.md`

## 1. Problem

The goal is a feed worth the reader's limited time. Today the model sees only
title, URL, points and comment count, so it scores what a headline promises,
not what the link delivers.

Four stories from the live feed (2026-12-19), all scored by
`nemotron-3.5-bolt-e4b`:

| Story | Score | Reader's verdict |
|---|---|---|
| Keycloak authentication bypass (NVD page) | 95 | Okay, but nothing more to read than the headline |
| Anna's Archive Torrent Swarm Triage | 85 | Mildly interesting status page; poor pick |
| The Future of Libjpeg-Turbo (GitHub) | 85 | The value is in the HN discussion (LLMs now fixing more bugs) |
| Contabo got pwned | 85 | Bullseye |

The bullseye and the poor pick have the same score. Two things are missing:

1. **Substance.** "Is this topic relevant?" differs from "is there something
   here worth reading?".
2. **Ground truth.** Nothing records what the reader actually thought.

## 2. Goals

- The reader can rate any story in the feed in one tap, and change the rating.
- Ratings are stored with what the model said at the time.
- The model reads the page and the HN discussion before scoring.
- The feed says where the value is: article, discussion, or headline only.
- Ratings change what gets picked next: after a Skip, similar stories rank
  lower.

## 3. Non-goals

- No model training and no automatic rewriting of the prompt file.
- No accounts, signup or multi-user UI. One reader.
- No new sources, no React frontend, no client-side JavaScript.
- No rescoring of stories already in the database.
- No PDF, video or JavaScript-rendered page extraction.

## 4. Phases

Ratings ship first. They are small, and they start collecting the labels
needed to judge whether phase 2 is an improvement. Phase 3 uses those labels
to steer scoring.

## 5. Phase 1 — reader ratings

### 5.1 Behavior

- Each story gets three buttons: **Bullseye**, **Okay**, **Skip**.
- Optional reason on Okay or Skip: `headline was enough`, `not my topic`,
  `thin content`, `discussion was the good part`.
- One rating per story. Rating again replaces it.
- Skip hides the story from the default feed (`?show=all` shows it).
- Buttons are plain HTML form posts that redirect back to the feed.

Three levels replace the thumbs up/down in `vision.md`, because "okay" and
"bullseye" are different answers in the examples above.

### 5.2 Data

New table, so the scanner's upsert on `ranked_stories` cannot overwrite a
rating:

```sql
CREATE TABLE IF NOT EXISTS story_ratings (
    user_id        text NOT NULL,      -- 'default' for now
    source         text NOT NULL,
    external_id    text NOT NULL,
    rating         text NOT NULL CHECK (rating IN ('bullseye', 'okay', 'skip')),
    reason         text,
    score_at_rating integer NOT NULL,
    model          text NOT NULL,
    prompt_version text,
    rated_at       timestamptz NOT NULL,
    PRIMARY KEY (user_id, source, external_id)
);
```

Same Aurora DSQL constraints as today: no foreign keys, one DDL per
transaction. `radar_app` gets SELECT, INSERT and UPDATE on this table only.

### 5.3 Access control

The site is public, so writes need protection:

- `GET /login` takes a secret token once and sets a signed `HttpOnly`,
  `Secure`, `SameSite=Strict` cookie. The token is submitted by POST, never in
  the URL, and stored in SSM.
- `POST /rate` rejects requests without a valid cookie.
- Anonymous visitors see the feed without buttons or ratings.
- CSP changes from `form-action 'none'` to `form-action 'self'`.

**Check before building:** if CloudFront reaches the Function URL through
Origin Access Control, POST bodies need a payload hash header that an HTML
form cannot send.

## 6. Phase 2 — content-aware scoring

### 6.1 What the model reads

- **Article:** fetch the URL, extract main text, truncate to about 6,000
  tokens. Proposed library: `trafilatura` (new dependency; check Lambda size).
- **Discussion:** top HN comments from the Algolia `/items/{id}` endpoint,
  truncated to about 2,000 tokens.
- If a fetch fails, score on what is available and record it. A fetch failure
  never fails the scan.

### 6.2 What the model returns

```json
{"score": 0, "read": "article|discussion|headline", "reasoning": "one sentence"}
```

- `score` means "worth this reader's time to open", not topic relevance.
- `read = headline`: the title and summary already say it all. Scores below
  the threshold, even when the topic matters.
- Bare reference pages (CVE records, vendor advisories, release notes) are
  `headline`. They earn a higher score only with something to learn from: a
  write-up, root-cause analysis or exploit walkthrough, or a discussion that
  adds it.
- `read = discussion`: the feed links to the HN thread as the primary link
  (the libjpeg case).
- Status pages, dashboards and landing pages score low (the Anna's case).
- The prompt includes the four stories above as worked examples. Use them in
  the prompt only, not in the eval set.

### 6.3 Data

- `ranked_stories`: add `read_hint` and `content_status`
  (`full`, `article_only`, `discussion_only`, `title_only`).
- New table `story_content` (`source`, `external_id`, `article_text`,
  `comments_text`, `fetched_at`), so evals can replay the exact input without
  slowing the feed query.

### 6.4 Safety

Story URLs are untrusted input, fetched from inside our Lambda:

- Only `http`/`https`; block private, loopback and link-local addresses,
  re-checking after each redirect.
- Limit redirects, response size and time; accept only text content types.
- Page and comment text is data: delimit it in the prompt and tell the model
  to ignore instructions inside it. Output stays schema-validated.

### 6.5 Cost and fit

- Inputs grow from about 100 tokens to about 8,000, so latency and free-tier
  rate limits matter. 30 stories must still finish within the Lambda timeout.
- The model order was chosen on title-only input. Rerun `apps/radar/evals/`
  with content before picking models or keeping the threshold at 50.
- A story is scored once, so its discussion may still be small at scan time.

## 7. Phase 3 — learn from ratings

- At scan time, add recent ratings (title, domain, rating, reason) to the
  scoring prompt as examples of this reader's taste. Start with the latest 30,
  mixed across all three levels.
- A Skip lowers similar stories. It is not a permanent topic block: one
  skipped Keycloak CVE page should not hide a good Keycloak post-mortem.
- The reason tells the model what was wrong: `not my topic` is about the
  subject, `headline was enough` and `thin content` are about the page.
- `prompt_version` keeps hashing the prompt file only. Store the number of
  examples used with each score, so results stay comparable.
- Ship only if replaying held-out rated stories does better with examples
  than without.

## 8. Success measures

- Phase 1: most stories the reader opens get a rating; 50 or more ratings
  collected before phase 2 is judged.
- Phase 2: on those rated stories, fewer Skips at or above the threshold and
  no Bullseyes pushed below it, compared with the title-only prompt.
- Phase 3: fewer repeat Skips for the same reason.
- Ongoing: share of the top 10 rated Bullseye or Okay rises.

## 9. Open questions

None on product behavior. The CloudFront check in 5.3 is still to be done.
