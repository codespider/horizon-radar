# secret-scanning Specification

## Purpose
Stop an API key or other secret-shaped string from being committed, including the key formats this app actually uses.

## Requirements

### Requirement: Prefixed API keys fail the scan
The secret scan SHALL fail when a tracked file contains an OpenRouter key (`sk-or-v1-` followed by the key material) or an NVIDIA key (`nvapi-` followed by the key material). The failure SHALL name the file. It MUST NOT print the secret value.

#### Scenario: OpenRouter key in a source file
- **WHEN** a tracked Python or markdown file contains a string starting with `sk-or-v1-`
- **THEN** the secret scan exits non-zero and names that file

#### Scenario: NVIDIA key in a test
- **WHEN** a tracked test file contains a string starting with `nvapi-`
- **THEN** the secret scan exits non-zero and names that file

### Requirement: Placeholders and low-entropy fixtures pass
The secret scan SHALL pass for the empty assignments in `.env.example` and for the existing low-entropy test fixtures `test-key` and `test-nvidia-key`.

#### Scenario: Example file stays legal
- **WHEN** `.env.example` contains `OPENROUTER_API_KEY=` and `NVIDIA_API_KEY=` with empty values
- **THEN** the secret scan exits zero

#### Scenario: Existing test fixtures stay legal
- **WHEN** tests use `test-key` or `test-nvidia-key` and no prefixed key
- **THEN** the secret scan exits zero

### Requirement: Env file variants are not committable
Git SHALL ignore `.env` and any `.env.*` file except `.env.example`. `.env.example` SHALL remain trackable. `.envrc` SHALL remain tracked; ignoring it is not required.

#### Scenario: Local env variants are ignored
- **WHEN** `.env.local` or `.env.bak` exists in the worktree
- **THEN** `git check-ignore` reports that path

#### Scenario: Example file is not ignored
- **WHEN** `git check-ignore` is run on `.env.example`
- **THEN** it does not report that path
