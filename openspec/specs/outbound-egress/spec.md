# outbound-egress Specification

## Purpose
Keep API keys off any host the operator did not allow, and off a proxy or netrc the process environment would otherwise inject.

## Requirements

### Requirement: Outbound hosts are an exact HTTPS allowlist
Before any HTTP request, the app SHALL require the URL scheme to be `https` and the host to be exactly one of `openrouter.ai`, `integrate.api.nvidia.com`, `hn.algolia.com`, or `news.ycombinator.com`. A suffix match, a subdomain, or userinfo in the URL MUST NOT count as a match.

#### Scenario: Configured provider host is allowed
- **WHEN** a provider base URL is `https://openrouter.ai/api/v1` or `https://integrate.api.nvidia.com/v1`
- **THEN** the app proceeds and may attach that provider's key

#### Scenario: Lookalike host is rejected
- **WHEN** a base URL host is `evil.openrouter.ai` or `openrouter.ai.evil.com`
- **THEN** the app exits non-zero and makes no HTTP request

#### Scenario: Non-HTTPS URL is rejected
- **WHEN** a base URL uses `http` or embeds userinfo
- **THEN** the app exits non-zero and makes no HTTP request

### Requirement: A rejected host never receives a key
The app MUST NOT attach `OPENROUTER_API_KEY` or `NVIDIA_API_KEY` to a request whose host failed the allowlist. The error MUST NOT print either key.

#### Scenario: Custom provider URL is refused before the call
- **WHEN** the NVIDIA or OpenRouter base URL points at a host outside the allowlist
- **THEN** that provider's key is not sent, and no request is made

### Requirement: Process env does not supply a proxy or netrc
HTTP clients SHALL ignore `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, and `.netrc`. A key-bearing request MUST NOT be forwarded through a proxy taken from the environment.

#### Scenario: Proxy variables are ignored
- **WHEN** `HTTPS_PROXY` is set and a scan runs against an allowlisted host
- **THEN** the request is not sent to that proxy

#### Scenario: Netrc is ignored
- **WHEN** a `.netrc` entry exists for an allowlisted host
- **THEN** the client does not use those credentials
