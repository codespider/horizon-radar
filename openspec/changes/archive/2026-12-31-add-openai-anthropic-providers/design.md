## Context

The existing evaluator consumes provider/model pairs and already handles retries, invalid scoring results, and fallback. OpenRouter's live catalog is currently loaded before any scoring starts.

## Goals / Non-Goals

- Use the same provider chain in the CLI and Lambda, with OpenAI first by default.
- Preserve NVIDIA and OpenRouter, including OpenRouter's free-only safeguard.
- Do not introduce SDK dependencies or change scoring, storage, or reports.

## Decisions

- Use OpenAI Chat Completions JSON mode and Anthropic Messages with the existing JSON scoring prompt. Normalize HTTP and malformed-response failures to `ProviderError` without including raw response bodies.
- Keep provider order and model lists in TOML, and credentials in the environment, local `.env`, or Lambda SSM. Missing or blank credentials disable individual providers; feed reads do not require credentials.
- Yield candidates in order and load and validate OpenRouter's catalog at first use, reusing it for the rest of the scan.
- Accept only each direct provider's official HTTPS host, with no URL credentials. The shared scan HTTP client ignores proxy and netrc settings from the environment.

## Risks / Trade-offs

- Adding a direct key opts into potentially billable calls; operators can remove the key or change the order.
- SSM lookup still fails on AWS errors. A missing individual parameter is not itself an error if another enabled provider has credentials.