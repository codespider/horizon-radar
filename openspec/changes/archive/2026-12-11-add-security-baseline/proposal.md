# Proposal

## Why

Nothing fails a push today if `uv.lock` contains a known-vulnerable package, if an API key is committed, or if `settings.toml` points a bearer token at an unexpected host. The app already sends `OPENROUTER_API_KEY` and `NVIDIA_API_KEY` on every scan, and the GitHub remote has no workflow, so a local recipe someone might run is not a control.

## What Changes

- Fail the build when `uv.lock` has drifted (`uv lock --check`) or a pinned package has a published advisory (`uv audit --frozen`).
- Fail the build when a tracked file matches a secret rule, including OpenRouter (`sk-or-v1-`) and NVIDIA (`nvapi-`) prefixes. Allowlist `.env.example`. Ignore `.env` and `.env.*`, and keep `!.env.example`. Leave `.envrc` tracked.
- Add one GitHub Actions workflow, `permissions: contents: read`, actions pinned to a commit SHA, required on the default branch. It runs the lock check, the audit, gitleaks, Ruff (including the `S` rules), Semgrep CE (`p/python`, `p/secrets`), zizmor, and pytest. Local `just` recipes run the same audit and secret commands.
- **BREAKING** for a customized `base_url` or an `HTTP(S)_PROXY` / `.netrc` setup: outbound calls attach a key only to HTTPS hosts in `{openrouter.ai, integrate.api.nvidia.com, hn.algolia.com, news.ycombinator.com}`, and `httpx.Client` is created with `trust_env=False`.
- Enable Dependabot grouped update PRs for `uv.lock`, and add `SECURITY.md` as the reporting path.
- Non-goals: image/SBOM scanners, DAST, a second Python advisory client, Bandit beside Semgrep, a pre-commit hook, OpenSSF Scorecard as a required check, prompt-injection filters, and rotating a key that was already pushed.

## Capabilities

### New Capabilities

- `dependency-audit`: the lockfile is the thing that is audited, and a drifted or advisory-affected lock fails the command.
- `secret-scanning`: tracked files are scanned for secret-shaped strings, and env-file variants other than `.env.example` are not committable.
- `outbound-egress`: API keys are sent only to an allowlisted HTTPS host, and process env does not supply a proxy or netrc on that path.

### Modified Capabilities

<!-- None: openspec/specs is empty; v1 behavior is not yet captured as specs. -->

## Impact

- Code: `apps/radar/src/radar/cli.py` (client construction, host check before the key is attached); tests in `apps/radar/tests/` for a rejected host and for `trust_env=False`. Provider modules keep receiving an already-checked `base_url`.
- Repo: `.github/workflows/ci.yml`, `.github/dependabot.yml`, `SECURITY.md`, a gitleaks config, Ruff config, `.gitignore`, `justfile` recipes. No new Python runtime dependency. Dev/CI tools are Ruff, gitleaks, Semgrep, and zizmor.
- Behavior: a `base_url` outside the allowlist exits before any request. Proxy env and `.netrc` are ignored. CI is the gate; a clean run means no published advisory in the pinned set and no tracked string matching a secret rule, not that the supply chain or a leaked screenshot is fine.
