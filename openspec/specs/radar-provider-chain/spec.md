# radar-provider-chain Specification

## Purpose
TBD - created by archiving change add-openai-anthropic-providers. Update Purpose after archive.

## Requirements

### Requirement: Ordered scoring providers
Radar SHALL support OpenAI, Anthropic, NVIDIA, and OpenRouter in a configurable provider order. The default order SHALL be OpenAI, Anthropic, NVIDIA, then OpenRouter. Radar SHALL skip providers without a nonblank key and fail before opening the database or fetching stories if no provider in the order has a key.

#### Scenario: OpenAI succeeds
- **WHEN** OpenAI and fallback providers have keys and OpenAI returns a valid score using the default order
- **THEN** Radar stores the OpenAI result without calling any fallback provider or loading OpenRouter's catalog

#### Scenario: Fallback after failure
- **WHEN** a provider exhausts its eligible models without a valid score
- **THEN** Radar tries the next configured provider with credentials

#### Scenario: OpenRouter remains free-only
- **WHEN** scoring reaches OpenRouter
- **THEN** Radar fetches the catalog once per scan and fails before an OpenRouter completion if any curated OpenRouter model is no longer free

#### Scenario: No eligible credentials
- **WHEN** a scan is requested but no provider in the configured order has a key
- **THEN** the scan fails with a configuration error that contains no credential values
