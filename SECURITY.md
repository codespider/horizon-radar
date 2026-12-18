# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub's private
vulnerability reporting, not in a public issue or pull request:

<https://github.com/codespider/horizon-radar/security/advisories/new>

Include what you found, how to reproduce it, and the commit or version
affected. This is a personal project maintained by one person, so there is no
guaranteed response time, but reports will be read and acknowledged.

## Scope

horizon-radar is a local CLI. The most relevant issues are:

- API keys (`OPENROUTER_API_KEY`, `NVIDIA_API_KEY`) leaking through logs,
  output files, the database contents, or version control.
- Outbound requests reaching hosts other than the configured providers and
  sources.
- Vulnerable or tampered dependencies and CI actions.

## Repository safeguards

- Secrets live in `.env`, which is gitignored; only `.env.example` is committed.
- CI runs gitleaks, a dependency audit, Ruff, Semgrep and zizmor on every pull
  request.
- Dependabot proposes grouped dependency and GitHub Actions updates weekly.
- GitHub secret scanning and push protection are repository settings, not
  files; the maintainer enables them in the repository's Code security
  settings.
