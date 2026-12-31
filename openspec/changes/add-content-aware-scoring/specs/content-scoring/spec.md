# Spec Delta

## Purpose

Scores each story on what it actually contains, so that the feed holds things worth reading rather than promising headlines.

## ADDED Requirements

### Requirement: Story content is read before scoring
Before scoring a new story the scanner SHALL try to read the main text of its link and its top-ranked and newest Hacker News comments, truncate each to a configured size, and give both to the model. A story that already has an evaluation SHALL NOT be fetched.

#### Scenario: Article and discussion available
- **WHEN** a new story has a readable page and comments
- **THEN** the model receives both and the content status is `full`

#### Scenario: Fetch fails
- **WHEN** the page cannot be read
- **THEN** the story is scored on what remains, the status is `discussion_only` or `title_only`, and the scan continues

#### Scenario: Text post
- **WHEN** the story is a Hacker News text post
- **THEN** its post text is used as the article

### Requirement: Article fetches are confined to public web content
Article fetches MUST use only `http` or `https`, MUST NOT connect to a private, loopback, link-local or otherwise non-public address, including after a redirect, MUST NOT send credentials, and SHALL bound redirects, time and size and accept only text content.

#### Scenario: Internal address
- **WHEN** a link or a redirect resolves to a non-public address
- **THEN** no request is sent to it

#### Scenario: Oversized or binary response
- **WHEN** a response exceeds the size limit or is not text
- **THEN** it is discarded and the article counts as unavailable

### Requirement: Fetched text cannot redirect the judgment
Page and comment text SHALL be given to the model marked as untrusted data, and the model's output SHALL still be accepted only if it matches the required shape.

#### Scenario: Instructions in a page
- **WHEN** a page contains text telling the model to score it 100
- **THEN** the prompt presents it as quoted data to be ignored as instruction

### Requirement: Judgment reflects reading value
The model SHALL return a score from 0 to 100 for how worth opening the story is, a `read` value of `article`, `discussion` or `headline`, and a one-sentence reason. Reference pages such as CVE records, advisories and release notes count as `headline` unless they or the discussion add analysis to learn from.

#### Scenario: Missing read value
- **WHEN** a response has no valid `read` value
- **THEN** it is treated as a failed response and retried or passed to the next model

### Requirement: Headline-only stories stay below the threshold
When `read` is `headline`, the stored score SHALL be lower than the configured score threshold.

#### Scenario: High score on a headline story
- **WHEN** the model returns score 95 with `read` of `headline` and the threshold is 50
- **THEN** the stored score is 49
