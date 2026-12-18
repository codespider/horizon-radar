# Tasks

## 1. Page rendering

- [x] 1.1 Add `jinja2` to `apps/api/pyproject.toml` and re-lock (`just lock`); verify `just audit` passes and `uv.lock` has only the expected additions (`jinja2`, `markupsafe`)
- [x] 1.2 Vendor Pico CSS 2.1.1 unmodified as `apps/api/src/api/static/vendor/pico.min.css` with `static/vendor/README.md` recording version, source URL, SHA-256 and the MIT license; verify the recorded SHA-256 matches `shasum -a 256` of the file
- [x] 1.3 Add `apps/api/src/api/static/radar.css` (score badge bands, card spacing, muted text; light and dark via `prefers-color-scheme`) and the template `apps/api/src/api/templates/feed.html` (semantic markup: `<main class="container">`, an `<article>` per story, empty-state message, responsive viewport, links to `/static/vendor/pico.min.css` and `/static/radar.css`, no scripts); verify by rendering with sample data and reading the output
- [x] 1.4 Replace `apps/api/src/api/page.py` with a Jinja2 version: `render_page(stories, now)` using an environment with `autoescape=True` over `api/templates/`, and the helpers registered for the template (`safe_url`, `domain`, `discussion_url`, `badge_class`, `age`); verify with unit tests in `apps/api/tests/test_page.py` covering each requirement scenario: ranking order is preserved, empty state, full story, no url, missing points and comments (no "None"), relative-age units, badge text present
- [x] 1.5 Cover the safety scenarios with tests: `<script>` in a title and in reasoning is escaped and no `<script` element appears, `javascript:` and `data:` URLs render no link, a url containing `"` cannot break out of the attribute, links carry `rel="noopener noreferrer"`, a non-numeric HN external id produces no discussion link

## 2. Routes and headers

- [x] 2.1 In `apps/api/src/api/app.py`, serve `GET /` as the HTML page (using `_load`, so `limit`, `min_score` and the threshold apply) with `Content-Security-Policy: default-src 'none'; style-src 'self'; base-uri 'none'; form-action 'none'` and `X-Content-Type-Options: nosniff`, move the existing plain-text output to `GET /text`, and mount `StaticFiles` at `/static`; verify with `TestClient` tests: `/` is `text/html` with those headers and shows stories in score order, `?min_score=80&limit=1` shows only the 90 story, empty database says there are no stories, a database error still returns `503` with a generic body, `/text` returns the previous `text/plain` output, and `/static/radar.css` and `/static/vendor/pico.min.css` return `200` `text/css`
- [x] 2.2 Update the existing tests that call `GET /` expecting text (`apps/api/tests/test_app.py`) to call `/text`; verify `uv run pytest apps/api` passes and `/feed` and `/health` tests are unchanged

## 3. Docs

- [x] 3.1 Update the README API section (`GET /` HTML page, `GET /text` plain text, `/feed`, `/health`, static assets) and add a line that anything fetching `/` for text must use `/text`; verify the endpoint list in the README matches the routes in `app.py`

## 4. Verification

- [x] 4.1 Run the app locally with the seed data (`just db-up db-schema db-seed api-dev`), open `http://127.0.0.1:8000/` in a browser, and check a narrow (phone-width) window, light and dark OS themes, and that the browser console shows no CSP violations and no request leaves the host; verify visually and note any layout fixes made
- [x] 4.2 Run `uv run pytest` (with `TEST_DATABASE_URL` and `REQUIRE_DB_TESTS=1`), `just sast`, `just zizmor`, `just audit`, `just lambda-smoke api`, and check the built zip lists `api/templates/feed.html` and `api/static/radar.css` (`unzip -l build/api-lambda.zip`); verify all pass and the files are in the zip
- [ ] 4.3 Deploy with `just lambda-deploy api` and check `radar.codespider.sh/`, `/text`, `/feed`, `/health` and `/static/radar.css` in a browser and with curl; verify the page renders styled with the real stories, the stylesheets load (CloudFront forwards `/static/*`), `/text` returns plain text, and the response headers include the CSP and nosniff

## Workflow follow-up

- Archive this change after the deploy is verified (`/openspec-archive-change radar-feed-html-page`), which syncs the delta into `openspec/specs/ranked-feed-api`.
