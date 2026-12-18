# Design

## Context

`apps/api/src/api/app.py` is a FastAPI app behind Mangum on a Lambda, fronted by `radar.codespider.sh`. `GET /` returns `render_text(...)` as `PlainTextResponse`; `GET /feed` returns `RankedStory` JSON. Both go through `_load`, which applies the threshold, `limit` and `min_score` and turns database errors into a generic `503`. `RankedStory` already carries everything the page needs (`reasoning`, `provider`, `model`, `prompt_version`, `points`, `comments`, `scored_at`), so no database or schema change is needed. The API has no template engine and no static-file serving; the Lambda zip is built from the locked dependencies and copies the whole `api` package directory, so templates and static files placed inside it ship without a build change. See proposal.md for scope.

## Goals / Non-Goals

**Goals:**
- A page that is pleasant to look at and reads well, using established tools, with one small new dependency and no new infrastructure.
- Safe by construction against hostile titles, URLs and model output.
- Rendering that is a function of the stories and `now`, so it is easy to test without a browser.
- A clear path to a React frontend later, without changing the JSON API.

**Non-Goals:**
- Filters, search, sorting controls, pagination, a theme toggle, live refresh, or any JavaScript.
- The React frontend itself (deferred to phase 4; decision 7).
- Caching headers, CDN changes or a custom domain setup (the CloudFront configuration is not in this repository and could not be inspected).
- Changing the JSON API, the database, the scanner or the scoring.
- Login, per-user feeds or multiple areas (roadmap phase 4).

## Decisions

1. **Jinja2 templates with autoescape on, rendered by a thin module (`api/page.py`)**: `render_page(stories, now) -> str` builds the Jinja environment (`FileSystemLoader` on `api/templates/`, `autoescape=True`) and renders `feed.html`. Escaping is the default for every `{{ value }}`, so safety does not depend on remembering a helper at each call site. Alternatives: hand-built HTML strings (rejected after review: a forgotten escape is an XSS bug and the markup is hard to edit); a React SPA now (a Node toolchain, static hosting, CORS or routing and a CSP change for a 50-row list; deferred, see decision 7). `now` is passed in so relative ages are deterministic in tests.

2. **`/` becomes HTML and the plain text moves to `/text`**, rather than content negotiation on the `Accept` header. Path-based routing is cacheable by a CDN without `Vary` handling and is obvious in a browser and with curl. The cost is a **BREAKING** change for anything that fetches `/` expecting text; the proposal calls it out.

3. **Safety: template autoescape plus an allow-list for links.** Story links are produced only when the URL's scheme is `http` or `https` and it has a host; anything else renders the title as plain text (a `safe_url` helper registered as a template filter). External links carry `rel="noopener noreferrer"`. The Hacker News discussion link is built only when `source == "hackernews"` and the external id is all ASCII digits, never from stored text. Alternative considered: strip or sanitize HTML, rejected because escaping everything is simpler and has no allow-list to get wrong.

4. **Content-Security-Policy and headers on the page response:** `default-src 'none'; style-src 'self'; base-uri 'none'; form-action 'none'`, plus `X-Content-Type-Options: nosniff`. The page has no scripts, fonts or images, and with the stylesheets served from the same origin there is no inline style either, so no `'unsafe-inline'` is needed. This is defense in depth behind the escaping.

5. **Styling: vendored Pico CSS 2.1.1 (MIT) plus our own small `radar.css`**, both under `api/static/` and served by a `StaticFiles` mount at `/static`. Pico is a classless-friendly design system with good typography, spacing, cards (`<article>`) and automatic light and dark themes from `prefers-color-scheme`; `radar.css` adds only the score badge bands and a few spacing details. The Pico file is committed unmodified with its version, source URL, SHA-256 and license recorded in `static/vendor/README.md`, so it can be audited and updated deliberately. Alternatives: Tailwind (needs a build step and Node for one page), a CDN link (blocked by the CSP and a runtime dependency on a third party), hand-written CSS (what the first draft did; less polished).

6. **What each card shows, in order:** a score badge (the number, tinted green at 80 and above, amber at 65 and above, grey below, so color is never the only signal), the linked title with the domain beside it, the model's reasoning as muted text, then a meta line with points, comments (linked to the HN discussion) and relative age (`3h ago`, with the exact ISO time in the `title` attribute and a `<time datetime>` element). Model, provider and prompt version go in a small footer line. Rank is implied by order. Relative age is computed at request time in the largest whole unit (`just now`, `5m`, `3h`, `2d`); behind a cache it can be a little stale, which is acceptable.

7. **React later, by keeping `/feed` the contract.** The JSON endpoint already returns every field the page uses (including `reasoning`, `prompt_version`, `provider`, `model`), so a future `apps/web` (Vite + React) can consume it unchanged. This change adds no CORS configuration or frontend tooling; when phase 4 starts, the page can be retired or kept as a no-JavaScript fallback at `/`.

8. **Errors unchanged:** database failure still raises the existing `503` with a generic body (no extra HTML error page).

## Risks / Trade-offs

- [Breaking `/` for text consumers] → `/text` keeps the exact previous output; README and tests updated; no known consumer other than a browser.
- [XSS via titles or model output] → escape everything, URL allow-list, no scripts allowed by CSP; tests with `<script>`, `javascript:` and quote-injection inputs.
- - [CloudFront may not forward `/static/*` to the Lambda] → unstyled page; checked explicitly at deploy (task 4.3). Fallback: add a CloudFront behavior for `/static/*`, or inline the CSS into the response (then `style-src 'unsafe-inline'`).
- [Vendored CSS goes stale or is tampered with] → version, source URL and SHA-256 recorded next to the file; update deliberately; `uv build` and the Lambda smoke test still pass without it being fetched at runtime.
- [New runtime dependency] → `jinja2` and `markupsafe` are widely used, pure Python and covered by `just audit` and the dependency bot.
- [The page may render slowly with 200 stories] → output is a few KB per story; the existing `limit` cap of 200 bounds it.

## Migration Plan

1. Add the dependency, implement and test locally against the Docker Postgres seed data (`just db-up db-schema db-seed api-dev`).
2. Deploy only the API Lambda: `just lambda-deploy api`. The scanner Lambda is untouched.
3. Check `/`, `/text`, `/feed` and `/health` at `radar.codespider.sh`.
4. Rollback: redeploy the previous API zip; no data or schema is involved.

## Open Questions

- Whether CloudFront should cache the page briefly (for example 60 seconds). It does not change the specs or tasks; decide once the CDN configuration is in front of us.
