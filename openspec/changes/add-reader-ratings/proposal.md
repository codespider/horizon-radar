# Proposal

## Why

Nothing records whether a story in the feed was worth the reader's time, so scoring cannot be judged or improved. Ratings come first because they collect the labels the next two changes need. See `_docs/prds/radar/PRD-ratings.md`, phase 1.

## What Changes

- Each story on the page can be rated Bullseye, Okay or Skip, with an optional reason, and re-rated later.
- Ratings are stored with the score, model and prompt version the story had when rated.
- A skipped story disappears from the default page; `?show=all` shows it.
- No sign-in: the app has one user for now. Anyone who can open the page can rate. Sign-in comes before other users do.
- The page gains rating forms and one small script, needed because CloudFront Origin Access Control requires a body hash on POST. The Content-Security-Policy allows same-origin scripts and posts, and inline data images for form controls.
- The API database role is no longer read-only: it can write the ratings table, and only that table.

## Capabilities

### New Capabilities
- `reader-ratings`: rating stories, storing ratings and acting on them.

### Modified Capabilities
- `ranked-feed-api`: the HTML page omits skipped stories, so it can differ from `GET /feed`.
- `feed-database`: a second table for ratings.

## Impact

`apps/api` (route, template), `libs/db` (schema, repository), `apps/api/sql/role.sql`, README. CloudFront must pass POSTs. No new dependency.
