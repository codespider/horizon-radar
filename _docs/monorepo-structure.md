# Monorepo structure

Design notes for laying out `horizon-radar` as a polyglot monorepo containing
Python, Rust, and Go components.

Status: **proposal** — nothing here is implemented yet. The repo currently
contains only `README.md`, `LICENSE`, `.gitignore`, and a PyCharm `.idea/`.

**Decided:** domain-first layout, developed as a single **IntelliJ IDEA
Ultimate** project opened at the repo root.

---

## Constraints

1. **Three toolchains, three workspace systems.** There is no tool that
   resolves dependencies across Python, Rust, and Go. Each language brings its
   own workspace concept and its own lockfile:

   | Language | Workspace root | Lockfile |
   | --- | --- | --- |
   | Python | `pyproject.toml` → `[tool.uv.workspace]` | `uv.lock` |
   | Rust | `Cargo.toml` → `[workspace]` | `Cargo.lock` |
   | Go | `go.work` (+ per-module `go.mod`) | `go.sum` per module |

   Whatever the layout, these three roots coexist. The layout question is only
   *where they sit* and *what they point at*.

2. **JetBrains IDEs — resolved.** The All Products Pack includes **IntelliJ
   IDEA Ultimate**, which is the one JetBrains IDE that can load Python, Go,
   and Rust support simultaneously. The polyglot monorepo is therefore a
   *single IDEA Ultimate project at the repo root*, not three IDEs fighting
   over one `.idea/`. This removes the constraint that would otherwise have
   forced a language-first layout. See the JetBrains section below for setup.

3. **Only one thing genuinely needs cross-language coordination:** the
   contracts between services (protobuf / OpenAPI schemas) and the CI + task
   running over the whole repo. Everything else is per-language and
   independent.

---

## Recommended: domain-first

Group by what a thing *does*, not what it is written in. Each language's
workspace root sits at the repo root and reaches inward at its own members.

```
horizon-radar/
├── pyproject.toml          # uv workspace root  → members = ["apps/api", "packages/core"]
├── uv.lock
├── Cargo.toml              # cargo workspace    → members = ["apps/engine", "packages/protocol"]
├── Cargo.lock
├── go.work                 # go workspace       → use ./apps/gateway
├── justfile                # task runner across all three
├── .python-version
├── schemas/                # protobuf / OpenAPI — the cross-language contract
├── apps/
│   ├── api/                # Python   — pyproject.toml + src/api/
│   ├── engine/             # Rust     — Cargo.toml + src/
│   └── gateway/            # Go       — go.mod + main.go
└── packages/
    ├── core/               # Python   — shared lib
    └── protocol/           # Rust     — shared lib
```

**Why:** a service's code lives in one place. Adding a fourth language means
adding one root file, not reorganizing. `apps/` + `packages/` is a widely used
convention (Turborepo's default starter; Nx uses `apps/` + `libs/`), so it
reads as familiar even though the polyglot assembly here is not itself a named,
citable pattern.

**Cost:** ~6 config files at the repo root. The JetBrains indexing concern that
originally counted against this layout does not apply, because IDEA Ultimate
indexes all three languages natively in one project.

---

## Alternative A: language-first — *rejected*

> **Rejected.** This layout existed purely to work around separate
> language-specific IDEs each needing their own project root. With IDEA
> Ultimate that motivation disappears, and the cost (a service split across two
> top-level trees) remains. Kept here as a record of the tradeoff.

```
horizon-radar/
├── justfile
├── schemas/
├── python/
│   ├── pyproject.toml      # uv workspace root
│   ├── uv.lock
│   ├── apps/api/
│   └── packages/core/
├── rust/
│   ├── Cargo.toml
│   ├── Cargo.lock
│   ├── apps/engine/
│   └── packages/protocol/
└── go/
    ├── go.work
    └── apps/gateway/
```

**Why:** each language's root is self-contained and clean. Critically for this
repo, **each subdirectory is a natural JetBrains project root** — open
`python/` in PyCharm, `rust/` in RustRover, `go/` in GoLand, and each gets its
own `.idea/` with no conflict and no index bloat. No IDE exclusion config
required.

**Cost:** one logical service is split across two top-level trees when it spans
languages. Cross-language refactors touch distant paths. The top level tells you
nothing about what the system *does*.

## Alternative B: separate repos, wired by version

Three repos, dependencies via published artifacts (PyPI / crates.io / Go
modules) or git tags.

**Why:** zero layout questions, zero tooling conflicts, perfectly clean IDE
story.

**Cost:** cross-cutting changes need coordinated releases; schema drift becomes
possible. This defeats the point of a monorepo — listed for completeness, not
recommended unless the three components turn out to be genuinely independent
products.

## Alternative C: Bazel / Pants / Buck2

A real polyglot build system. Directory layout becomes largely irrelevant
because `BUILD` files define the dependency graph. This is what large polyglot
monorepos (Google, Meta) actually do.

**Why:** unified build, test, and remote caching across all three languages —
the only option that gives one `build` command with correct incremental
behavior everywhere.

**Cost:** very high setup and maintenance burden; Python and Rust support in
Bazel are workable but not frictionless; poor JetBrains integration relative to
native toolchains. **Not worth it at three apps.** Revisit only if cross-language
build caching becomes a felt pain.

---

## JetBrains developer experience

**Setup: one IntelliJ IDEA Ultimate project, opened at the repo root.** Do not
use PyCharm / GoLand / RustRover on this repo — mixing them means two IDEs
writing to the same `.idea/`, which is the one JetBrains failure mode worth
actively avoiding here.

### Plugins to install

In IDEA Ultimate, **Settings → Plugins → Marketplace**:

| Plugin | Notes |
| --- | --- |
| Python | Usually bundled with Ultimate; verify it is enabled. |
| Go | Ultimate-only. Provides what GoLand does. |
| Rust | Provides what RustRover does. |

The Rust plugin's packaging has changed more than once (the original
open-source `intellij-rust` was discontinued in favour of RustRover, and the
IDEA-Ultimate plugin followed). If the marketplace entry does not match this
description on your version, follow whatever JetBrains currently ships — the
capability exists, only the name moves.

