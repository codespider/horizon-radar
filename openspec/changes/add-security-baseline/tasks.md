# Tasks

## 1. Secret scanning

- [ ] 1.1 Add `.gitleaks.toml` that extends the default ruleset, adds `sk-or-v1-[A-Za-z0-9]{20,}` and `nvapi-[A-Za-z0-9_-]{20,}`, allowlists `.env.example`, and verify `gitleaks detect --no-git --redact` exits 0 on the current tree and exits non-zero when a throwaway file contains `sk-or-v1-` plus 20 alphanumerics
- [ ] 1.2 Replace the `.env` gitignore line with `.env`, `.env.*`, and `!.env.example`, and remove `.envrc`; verify `git check-ignore -v .env.local .env.bak` matches and `git check-ignore .env.example .envrc` does not
- [x] 1.3 Add `just secrets` running the same full-history gitleaks command CI runs, and verify `just --list` shows it and `just secrets` exits 0

## 2. Dependency audit

- [x] 2.1 Add `just audit` running `uv lock --check` then `uv audit --frozen` (dev group included, no `--no-dev`), and verify `just audit` exits 0 against the current lock
- [ ] 2.2 Confirm a drifted lock fails: copy `uv.lock`, change a pinned version, run `uv lock --check`, and verify it exits non-zero; restore the lock afterward

## 3. Static analysis

- [ ] 3.1 Add Ruff to the radar dev group, select the default rules plus `S` in `pyproject.toml`, and verify `uv run ruff check` exits 0 (fix or narrow-ignore any `S` finding with a reason; do not drop `S`)
- [ ] 3.2 Add a local Semgrep rule that fails an `httpx.Client(...)` call missing `trust_env=False`, and verify `semgrep scan --config p/python --config p/secrets --config <local> --error --metrics=off` exits 0 after the egress change and would fail on the current `Client(timeout=30)` calls

## 4. Outbound egress

- [ ] 4.1 Add one allowlist check (https, no userinfo, host exactly `openrouter.ai`, `integrate.api.nvidia.com`, `hn.algolia.com`, or `news.ycombinator.com`) and call it from both CLI commands before building `httpx.Client(timeout=30, trust_env=False)`; verify a test that a lookalike host and an `http` URL exit 1, make no request, and do not print the key
- [ ] 4.2 Verify a test that the client used by `scan` is constructed with `trust_env=False`, and that the checked-in `settings.toml` hosts still pass

## 5. CI and reporting

- [x] 5.1 Add `.github/workflows/ci.yml`: `contents: read`, no `pull_request_target`, every `uses:` pinned to a commit SHA, Python 3.14, steps for `uv lock --check`, `uv audit --frozen`, gitleaks, Ruff, Semgrep, zizmor, and pytest. Verify the file contains those steps and `zizmor` (or a dry read of the workflow) reports no unpinned action
- [ ] 5.2 Add `.github/dependabot.yml` for `uv` and `github-actions`, grouped, and `SECURITY.md` pointing at GitHub private vulnerability reporting; verify both files exist and name no new mailbox
- [ ] 5.3 Run `just audit`, `just secrets`, and `uv run pytest` together and verify all three exit 0

## Workflow follow-up

- Turn on GitHub secret scanning and push protection in the repo settings. The workflow cannot do that.
- Require the CI check on the default branch once the first run is green.
- Archive this change after the tasks above are done and reviewed.
