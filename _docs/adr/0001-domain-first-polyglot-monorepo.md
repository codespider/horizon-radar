# 1. Domain-first polyglot monorepo with native per-language tooling

Date: 2026-09-19

## Status

Accepted

## Context

`horizon-radar` will hold several deployable services in different languages —
Python first, with Rust and Go expected later. No single tool resolves
dependencies across those three, so each language brings its own workspace root
and lockfile regardless of how the repo is arranged.

## Decision

**Domain-first layout.** Group by what a component does, not what it is written
in: `apps/` for deployables, `packages/` for shared libraries. Each language's
workspace root sits at the repo root and points inward at its own members.

**Native tooling per language.** No cross-language build system. Today that
means **uv** on **Python 3.14** (`requires-python = ">=3.14"`), with an explicit
`[tool.uv.workspace] members` list — not a glob, which hard-errors once a
non-Python directory appears under `apps/`. Cargo and `go.work` join on the same
terms when those services arrive.

**A `justfile` to rule them all.** One `justfile` at the root is the single
entrypoint — `just build`, `just test`, `just run` fan out to each native
toolchain. It is the only thing that spans languages.

**One IntelliJ IDEA Ultimate project** at the repo root, with the Python, Go,
and Rust plugins. `.idea/` is committed.

## Alternatives considered

- **Language-first** (`python/`, `rust/`, `go/` at top level) — motivated only
  by separate language-specific JetBrains IDEs each needing their own project
  root. IDEA Ultimate removes that need, and the cost (one service split across
  top-level trees) remains.
- **Separate repos** — cleanest tooling story, but cross-cutting changes need
  coordinated releases and schemas drift. Defeats the purpose.
- **Bazel / Pants / Buck2** — the only option giving unified incremental builds
  across all three languages. Setup and maintenance cost is not justified at
  this size. Revisit if cross-language build caching becomes a felt pain.

## Consequences

- Adding a language means adding one root config file, not reorganising.
- Each language keeps idiomatic, well-supported tooling; contributors work with
  familiar commands, and `just` hides the differences for everyone else.
- The repo root accumulates config files (`pyproject.toml`, `Cargo.toml`,
  `go.work`, …). Accepted — these are also exactly the files IDEA's plugins
  auto-detect when the project opens at the root.
- No cross-language build caching or one-command incremental build. Accepted
  until proven painful.
- Cross-language contracts (protobuf / OpenAPI) will need their own home and
  codegen step; deferred to a later ADR.

## References

- `_docs/monorepo-structure.md` — full layout, tradeoffs, and setup commands.
