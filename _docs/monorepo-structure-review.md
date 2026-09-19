# Monorepo structure — fact-check & recommendation

Review of `docs/monorepo-structure.md` ("the proposal"). Method: every
checkable claim was tested rather than trusted — uv claims were run
empirically against the installed uv **0.12.17** (the same version the doc
cites), JetBrains claims were checked against the plugin marketplace API and
current JetBrains docs (PyCharm 2026.2 help), and repo-state claims against
the working tree. Reviewed 2026-09-19.

**Verdict: the analysis holds up.** The recommendation — domain-first, a
single IntelliJ IDEA Ultimate project at the repo root, commit `.idea/` — is
correct, and the load-bearing technical claims are accurate. The uv glob
gotcha, the setup commands, the uv workspace mechanics, and the JetBrains
plugin claims all check out, most of them verbatim. What follows: a scorecard,
the handful of errors/imprecisions found, and my own recommendation from
first principles.

---

## Scorecard

| # | Claim in the doc | Status | Evidence |
| --- | --- | --- | --- |
| 1 | uv workspace root via `[tool.uv.workspace]` + `uv.lock`; virtual root (no `[project]`) works | ✓ verified | Ran the full setup in a scratch dir; `uv sync` resolves, `uv.lock` at root |
| 2 | Setup commands run verbatim (`uv init --package/--lib --vcs none --no-readme --no-pin-python`, `uv add --package api core`) | ✓ verified | All flags accepted; `core` lands in `api`'s deps with `[tool.uv.sources] core = { workspace = true }` |
| 3 | `apps/api` gets `pyproject.toml + src/api/` layout | ✓ verified | `src/api/` and `src/core/` created exactly as the tree shows |
| 4 | One venv (`.venv/`) shared by all Python members | ✓ verified | `uv sync` creates a single root `.venv`; PyCharm docs confirm: "uv workspaces use a single virtual environment shared across all projects" |
| 5 | `members = ["apps/*"]` **hard-errors** on a non-Python dir, with the quoted message | ✓ verified | Reproduced verbatim: `error: Workspace member '.../apps/engine' is missing a 'pyproject.toml' (matches: 'apps/*')`, exit code 2 |
| 6 | `uv init` auto-appends new members to the explicit list | ✓ verified | `uv init apps/worker` appended `"apps/worker"` to `members` |
| 7 | `exclude = [...]` alongside the glob also works | ✓ verified | `uv sync` succeeds with glob + `exclude = ["apps/engine"]` |
| 8 | Go plugin: "Ultimate-only. Provides what GoLand does" | ✓ verified | Marketplace: "has everything you could find in GoLand. Please note that the only compatible IDE is IntelliJ IDEA Ultimate" |
| 9 | Rust plugin exists for IDEA Ultimate; packaging history (intellij-rust → RustRover → plugin) | ✓ verified | Official JetBrains "Rust" plugin (`com.jetbrains.rust`): "adds the power of RustRover... to IntelliJ IDEA, CLion, and PyCharm" |
| 10 | IDEA Ultimate is the one JetBrains IDE that can host all three languages | ✓ verified | Python plugin is bundled with Ultimate; Go plugin is Ultimate-only; Rust plugin targets IDEA/CLion/PyCharm. PyCharm has no Go plugin → Ultimate is the only single-IDE hub |
| 11 | IDEA has native uv interpreter support; uv workspace support | ✓ verified | PyCharm/IDEA docs: "Configure a uv environment" (2024.3.2+), explicit uv workspace support and Workspace mode for multi-project Python repos |
| 12 | `.idea/horizon-radar.iml` declares `type="PYTHON_MODULE"` for the repo root | ✓ verified | Line 2 of the file |
| 13 | `.idea/.gitignore` exists and excludes exactly the listed volatile files | ✓ verified | File present; entries match the doc's listing one-for-one |
| 14 | `.gitignore:190`'s `# .idea/` is commented out | ~ half right | The *state* is correct (commented out) but it's line **189**, not 190 |
| 15 | Repo contains "only README.md, LICENSE, .gitignore, and a PyCharm `.idea/`" | ✗ stale | `docs/` now exists (this file lives there); `docs/` and `.idea/` are both untracked |
| 16 | Tree shows `.python-version` at root | ✗ inconsistent | The setup commands pass `--no-pin-python`, which suppresses it; nothing in the doc ever creates it. Either add `uv python pin 3.13` to the commands or drop it from the tree |
| 17 | "There is no tool that resolves dependencies across Python, Rust, and Go" | ~ imprecise | Bazel/Buck2 *are* cross-language dependency resolvers — the doc's own Alternative C. The true, non-self-contradicting statement: no *lightweight* tool resolves the three **native package-manager graphs** (uv / Cargo / Go modules) together; the Bazel family only does it by replacing them |
| 18 | Alternative C = "Bazel / Pants / Buck2" | ~ misleading for this triad | Pants (2.33, current) supports Python, Go, JVM, Shell, JS — **no Rust backend**. For Python+Rust+Go the realistic members are Bazel (rules_python/rules_rust/rules_go) and Buck2 only |
| 19 | "Add Interpreter → Existing → uv" | ~ menu path off | Current flow: *Add Interpreter → Add Local Interpreter → uv*, then choose "Existing uv environment". Substantively right, naming inexact; requires ≥ 2024.3.2 |
| 20 | Rust setup commands (`cargo new --vcs none` (+ `--lib`), root `[workspace] members`) | ✓ verified | Full run: crates created, root `Cargo.lock` generated, cross-member path dep (`protocol = { path = ... }`) builds (cargo 1.98.1). Two nits found — see below |
| 21 | Go setup commands (`go mod init`, `go work init && go work use ./apps/gateway`) | ✓ verified | Full run against go 1.27.1: `go.work` created exactly as the doc's tree shows, module builds and vets. Note: `go build ./...` must run inside a member module (or use `just`/`go work`-aware tooling), not from the repo root |
| 22 | Turborepo default starter = `apps/` + `packages/`; Nx = `apps/` + `libs/`; Google/Meta use Bazel-family tooling | ✓ accurate | Well-established conventions and public record |
| 23 | uv error-message tradeoff reasoning (exclude's failure mode worse than explicit list's) | ✓ sound | Both halves verified: exclude silently depends on remembering it; explicit list breaks nothing when a non-Python dir appears |

