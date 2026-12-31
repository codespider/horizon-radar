## Why

Radar can only score stories through NVIDIA and OpenRouter, even when users already have OpenAI or Anthropic API access. Supporting direct keys lets users prefer those providers and retain the existing fallbacks.

## What Changes

- Add direct OpenAI and Anthropic (Claude) scoring, with OpenAI first in the default provider order.
- Run scans with any subset of credentials, skipping providers without keys and failing early if none in the configured order have a key.
- Fetch OpenRouter's free-model catalog only when the scan reaches OpenRouter.
- Support the new keys in local configuration and Lambda SSM, and constrain where the new clients send credentials.

## Capabilities

### New Capabilities

- `radar-provider-chain`: Credential-aware, ordered model selection for story scoring.

### Modified Capabilities

- `scheduled-scan`: Validate usable provider credentials and support optional SSM parameters for all providers.
- `outbound-egress`: Allow the two new official HTTPS API hosts and restrict each new key to its own host.

## Impact

Radar settings, CLI and Lambda scan entrypoints, provider clients, and operator setup. No new Python dependencies; OpenAI and Anthropic usage may incur charges. Lambda roles scoped to individual SSM parameters need the two new names authorized before deploying.