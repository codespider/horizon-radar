# Proposal

## Why

The feed at `radar.codespider.sh` is a plain-text dump: it hides the model's one-line reasoning (the most useful field), shows raw ISO timestamps and model ids, and gives no link to the Hacker News discussion. The data is good and the page makes it hard to read, so a small amount of presentation work is the cheapest way to make the product look good.

## What Changes

- `GET /` returns a polished server-rendered HTML page (Jinja2 templates with autoescape, styled with the vendored Pico CSS design system plus a small stylesheet of our own): cards in rank order, with score badge, linked title and domain, points and comments linking to the HN discussion, the model's reasoning, relative age, model and prompt version as quiet secondary text. It works on a phone and follows the visitor's light or dark preference. No JavaScript, no external fonts, scripts or images; the CSS is served by the API itself under `/static`.
- `/feed` stays the stable JSON contract, so a React frontend can replace the page later (roadmap phase 4) without changing the API.
- **BREAKING**: the plain-text list moves from `GET /` to `GET /text`, with the same content as today.
- `GET /feed` (JSON) and `GET /health` are unchanged. Ordering, `limit`, `min_score` and the score threshold behave the same on `/` and `/text` as they do on `/feed`.
- Story titles, URLs and reasoning come from the internet and a model, so the page escapes everything it prints, links only `http` and `https` URLs, and is served with a Content-Security-Policy that forbids scripts.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ranked-feed-api`: the plain-text list moves to `GET /text`; adds the HTML ranked page at `GET /`, its same-origin stylesheet, and the rules for rendering untrusted story data safely.

## Impact

- `apps/api`: Jinja2 template, page rendering module, vendored CSS under `static/`, `app.py` routes, static mount and response headers, tests. One new runtime dependency (`jinja2`, which brings `markupsafe`) and one vendored MIT-licensed CSS file with recorded provenance. No database or schema change, no infrastructure change (the CloudFront setup must forward `/static/*` to the Lambda; this is checked at deploy).
- Anything that fetches `/` expecting plain text (scripts, curl) must switch to `/text`.
- README API section. Deploy with `just lambda-deploy api`; the scanner Lambda is untouched.
