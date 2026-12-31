# Security recipes, imported by the root justfile (not a module) so `just audit|secrets|sast|zizmor|security|hooks`
# keep the names used by CI, the pre-push hooks and the other repositories. Bodies moved verbatim.

# Audit all locked dependencies for known vulnerabilities (needs network)
audit:
    uv audit --frozen --preview-features audit-command

# Scan git history and the worktree for secrets with the CI-pinned gitleaks
secrets:
    #!/usr/bin/env bash
    set -euo pipefail

    version=8.30.1
    os="$(uname -s)"
    arch="$(uname -m)"
    case "$os:$arch" in
        Darwin:arm64|Darwin:aarch64)
            platform=darwin_arm64
            checksum=b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5
            ;;
        Darwin:x86_64|Darwin:amd64)
            platform=darwin_x64
            checksum=dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709
            ;;
        Linux:arm64|Linux:aarch64)
            platform=linux_arm64
            checksum=e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080
            ;;
        Linux:x86_64|Linux:amd64)
            platform=linux_x64
            checksum=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
            ;;
        *)
            printf 'Unsupported platform for gitleaks: %s/%s\n' "$os" "$arch" >&2
            exit 1
            ;;
    esac

    asset="gitleaks_${version}_${platform}.tar.gz"
    cache_dir=".tools/gitleaks-${version}"
    archive="${cache_dir}/${asset}"
    mkdir -p "$cache_dir"
    work_dir="$(mktemp -d "${cache_dir}/run.XXXXXX")"
    trap 'rm -rf "$work_dir"' EXIT

    verify_checksum() {
        if command -v shasum >/dev/null 2>&1; then
            printf '%s  %s\n' "$checksum" "$1" | shasum -a 256 -c -
        elif command -v sha256sum >/dev/null 2>&1; then
            printf '%s  %s\n' "$checksum" "$1" | sha256sum -c -
        else
            printf 'Neither shasum nor sha256sum is available\n' >&2
            return 1
        fi
    }

    if [[ ! -f "$archive" ]]; then
        curl -fsSL --retry 3 \
            "https://github.com/gitleaks/gitleaks/releases/download/v${version}/${asset}" \
            -o "${work_dir}/${asset}"
        verify_checksum "${work_dir}/${asset}"
        mv "${work_dir}/${asset}" "$archive"
    fi
    verify_checksum "$archive"

    tar -xzf "$archive" -C "$work_dir" gitleaks
    chmod 0755 "${work_dir}/gitleaks"
    actual_version="$("${work_dir}/gitleaks" version)"
    case "$actual_version" in
        *"$version"*) ;;
        *)
            printf 'Expected gitleaks %s, got: %s\n' "$version" "$actual_version" >&2
            exit 1
            ;;
    esac
    "${work_dir}/gitleaks" detect --source . --redact --verbose

# Semgrep with the CI-pinned version and rulesets (Ruff runs in `lint`)
sast:
    uvx --from 'semgrep==1.189.0' semgrep scan --config p/python --config p/secrets --error --metrics=off

# Audit GitHub Actions workflows with CI's offline zizmor settings
zizmor:
    uvx zizmor@1.33.1 --offline .

# Run every local scan: audit, gitleaks, Ruff, Semgrep, zizmor (hosted CI runs them as separate jobs)
security: audit secrets lint sast zizmor

# Install the git pre-push hook (runs secrets, lint, sast, zizmor)
hooks:
    uvx pre-commit install
