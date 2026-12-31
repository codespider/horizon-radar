# outbound-egress Specification

## Purpose
Keep API keys off any host the operator did not allow, and off a proxy or netrc the process environment would otherwise inject.

## Requirements

### Requirement: Outbound hosts are an exact HTTPS allowlist
Before any HTTP request, the app SHALL require the URL scheme to be `https` and the host to be exactly one of `api.openai.com`, `api.anthropic.com`, `openrouter.ai`, `integrate.api.nvidia.com`, `hn.algolia.com`, or `news.ycombinator.com`. A suffix match, a subdomain, or userinfo in the URL MUST NOT count as a match.

#### Scenario: Configured provider host is allowed
- **WHEN** the provider base URL points to its official HTTPS host
- **THEN** the app proceeds and may attach that provider's key

#### Scenario: Lookalike host is rejected
- **WHEN** a base URL host is `evil.openrouter.ai` or `api.openai.com.evil.com`
- **THEN** the app exits non-zero and makes no request to that host

#### Scenario: Non-HTTPS URL is rejected
- **WHEN** a base URL uses `http` or embeds userinfo
- **THEN** the app exits non-zero and makes no request to that URL

### Requirement: A rejected host never receives a key
The app MUST NOT attach any provider key to a request whose host failed the allowlist. OpenAI and Anthropic keys MUST only be sent to their own official HTTPS hosts. The error MUST NOT print any key.

#### Scenario: Custom provider URL is refused before the call
- **WHEN** a provider base URL points to a disallowed host
- **THEN** that provider's key is not sent, and no request is made to that host

### Requirement: Process env does not supply a proxy or netrc
HTTP clients SHALL ignore `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, and `.netrc`. A key-bearing request MUST NOT be forwarded through a proxy taken from the environment.

#### Scenario: Proxy variables are ignored
- **WHEN** `HTTPS_PROXY` is set and a scan runs against an allowlisted host
- **THEN** the request is not sent to that proxy

#### Scenario: Netrc is ignored
- **WHEN** a `.netrc` entry exists for an allowlisted host
- **THEN** the client does not use those credentials
