# Tasks

## 1. Specification

- [x] 1.1 Write the proposal, design and new `continuous-integration` spec and verify with `openspec validate standardise-ci-quality-gate --strict`

## 2. Workflow

- [x] 2.1 Replace the ref-keyed concurrency group with the per-pull-request group (`cancel-in-progress` only for `pull_request`); verify with `actionlint` and by evaluating the expressions for two commits on one PR, two PRs, same-named fork branches and two `main` pushes
- [x] 2.2 Add the `ci-result` job depending on all six jobs (`if: ${{ always() }}`, `permissions: {}`, 5-minute timeout); run its step script verbatim against success, failure, cancelled, skipped, null, missing, empty and unexpected fixtures and confirm only success passes and failures name the job
- [x] 2.3 Add the approved `timeout-minutes` to the six existing jobs (15/15/15/10/15/10), after checking that historical durations (max 29 s) leave ample headroom; verify each job's value with a parsed-YAML check and `actionlint`
- [x] 2.4 Run `git diff --check`, and confirm only `.github/workflows/ci.yml` and this change's files differ from `main` and that no job, step or tool version was removed or altered

## 3. Hosted verification (after a pull request is opened)

- [ ] 3.1 Confirm the PR shows all six job checks and a check named exactly `CI result`, all passing, so the current ruleset stays satisfied
- [ ] 3.2 Push a genuine follow-up commit while CI runs and confirm the earlier run is cancelled
- [ ] 3.3 Only after 3.1, replace the four required contexts in the ruleset with `CI result` (owner action)
