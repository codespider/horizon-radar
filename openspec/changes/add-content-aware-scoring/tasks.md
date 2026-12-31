# Tasks

## 1. Dependency

- [ ] 1.1 Add `trafilatura` to `apps/radar`; verify `just lambda build radar` stays under 50 MB and `just lambda smoke radar` passes

## 2. Fetching

- [ ] 2.1 Build the guarded article fetcher; verify tests for private, loopback and link-local targets, redirect to private, rebinding, size cap, content type and proxy env
- [ ] 2.2 Add text extraction and truncation; verify against saved HTML fixtures
- [ ] 2.3 Add HN comment and post-text fetching; verify tests for HN ranked order, newest comments, truncation, no comments and API failure

## 3. Storage

- [ ] 3.1 Add columns, `story_content`, migration script and grants; verify schema and migration run twice on local Postgres
- [ ] 3.2 Extend the repository, store and `check_access`; verify round-trip tests, older NULL rows, and that the dry run catches a missing grant

## 4. Scoring

- [ ] 4.1 Change the response model to `score`, `read`, `reasoning`; verify evaluator tests including a missing `read`
- [ ] 4.2 Wire fetching into `run_scan` with delimited untrusted text and the headline cap; verify scan tests for each content status and that stored stories are not fetched
- [ ] 4.3 Rewrite `config/prompt.md`; verify on the four PRD stories that Contabo outscores the status page, the CVE record is `headline` and libjpeg is `discussion`

## 5. Feed

- [ ] 5.1 Update the page and JSON; verify page and API tests for discussion, headline and older rows

## 6. Evaluation and rollout

- [ ] 6.1 Add an export of rated stories with stored or freshly fetched content, and content replay in `run_eval.py`; verify it reports Skips above and Bullseyes below the threshold for both prompts
- [ ] 6.2 Run it for each candidate model, set model order and threshold, and record results in `evals/README.md`
- [ ] 6.3 Update README, migrate, deploy, run one scan and verify content statuses and duration are within the Lambda timeout
