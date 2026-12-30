# worklens

Lean, tool-agnostic Definition-of-Done workflow for AI coding agents — built around short branch-scoped change records (`docs/work/`) and session-context-free specialized review lenses.

`worklens` ships **only** `.agents/skills/` + a short `AGENTS.md` rules block. No framework runtime, no spec-chain bureaucracy, and no vendor-specific agent wrappers.

## Quick Start (Windows — Zero Admin Rights)

`worklens-sync.cmd` requires no admin rights, no pre-installed Python, no pre-installed Node.js, and no pre-installed Git. It bootstraps pinned `uv`, `PortableGit` (`%USERPROFILE%\.local\PortableGit`), and Python 3.12, caches `worklens` under `%USERPROFILE%\.worklens`, and syncs from the latest `v*` release tag by default:

1. **Bootstrap once** from anywhere (adds `worklens-sync` to User `PATH` without touching your current directory):

   **Command Prompt (`cmd`):**

   ```cmd
   curl.exe -fsSLo "%TEMP%\worklens-sync.cmd" https://github.com/ValtorX/worklens/releases/latest/download/worklens-sync.cmd && "%TEMP%\worklens-sync.cmd"
   ```

   **PowerShell:**

   ```powershell
   curl.exe -fsSLo "$env:TEMP\worklens-sync.cmd" https://github.com/ValtorX/worklens/releases/latest/download/worklens-sync.cmd
   if ($LASTEXITCODE -eq 0) { & "$env:TEMP\worklens-sync.cmd" }
   ```

2. **Open a new terminal**, `cd` into your project folder, and sync:

```powershell
worklens-sync                           # committed mode (default; latest v* release tag)
worklens-sync --mode local              # local mode via .git/info/exclude
worklens-sync --ref main                # opt-in to main branch instead of latest release tag
worklens-sync --from-bmad               # migrate an existing BMad repo (with verified backup)
worklens-sync doctor                    # verify toolchain, installed skills & linked worktrees
worklens-sync update-all                # update all registered projects
worklens-sync uninstall                 # cleanly remove worklens-managed files (worktree-safe)
```

## Supported Harnesses

Works with harnesses that support `.agents/skills/`, `AGENTS.md`, and subagents — including **GitHub Copilot**, **Antigravity**, and **Claude**.

