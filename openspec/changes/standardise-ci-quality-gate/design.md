# Design: Standardise the CI quality gate

## Mandatory jobs

| Job ID | Check name | Currently required | In `CI result` |
|---|---|---|---|
| `lock-and-test` | lock, audit, pytest | yes | yes |
| `secrets` | gitleaks | yes | yes |
| `sast` | ruff and semgrep | yes | yes |
| `zizmor` | zizmor | yes | yes |
| `lambda-smoke` | lambda smoke (arm64) | no | yes |
| `radar-lambda-smoke` | radar lambda smoke (arm64) | no | yes |

Both smoke jobs run on every pull request and on GitHub-hosted `ubuntu-24.04-arm` runners. Each builds the deployable zip and invokes it once in the digest-pinned AWS Lambda base image, using placeholder settings, with no credentials, database or LLM call. The `lambda-deployment` spec already requires CI to run both. They are deterministic and meant to validate pull requests, so they are mandatory. Their only external dependency is pulling the public base image, the same kind of dependency as the Postgres service image in `lock-and-test`.

## Aggregate job

This uses the same `ci-result` job as the other repositories (dev-utils `standardise-ci-quality-gate` design):
- `if: ${{ always() }}`, `permissions: {}`, a 5-minute timeout, and no checkout or actions;
- every result is checked by name against `REQUIRED_JOBS`;
- a mismatch with `needs` fails.

## Concurrency

Before:

```yaml
group: ci-${{ github.workflow }}-${{ github.ref }}
cancel-in-progress: true
```

PR runs were already grouped per PR (`refs/pull/N/merge`), but pushes to `main` shared one group and cancelled each other.

After:

```yaml
group: ci-${{ github.workflow }}-${{ github.event_name }}-${{ github.event.pull_request.number || github.run_id }}
cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

## Ruleset migration

Replace the four required job contexts with the single `CI result` context only after a pull request shows `CI result` passing. Doing it earlier would block every open pull request. Replacing them does not weaken the gate, because `CI result` fails unless all four (and both smoke jobs) succeed.

## Not changed

The existing jobs have no explicit `timeout-minutes`. Historical runs finish in under a minute, but changing them is outside this change and is reported separately.
