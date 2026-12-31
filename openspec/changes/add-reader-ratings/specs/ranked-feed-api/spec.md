# Spec Delta

## MODIFIED Requirements

### Requirement: HTML ranked page
`GET /` SHALL respond `200` with `text/html` showing the same stories, in the same order, as `GET /feed`, with the same `limit`, `min_score` and score-threshold rules. The one exception: the page omits skipped stories unless `show=all` is given. It SHALL show a clear message when there are no stories.

#### Scenario: Page matches the feed
- **WHEN** stories scored 90, 70 and 85 are stored and `GET /` is called
- **THEN** the page lists them in the order 90, 85, 70

#### Scenario: Query parameters apply
- **WHEN** `GET /?min_score=80&limit=1` is called with stories scored 90, 85 and 70 stored
- **THEN** only the 90 story is shown

#### Scenario: Empty database
- **WHEN** no stories are stored and `GET /` is called
- **THEN** the response is `200` and the page says there are no stories yet

#### Scenario: Skipped story
- **WHEN** a story has been skipped and `GET /` is called
- **THEN** the page omits it while `GET /feed` still returns it

### Requirement: Page output is safe for untrusted story data
Everything the page prints that originates from a source or a model (title, url, reasoning, model, provider, ids) SHALL be escaped so it cannot add markup or script. Story links SHALL be rendered only for `http` and `https` URLs, and SHALL open without passing the referrer or a window handle to the target. The page SHALL be served with a Content-Security-Policy that forbids inline scripts and resources from other hosts and allows posts only to the same origin, and with `X-Content-Type-Options: nosniff`.

#### Scenario: Markup in a title
- **WHEN** a story title contains `<script>alert(1)</script>`
- **THEN** the page shows it as text and the response body contains no script from the title

#### Scenario: Script URL
- **WHEN** a story url is `javascript:alert(1)`
- **THEN** the title is shown without a link

#### Scenario: Quotes in a url
- **WHEN** a story url contains a double quote and attribute-like text
- **THEN** the attribute value is not broken out of

#### Scenario: Response headers
- **WHEN** `GET /` is called
- **THEN** the response carries a Content-Security-Policy that allows only same-origin scripts and `X-Content-Type-Options: nosniff`

### Requirement: Page is readable on any screen and in any theme
Reading the page SHALL need no JavaScript, and the page SHALL use no web fonts or resources from other hosts (its stylesheet and rating script are served by the API itself), SHALL lay out for a narrow phone screen as well as a desktop, and SHALL follow the visitor's light or dark color-scheme preference. The score SHALL be readable as text, not only as a color.

#### Scenario: Self-contained
- **WHEN** the page is loaded
- **THEN** it makes no request to any other host, runs no inline script, and its stylesheet and script are fetched from the same host

#### Scenario: Stylesheet is served
- **WHEN** the stylesheet URL referenced by the page is requested
- **THEN** the response is `200` with `text/css`

#### Scenario: Phone and theme support
- **WHEN** the page source is inspected
- **THEN** it declares a responsive viewport, and the stylesheets style both light and dark color schemes
