# dependency-audit Specification

## Purpose
Fail a check when the pinned dependency set has drifted from the lockfile or includes a package version with a published advisory.

## Requirements

### Requirement: Lockfile must match the resolver
The dependency check SHALL fail when `uv.lock` does not match what the resolver would produce from the project manifests. A matching lock SHALL pass this check.

#### Scenario: Drifted lock fails
- **WHEN** a manifest dependency range changes and `uv.lock` is not updated
- **THEN** the lock check exits non-zero

#### Scenario: Current lock passes
- **WHEN** `uv.lock` matches the manifests
- **THEN** the lock check exits zero

### Requirement: Published advisories fail the audit
The dependency audit SHALL fail when any package pinned in `uv.lock`, including a transitive dependency and a dev-group dependency, has a published advisory for that exact version. A lock with no such advisory SHALL pass.

#### Scenario: Vulnerable transitive pin fails
- **WHEN** a transitive package pinned in `uv.lock` has a published advisory for that version
- **THEN** the audit exits non-zero and names the package and version

#### Scenario: Clean lock passes
- **WHEN** no pinned package version has a published advisory
- **THEN** the audit exits zero

### Requirement: Audit reads the lock, not a re-resolve
The audit SHALL evaluate the versions already pinned in `uv.lock`. It MUST NOT install a different resolution in order to produce a passing result.

#### Scenario: Frozen lock is the input
- **WHEN** the audit runs
- **THEN** it reports against the committed lockfile versions