Omissions (minor, worth folding in):

- The Rust plugin (2026.2+) **requires the Native Debugging Support plugin**
  for debugging — add it to the plugin checklist.
- The Rust plugin now also runs in **PyCharm** (and CLion), so Rust is no
  longer the constraint forcing IDEA Ultimate — **Go is** (Ultimate-only).
  The doc's conclusion stands, with a cleaner justification.
- `go.work` gets a `go.work.sum` when workspace-level resolution needs it —
  the lockfile table says "go.sum per module" and skips this. Trivial.
- PyCharm/IDEA **Workspace mode** (multi-`pyproject.toml` projects in one
  repo) is directly relevant to the Python side of the story and strengthens
  the IDEA-Ultimate section; the doc doesn't mention it.

---

## Errors found (all small)

1. **Line ref:** `.gitignore:190` → `.gitignore:189` (the `# .idea/` line).
2. **Stale status line:** the repo now also contains `docs/`; also worth
   noting `.idea/` and `docs/` are untracked, so "commit `.idea/`" is still a
   pending action, not a current fact.
3. **Tree/commands mismatch:** `.python-version` appears in the tree but no
   command creates it. Add `uv python pin 3.13` to the setup block (it also
   removes per-developer Python drift, which matters for a lockfile-based
   workflow).
4. **Constraint 1 wording** contradicts Alternative C — see scorecard #17.
5. **Pants in Alternative C** — see scorecard #18.

## Environment notes (actionable, outside the doc)

Toolchains are installed and both command sets verified end-to-end:
go 1.27.1, rustup 1.29.1 with cargo/rustc 1.98.1 (Homebrew rustup; `cargo`
and `rustc` resolve at `/opt/homebrew/opt/rustup/bin/` in an interactive
shell — note this path is not inherited by non-interactive/CI shells, so
CI runners should install their own toolchains). The verification runs
themselves used the toolchain binaries directly.

## Two additional nits found while verifying Rust