- **`worklens` does not create, manage, or git-ignore `.claude/` or `CLAUDE.md`.**
- **Note for Claude users:** If you set up local skill discovery via a junction, junction `.claude/skills` to `.agents/skills` (not the entire `.claude` folder, so Claude's local settings stay out of `.agents/`). Make sure whatever local setup you choose leaves `git status` clean, since `work-build` halts on unexpected untracked files (if migrating from `bmad-template`, removing its old `.git/info/exclude` block will expose any existing `.claude` junction as untracked until ignored locally). Also note that VS Code and Visual Studio 2026 (v18.5+) Copilot scan both `.agents/skills/` and `.claude/skills/` and may list skills twice.

## Skills

| Skill | Purpose |
| --- | --- |
| **`work-plan`** | Optional upfront adversarial clarification and built-in backlog management. Inspects the repo first, asks one sharp question at a time, summarizes the plan for confirmation before creating `docs/work/YYYY-MM-DD-<branch-slug>/01-<slug>.md` (or numbered slices) and committing it locally, or saves/lists/drops/starts items in `docs/work/_backlog/`. Never writes production code. |
| **`work-build`** | One-shot build, verify, auto-review, auto-patch, finalize, and commit locally on the feature branch. Auto-branches off `main`/`master`/`develop` for new requests or starts from a `docs/work/_backlog/` item, enforces minimal extend-first high-level testing (and Red → Green for bugs), moves small-test coverage of touched code up into high-level tests before deleting the small ones (with a break check for safety tests), fixes verified bugs encountered (including pre-existing ones, in separate commits when cleanly separable), runs an `extensive` whole-branch integration review after completing multi-slice folders, resumes from `status: blocked`, and asks about ambiguous or contract-changing decisions in single-item runs. |
| **`work-review`** | Runs session-context-free read-only review lenses against a diff or codebase (excluding `docs/work/`) alongside `git diff --check`, verifies every finding against actual code (and `AGENTS.md` read-only checks on standalone reviews), applies safe verified fixes (including encountered older bugs), and halts only for `decision_needed` items. Reports risks it cannot settle with the check that would, and reports a review with missing coverage as incomplete. Targets that are not checked out are reviewed in a temporary worktree, with fixes returned as a patch file. See [Review depth](#review-depth). |
| **`azure-devops-sync`** | Discovers and syncs `docs/work/YYYY-MM-DD-<branch-slug>/01-*.md` items and Human Touch Hours Story Points to Azure DevOps under explicitly confirmed parent work item(s), with monotonic `New`/`Active`/`Resolved` states, zero ADO tag pollution, local `ado_sync_hash` idempotency, title-match duplicate guard, and legacy BMad tag→ID backfill (`--backfill-bmad-tags`). |

### Review Depth

- **`standard`** (default, including each `work-build` slice): all 3 core lenses in parallel on pass 1, `risk-and-compat.md` when triggered, and one pass-2 re-check narrowed to patched lenses and affected files.
- **`extensive`** (on request, or for a whole branch, PR, set of slices or codebase): `standard` plus `risk-and-compat.md` every time and one fresh final sweep of the whole result after fixes. The integration review after a multi-slice build uses the sweep in place of pass 2. Codebase reviews read files in full instead of a diff and apply safe fixes on a feature branch when started from a protected one. Ask for read-only to get findings without fixes.

### Review Lenses (`skills/work-review/references/`)

When the diff edits or deletes `AGENTS.md`, every lens uses its base version, so a change cannot relax its own review.

- **Always on (every pass 1, in parallel):**
  - `correctness-adversarial.md` — zero-prose hunk-by-hunk adversarial falsification across all file types (code, scripts, CI, configs, procedural Markdown/skills), two-way cross-file impact, and sharding for large diffs (`> 6` files or `> ~300` lines) and codebases
  - `verification-tests.md` — single owner of all test auditing: DoD/fixed-bug/guardrail coverage demonstrations, test assertion quality/portability/flakiness, strict extend-first anti-test-bloat, coverage that should move up, and removed-test / break-check / `AGENTS.md` opt-out checks
  - `intent-simplicity.md` — `Request`/DoD/non-goal alignment, optional standalone `{claims}` verification, `AGENTS.md` project rules, cross-file rule/doc factual consistency including untouched docs the change made stale, and anti-overengineering/duplication/dead-code checks
- **Conditional (triggered by the diff at `standard`, always on at `extensive`):**
  - `risk-and-compat.md` — concurrency/shared state/atomicity/lifetimes, DB/ORM/transactions/migrations (plus `.NET` DI/EF Core specifics), auth/tenant isolation, shell/subprocess/CLI quoting & git/destructive/filesystem ops, secrets/PII/public-remote exposure, and API/DTO/CLI/config/schema/cross-platform compatibility

## Work Record Layout (`docs/work/`)

`docs/work/_backlog/` holds work with no branch yet (`status: open`) and blocked-on-others (`status: waiting`) items with zero external tracker dependency (Azure DevOps / GitHub Issues are optional). Planned, active, and completed branch work lives in branch-scoped dated folders with a chronological timeline and zero parallel-worktree merge collisions:

```text
docs/work/
├── _backlog/
│   ├── export-csv.md               # status: open (no branch yet)
│   └── await-vendor-webhook.md     # status: waiting (follow-up after done work)
├── 2026-12-12-fix-invoice-rounding/
│   └── 01-fix-invoice-rounding.md
└── 2026-12-12-feat-billing-v2/
    ├── 00-overview.md              # optional shared context for multi-item features
    ├── 01-schema-and-model.md
    └── 02-calculation-api.md
```

Each branch work item uses minimal 4-field frontmatter (`id`, `type`, `status`, `created`) and four sections: **Request**, **Definition of Done**, **What Was Done & Why**, and **Verification & Review**. Starting a backlog item moves (never copies) the file from `_backlog/` into the new branch folder. If `docs/work/` is its own nested Git checkout (e.g. an ignored clone or linked records worktree), work records are committed inside `docs/work/` on its current branch (never `git add -f` in the outer repo), and unpushed commits or missing upstream are reported without guessing a remote.

## Merge approval

`work-build` commits locally and asks before opening or merging a PR. One approval covers the rest: push, PR, merge once green, then a switch to the updated target branch and removal of the local and remote feature branches. Green means checks passed (or local verification when the repo has none), no conflicts and no unresolved review feedback. Say "open it but don't merge" to stop earlier. If your repo publishes or deploys on merge, approving a PR leads to that too.

The agent fixes failures within the original request and stops when a fix needs your decision. It never bypasses branch protection or required approvals, and it keeps branches that hold unmerged work.

## Batch decisions

When building multiple items together, `work-build` checks the plan for human gates up front. One choice covers push, PR, merge and cleanup for the whole batch. Declining leaves those actions pending while local work continues. Permissions apply only to the agreed batch, survive verified resumes in the same checkout via local Git metadata and expire at completion. Unexpected gates still require permission.

When independent slices can benefit from parallel work, preflight proposes a concurrency limit and explains which slices can overlap and why. Accept, choose another limit or stay sequential. For example, if 03 needs 01, it can start as soon as 01 integrates while 02 is still running. Without useful overlap the batch stays sequential without an extra question.

Builds, reviews and fixes run in isolated worktrees. The coordinator respects routing rules and available provider capacity, can reduce concurrency within your limit, and integrates and rechecks one slice at a time. The final whole-branch review still runs.

For reversible choices within scope, including API or schema decisions, the batch implements its recommendation. The closing report lists numbered decisions, tradeoffs and alternatives. Reply with the numbers and desired changes to get reviewed, tested follow-up commits. Already merged work needs a corrective PR with a fresh approval, which again covers the whole sequence.

## Measured Instruction Footprint (working tree)

| Surface | Files | Lines | Bytes (LF) | Est. Tokens |
| --- | ---: | ---: | ---: | ---: |
| Always-on (`rules/agents-rules.md`) | 1 | 15 | 3,392 | ~848 |
| Single-item `.NET` run (`agents-rules` + `work-build` + `dotnet.md` + `work-review`) | 4 | 164 | 28,215 | ~7,054 |
| Multi-slice batch add-on (`work-build/references/batch-mode.md`, loaded only for 2+ slices) | 1 | 83 | 23,404 | ~5,851 |
| Parallel execution and recovery (`work-build/references/parallel-slices.md`) | 1 | 21 | 5,077 | ~1,269 |
| Test-removal add-on (`work-build/references/test-removal.md`, loaded only before deleting a test) | 1 | 32 | 3,250 | ~813 |
| Pull request add-on (`work-build/references/pull-request.md`, loaded only once a PR is approved) | 1 | 11 | 2,703 | ~676 |
| Built-in backlog add-on (`work-plan/references/backlog.md`, loaded only when backlog is used) | 1 | 54 | 5,927 | ~1,482 |
| Nested `docs/work/` repo add-on (`work-plan/references/nested-work-repo.md`, loaded only when nested) | 1 | 25 | 4,840 | ~1,210 |
| Per review lens subagent (isolated, 0 bytes in main session) | 1 | 18–28 | 2,794–4,654 | ~699–1,164 |
| Entire core kit (`rules/` + `work-plan` / `work-build` / `work-review`) | 15 | 554 | 92,690 | ~23,173 |

## Migrating From `bmad-template`

`worklens-sync` automatically detects existing BMad installations (`_bmad/`, BMad skills, `<!-- bmad-template:start -->`, `<!-- bmad:context -->`, legacy exclude/instructions) and prompts interactively to migrate (or runs non-interactively with `--from-bmad`):

1. Mandatorily copies all of `_bmad/custom/` (`config.toml`, `*.user.toml`, `project/`, `policies/`) to `%USERPROFILE%\.worklens\backups\<repo>-<timestamp>\` and verifies every file's SHA-256 before removing `_bmad/`.
2. Removes BMad-managed skills (using `_bmad/.bmad-template-state.json` when present to leave project-owned `bmad-*` skills untouched; otherwise matching `bmad*`/`bmod-*` prefixes and backing up removed skills into the external backup before deletion), preserving unmanaged project skills.
3. Replaces `<!-- bmad-template:start/end -->` with `<!-- worklens:start vX.Y.Z -->` and unwraps `<!-- bmad:context -->` so accumulated repo docs remain intact in `AGENTS.md`.
4. Leaves `_bmad-output/` intact during initial migration. When output or custom files need review, `work-migrate-bmad` helps inventory open work, migrate approved records, audit rules and retire archived output with confirmation. Sync refreshes an installed helper. Explicit `--from-bmad` can restore it from retained output or a live migration backup.

**After pulling a migration**, run `worklens-sync` and accept cleanup, or authorize it with `worklens-sync --from-bmad`. Use `worklens-sync doctor` to check first. Cleanup removes the local BMad exclude block and runtime remnants after backing up custom files. A personal-only cleanup backup never triggers helper installation. Cleanup removes untracked `_bmad-output/` only when it contains exclusively directories and Python bytecode (`*.pyc`), with no links, junctions or `.git` entries.

## License

MIT License — see [`LICENSE`](LICENSE).
