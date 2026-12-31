# Tasks

## 1. Deployment check

- [x] 1.1 Check CloudFront for Origin Access Control, allowed methods and caching; record the findings and any change needed in design.md

## 2. Storage

- [x] 2.1 Add `story_ratings` as Flyway migration `V003__create_story_ratings.sql` (see `add-flyway-schema-migrations`); verify `just db migrate` runs twice cleanly
- [x] 2.2 Add rating upsert, story lookup and a skip-excluding list to `radar_db`; verify with tests against local Postgres (`TEST_DATABASE_URL`), including that a scanner save leaves ratings unchanged
- [x] 2.3 Add grants to `apps/api/sql/role.sql` and document the DSQL steps in README; verify on local Postgres that the API role cannot update `ranked_stories`

## 3. Rating UI

- [x] 3.1 Add `POST /rate` with validation; verify with tests for bad input, unknown story, change of rating and the 303 redirect
- [x] 3.2 Add rating controls, current rating, skip hiding, `?show=all`, `no-store` and the CSP change; verify page tests
- [x] 3.3 Update README; verify by rating a story in a browser against `just api dev`
- [x] 3.4 Add `static/rate.js` to send the body hash and update the CSP; verify in a real browser that the hash matches the body and the rating is stored

## 4. Rollout

- [ ] 4.1 Apply V003 and the grants (V003 is already present if production was baselined at V003 under `add-flyway-schema-migrations`; otherwise `just db migrate production`, separately approved), deploy with `just lambda deploy api`, and verify a rating persists on radar.codespider.sh
