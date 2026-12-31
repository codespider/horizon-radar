# Spec Delta

## MODIFIED Requirements

### Requirement: Outbound hosts are an exact HTTPS allowlist
Before any API request (to a model provider or a source API), the app SHALL require the URL scheme to be `https` and the host to be exactly one of `openrouter.ai`, `integrate.api.nvidia.com`, `hn.algolia.com`, `news.ycombinator.com`, or `hacker-news.firebaseio.com`. A suffix match, a subdomain, or userinfo in the URL MUST NOT count as a match.

#### Scenario: Configured provider host is allowed
- **WHEN** a provider base URL is `https://openrouter.ai/api/v1` or `https://integrate.api.nvidia.com/v1`
- **THEN** the app proceeds and may attach that provider's key

#### Scenario: Lookalike host is rejected
- **WHEN** a base URL host is `evil.openrouter.ai` or `openrouter.ai.evil.com`
- **THEN** the app exits non-zero and makes no HTTP request

#### Scenario: Non-HTTPS URL is rejected
- **WHEN** a base URL uses `http` or embeds userinfo
- **THEN** the app exits non-zero and makes no HTTP request

#### Scenario: Article fetch is outside the allowlist
- **WHEN** the scanner fetches a story's linked page on another host
- **THEN** the request is made by a client that holds no API key, under the `content-scoring` fetch rules