### Project model

IDEA's project model is **modules**, and a polyglot monorepo maps onto it
cleanly — one module per app/package, each with its own SDK:

- `apps/api`, `packages/core` → Python modules, pointed at the **uv** interpreter
  at `.venv/` (IDEA has native uv interpreter support; add it via
  *Add Interpreter → Existing → uv*). One venv for the whole Python workspace,
  shared by both modules.
- `apps/engine`, `packages/protocol` → Rust. The Rust plugin reads the root
  `Cargo.toml` and picks up all workspace members automatically. If it doesn't,
  use *Attach Cargo Project* on the root `Cargo.toml`.
- `apps/gateway` → Go. Enable **Go Modules** integration; the plugin reads
  `go.work` and resolves the module from there.

The important consequence: **the three workspace roots at the repo root are an
asset here, not clutter.** Each is exactly the file its plugin auto-detects when
the project opens at the root — `pyproject.toml`, `Cargo.toml`, and `go.work`
are all found without configuration. The domain-first layout is the one IDEA
Ultimate requires the least setup for.

### Run configurations

A single project means one Run/Debug dropdown holding configurations for all
three services — plus a **Compound** configuration to launch the whole stack at
once (*Run → Edit Configurations → + → Compound*). This is the concrete DX win
over separate IDEs, and it is the reason to commit `.idea/` (see below).

### `.idea/` — recommend committing it

With a **single** project root, committing a curated `.idea/` is now the better
choice (it was not, back when the plan implied three competing `.idea/`
directories). It shares run configurations, code style, and module/SDK wiring —
exactly the things that are tedious to reproduce by hand in a polyglot project.

JetBrains already generates `.idea/.gitignore` for you, and the one in this repo
correctly excludes the volatile per-user files:

```
/shelf/
/workspace.xml
/httpRequests/
/queries/
/dataSources/
/dataSources.local.xml
```

So the mechanism works out of the box — commit `.idea/` and the nested
`.gitignore` keeps the noisy parts out. **Leave `.gitignore:190`'s `# .idea/`
commented out**, which is its current state; no change needed.

One cleanup first: the existing `.idea/` was generated by **PyCharm**, and
`.idea/horizon-radar.iml` declares `type="PYTHON_MODULE"` for the whole repo
root — wrong for a polyglot project with per-app modules. Delete it and let IDEA
Ultimate regenerate:

```bash
rm -rf .idea      # then open the repo root in IntelliJ IDEA Ultimate
```

### Indexing

Cross-language exclusions are unnecessary — IDEA indexes all three properly.
Do exclude build artifacts and vendored dependencies so they don't inflate the
index or pollute search:

> Right-click directory → *Mark Directory as* → *Excluded*

Apply to `target/` (Rust build output), `.venv/`, and any generated output under
`schemas/`. These are already git-ignored, but git-ignored and IDE-excluded are
separate settings in IDEA.

---

## Setup commands (domain-first)

Verified against uv 0.12.17.

```bash
cd /Users/karthik/code/horizon-radar

# --- Python ---------------------------------------------------------------
cat > pyproject.toml <<'EOF'
[tool.uv.workspace]
members = ["apps/api", "packages/core"]
EOF

uv init --package --vcs none --no-readme --no-pin-python apps/api
uv init --lib     --vcs none --no-readme --no-pin-python packages/core
uv add --package api core        # cross-member dep via [tool.uv.sources]
uv sync

# --- Rust -----------------------------------------------------------------
cargo new --vcs none apps/engine
cargo new --vcs none --lib packages/protocol
# then add [workspace] members = ["apps/engine", "packages/protocol"] to root Cargo.toml

# --- Go -------------------------------------------------------------------
mkdir -p apps/gateway && (cd apps/gateway && go mod init github.com/karthik/horizon-radar/gateway)
go work init && go work use ./apps/gateway
```

### uv workspace gotcha

`members = ["apps/*"]` **hard-errors** the moment a non-Python directory lands
in `apps/`:

```
error: Workspace member `/.../apps/engine` is missing a `pyproject.toml` (matches: `apps/*`)
```

Use an **explicit members list** (as above) rather than a glob. `uv init` appends
new members to that list automatically, so you keep glob-like ergonomics without
a new Rust or Go service breaking `uv sync` for everyone. The alternative —
`exclude = ["apps/engine", "apps/gateway"]` alongside the glob — also works, but
its failure mode (red build for whoever adds a language) is worse than the
explicit list's (a package silently not wired up).

---

## Open questions

- **Do the three services talk to each other?** If yes, `schemas/` + codegen is
  the piece that justifies the monorepo and should be designed early. If they
  are independent, Alternative B deserves a second look.
- **CI:** path-filtered jobs per language, so touching `apps/engine` does not
  run the Python suite.