1. **Virtual workspace resolver warning.** `cargo new` now generates `edition =
   "2024"` crates, and a root `Cargo.toml` with only `[workspace] members =
   [...]` (exactly the doc's snippet) warns on every build:
   `virtual workspace defaulting to resolver = "1" despite one or more
   workspace members being on edition 2024`. Add `resolver = "3"` to the root
   `[workspace]` table (or pin members to edition 2021).
2. **`go build ./...` from the repo root fails** under `go.work` ("directory
   prefix . does not contain modules listed in go.work") because the root
   isn't a module. Not a doc error — the doc never suggests it — but the
   `justfile` should run Go commands per-member (`cd apps/gateway && go
   build ./...`) or via `go work`-aware wrappers, so this lands in the
   task-runner design rather than biting a contributor.

---

## First-principles assessment

Strip away the tooling and the question is: **what is the unit of work, and
what actually crosses language boundaries?**

1. **The unit of work is a service, not a language.** A monorepo exists to
   make cross-cutting changes atomic. A layout that splits one logical
   change across two top-level trees (language-first) fights the very property
   the monorepo was chosen for. The doc's rejection of Alternative A on these
   grounds is correct, and the IDE constraint that originally motivated
   language-first is genuinely gone — verified: the Go plugin is
   Ultimate-only, so IDEA Ultimate is the single hub, not one option among
   several.
2. **Only two things cross language boundaries:** the contracts in `schemas/`
   and the task/CI layer. Both are already placed correctly in the proposal
   (repo-level `schemas/` + `justfile`). This is why "three coexisting
   workspace roots" is fine: the roots never need to know about each other.
   The cost is ~7 small files at the root, which is a fair price for
   O(1)-file growth when a language or service is added.
3. **The Bazel-family rejection is right at this scale.** A build system pays
   off when remote caching/execution and a large dependency graph dominate
   your pain. At three apps and a contracts dir, it buys correctness you
   already have and charges you BUILD files and IDE friction. The doc's
   "revisit only if cross-language build caching becomes a felt pain" is the
   right trigger; I'd add: >10 workspace members, more than one team, or CI
   wall-clock becoming the bottleneck.
4. **The one place the doc under-weights its own logic:** the open question
   "do the three services talk to each other?" is presented as a caveat, but
   it is the *whole decision*. If they talk, `schemas/` + codegen is the
   artifact that justifies the monorepo and should be designed **first**, not
   deferred — it's easier to scaffold three services around an existing
   contract than to retrofit one across three toolchains. If they don't talk,
   the monorepo is merely a convenience and Alternative B regains its appeal.
   For a "personal intelligence system" (ingest → process → serve), they
   almost certainly talk.

## Recommendation

**Adopt the proposal's structure, with these amendments:**

1. **Layout: domain-first, exactly as proposed.** `apps/` + `packages/`,
   three workspace roots at the repo root, `schemas/` at top level. No
   changes.
2. **Design the contract layer first.** Decide transport (gRPC vs plain HTTP)
   and schema tech (protobuf+buf vs OpenAPI), wire codegen into the `justfile`
   (`just proto` / `just api`), and commit generated code per-language tree.
   This is the monorepo's ROI; everything else is plumbing.
3. **Scaffold all three languages up front, and pin Python.** The one-shot
   cost is what makes IDEA's root auto-detection work for all three plugins
   simultaneously. Add `uv python pin 3.13` so the tree and the commands
   agree. Use the explicit `members` list — the gotcha section is correct and
   empirically confirmed.
4. **All three toolchains verified — no blockers left.** uv, cargo, and go
   setup commands have each been run end-to-end successfully. Rust note:
   Homebrew's rustup puts `cargo`/`rustc` in `/opt/homebrew/opt/rustup/bin/`
   (fine interactively; non-interactive shells and CI need their own setup).
5. **IDE: single IDEA Ultimate project, as proposed.** Plugin checklist:
   Python (bundled), Go (Ultimate-only), Rust, **plus Native Debugging
   Support** (required by the Rust plugin since 2026.2 for debugging). uv
   interpreter via *Add Local Interpreter → uv*; Workspace mode handles the
   two Python members. Exclude `target/`, `.venv/`, and generated schema
   output from the index, as the doc says.
6. **`.idea/`: commit it, after regenerating.** Delete the current
   PyCharm-generated `.idea/` (verified: it is a bare `PYTHON_MODULE` for the
   repo root), open the root in IDEA Ultimate, then commit the curated result
   — the IDE-generated `.idea/.gitignore` (verified present) keeps the
   volatile files out. `.gitignore:189` stays commented out; no change.
7. **CI: path-filtered, mirroring the `justfile`.** Make the `justfile` the
   only entry point developers and CI share (`just check`, `just test`,
   `just dev`, codegen), and gate GitHub Actions jobs on `apps/api/**`,
   `apps/engine/**`, `apps/gateway/**`, `schemas/**` path filters. Touching
   `schemas/` should trigger all three suites — that asymmetry is the point
   of the monorepo.
8. **Fix the five errors listed above in the proposal doc** so it can be
   promoted from "proposal" to "decided" — the substance already survives
   contact with verification.