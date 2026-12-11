# Design

## Context

See `proposal.md` for why. Requirements are in `specs/`. Today `cli.py` builds `httpx.Client(timeout=30)` for `scan` and `list-free-models`, then passes `settings.llm.*.base_url` and the raw key into the provider clients. `sources/hackernews.py` also requests `https://news.ycombinator.com/rss` on the RSS path. `.gitignore` lists `.env` and `.envrc` only. There is no `.github/` directory. `uv.lock` is committed. Tests use `test-key` and `test-nvidia-key`.

## Goals / Non-Goals

**Goals:**

- One workflow is the gate. `just audit` and `just secrets` run the same commands a developer can run locally.
- The egress check happens before a key is attached and before any request, in one place both CLI commands use.

**Non-Goals:**

- A pre-commit hook, a second advisory client, Bandit, image/SBOM scanning, or a custom Semgrep pack beyond `p/python`, `p/secrets`, and one local rule for `trust_env`.
- Un-leaking a key that was already pushed. The scan names the file; rotation is a human step.

## Decisions

1. **`uv audit --frozen`, dev group included.** `uv` is already the resolver and reads `uv.lock`. `--frozen` refuses to re-resolve. Do not pass `--no-dev`: CI installs the dev group, so an advisory there still fails the job. `uv lock --check` is a separate step so a green audit cannot hide a stale lock. Alternatives rejected: pip-audit (export step, same finding class), OSV-Scanner (same database, no second language yet), Trivy/Grype (no image or SBOM consumer).

2. **gitleaks, not trufflehog.** One config at `.gitleaks.toml`. Extend the default ruleset and add two regex rules, `sk-or-v1-[A-Za-z0-9]{20,}` and `nvapi-[A-Za-z0-9_-]{20,}`, so a short fixture does not match and a real key does. Allowlist `.env.example` by path. Run `gitleaks detect --no-git --redact` so the finding line does not echo the secret; CI also scans git history with `gitleaks detect --redact` (default git mode). Alternatives rejected: detect-secrets (baseline maintenance), git-secrets (no entropy, AWS-shaped), ggshield (not offline).

3. **Ruff `S` rules plus Semgrep, not Bandit.** Add Ruff to the dev group and select the default rules plus `S`. Semgrep CE runs `p/python`, `p/secrets`, and a local rule that fails if an `httpx.Client(...)` call omits `trust_env=False`. Semgrep does not re-implement the host allowlist; that is code, covered by tests. No Bandit process.

4. **Egress guard is a function both commands call before constructing a client.** Parse each configured base URL and the hardcoded RSS URL with `urllib.parse`. Require scheme `https`, empty userinfo, and a host equal to one of the four names in the spec. On failure print the rejected host, not the key, and exit 1. Construct `httpx.Client(timeout=30, trust_env=False)`. Do not put the allowlist in `settings.toml`: a checked-in config that can widen the list is not a control. Provider modules stay unaware; they already receive a base URL.

5. **Ignore rules.** Replace the `.env` line with `.env` and `.env.*`, then `!.env.example`. Remove `.envrc` from `.gitignore`. The file is already tracked and only contains `layout uv`. A tracked file is not ignored, but the ignore line implies it is a secret and hides a later untracked copy. Removing it matches the spec.

6. **One workflow, read-only token, actions pinned to a commit SHA.** `contents: read`. No `pull_request_target`. Triggers: `push` and `pull_request`. Jobs: lock check, `uv audit --frozen`, gitleaks, Ruff, Semgrep, zizmor, pytest. zizmor scans the workflow that contains it; pin every `uses:` and do not persist credentials. Python is 3.14, matching `requires-python`. Pin `uv` to 0.12.17 in the workflow and pass `--preview-features audit-command` so the experimental audit command does not warn. Install the gitleaks release binary and check its checksum. Do not use `gitleaks/gitleaks-action`: that action is under a commercial EULA, not the MIT scanner. gitleaks loads `.gitleaks.toml` from the repo root when that file exists, so the workflow does not pass `--config` and does not skip the scan while the config is still a task. Ruff and Semgrep run via `uvx` until they are project dependencies; Semgrep does not reference a local rule path until that file exists.

7. **Dependabot, not Renovate.** The remote is already GitHub. `.github/dependabot.yml` covers `uv` and `github-actions`, grouped. GitHub secret scanning / push protection is a repo setting, not a file; the workflow does not pretend to enable it. `SECURITY.md` points at GitHub private vulnerability reporting. No new mailbox.

8. **`just` recipes call the same commands CI calls.** `just audit` is `uv lock --check` then `uv audit --frozen`. `just secrets` runs the full-history gitleaks scan used by CI. CI does not shell out to `just`, so a recipe typo cannot silently skip a check.

## Risks / Trade-offs

- [Advisory DB is network-fetched] → CI needs network for `uv audit` and Semgrep rule packs. A failed download fails the job; do not add `|| true`.
- [Allowlist breaks a custom `base_url` or an HTTP proxy] → called out as breaking in the proposal. Rollback is reverting the guard; do not add an env escape hatch.
- [RSS host is allowlisted even though it carries no key] → the fallback requests it. Leaving it off would make `backend = "rss"` exit before the fetch.
- [gitleaks history scan flags a secret already in git] → that is the desired failure. Rotate the key; do not allowlist the blob to go green.
- [Ruff `S` may flag existing code] → fix the finding or a narrow per-line ignore with a reason. Do not drop the `S` select.
- [zizmor and the workflow land in the same change] → write the workflow so zizmor is clean on first run (pinned SHAs, least permission, no script injection from event titles).

## Migration Plan

No data migration. First green run is the rollout. Rollback is reverting the workflow, the guard, and the ignore change. A key found in history is rotated outside this change; reverting the scanner does not undo the leak.

## Open Questions

None. GitHub push protection stays a settings step outside the repo, named in `SECURITY.md`, not a blocker for the files.
