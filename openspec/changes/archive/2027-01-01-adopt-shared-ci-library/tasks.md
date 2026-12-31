## 1. Implementation

- [x] 1.1 Call the shared secrets, SAST and zizmor workflows
- [x] 1.2 Keep Ruff as a local job
- [x] 1.3 Replace the aggregation script with the shared `ci-result` action
- [x] 1.4 Add the `shared-ci` Dependabot group
- [x] 1.5 Add the standard recipes and call them from `lock-and-test` and the Ruff job

## 2. Validation

- [x] 2.1 actionlint and zizmor pass locally with a stand-in SHA

## 3. Hosted verification (after `codespider/.github` v0.1.0 is published)

- [x] 3.1 Pin the v0.1.0 release SHA (da0a35cc1ec561117477b1a9f42c96869c4a75b1)
- [x] 3.2 Confirm all seven mandatory jobs and a check named exactly `CI result` pass (verified on PR #12, run 51839691825: all jobs and `CI result` passed)
> **Deferred at archive (2027-01-01):** 3.3 and 3.4 were not exercised in this repository; the shared action's failure paths were validated in its own repository.

- [ ] 3.3 Confirm a failing shared job (for example a synthetic secret) makes `CI result` fail (not exercised in this repository; the shared action's failure paths were validated in the publisher pilot)
- [ ] 3.4 Push a follow-up commit while CI runs and confirm the earlier run is cancelled (not exercised in this repository; the shared action's failure paths were validated in the publisher pilot)
