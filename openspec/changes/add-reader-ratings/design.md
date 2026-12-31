# Design

## Context

`apps/api` is a read-only FastAPI app on Lambda behind `radar.codespider.sh`, with a no-JavaScript Jinja2 page and CSP `form-action 'none'`. All SQL lives in `radar_db.StoryRepository`. The scanner upserts `ranked_stories`, so ratings cannot live in that table. Schema and grants are applied by hand. The CloudFront configuration is not in this repository.

## Goals / Non-Goals

**Goals:** one-press rating from a phone, keep the CloudFront security setup, no new dependency, ratings that survive rescans.

**Non-Goals:** sign-in or any access control, multiple users, ratings in `/feed`, `/text` or `radar feed`, using ratings in scoring.

## Decisions

- **New table `story_ratings`** with the columns in PRD 5.2. `user_id` is always `default`. Alternative, columns on `ranked_stories`, rejected: it mixes scanner and reader writes and widens the API role's write access.
- **Skip is filtered in SQL** (`NOT EXISTS`) before `LIMIT`. Filtering in Python would return short pages.
- **One form per story** posting to `POST /rate`: a reason `<select>` and three submit buttons. The reason is dropped for `bullseye`. The response is a `303` to a relative URL, so it works behind CloudFront.
- **`static/rate.js` sends the rating** with `x-amz-content-sha256`, then reloads. CloudFront uses Origin Access Control, which needs that hash on POST. Disabling it was rejected: a public Function URL would bypass CloudFront, WAF and rate limiting.
- **Form bodies are parsed with `urllib.parse.parse_qs`**, avoiding `python-multipart`.
- **Server takes score, model and prompt version from the stored row**, never from the form.
- **No sign-in**, by the owner's choice while there is one user.

## Deployment check (2026-12-19)

- `POST https://radar.codespider.sh/health` returns CloudFront `403`: "supports only cachable requests". The behavior allows GET and HEAD only, so it **must be changed to allow POST** (and must forward the query string).
- POST was then allowed. A form POST returned `403` signature mismatch, so Origin Access Control signs requests.

## Risks / Trade-offs

- [The site is public, so anyone can rate or skip stories] → Accepted. Nothing is deleted and `?show=all` recovers. Add sign-in before adding users.
- [Rating needs JavaScript in production] → Accepted; reading does not. [CloudFront may cache the page] → Send `Cache-Control: no-store` on the page.
- [API role gains write access] → Grant SELECT, INSERT, UPDATE on `story_ratings` only.

## Migration Plan

1. Create the table (migration V003, one DDL per transaction) and apply the grants by hand.
2. Deploy the API. The new code needs the table, so the order matters.

Rollback: redeploy the previous zip; the table can stay.
