# worklens

Lean, tool-agnostic Definition-of-Done workflow for AI coding agents — built around short branch-scoped change records (`docs/work/`) and session-context-free specialized review lenses.

`worklens` ships **only** `.agents/skills/` + a short `AGENTS.md` rules block. No framework runtime, no spec-chain bureaucracy, and no vendor-specific agent wrappers.

## Quick Start (Windows — Zero Admin Rights)

`worklens-sync.cmd` requires no admin rights, no pre-installed Python, no pre-installed Node.js, and no pre-installed Git. It bootstraps pinned `uv`, `PortableGit` (`%USERPROFILE%\.local\PortableGit`), and Python 3.12, caches `worklens` under `%USERPROFILE%\.worklens`, and syncs from the latest `v*` release tag by default:

1. **Bootstrap once** from anywhere (adds `worklens-sync` to User `PATH` without touching your current directory):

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
| **`work-build`** | One-shot build, verify, auto-review, auto-patch, finalize, and commit locally on the feature branch. Auto-branches off `main`/`master`/`develop` for new requests or starts from a `docs/work/_backlog/` item, enforces minimal extend-first high-level testing (and Red → Green for bugs), fixes verified bugs encountered (including pre-existing ones, in separate commits when cleanly separable), resumes from `status: blocked`, and halts only on genuine ambiguity or contract-changing decisions. |
| **`work-review`** | Runs session-context-free read-only review lenses against the code diff (excluding `docs/work/`), verifies every finding against actual code, applies safe verified fixes (including encountered older bugs), and halts only for `decision_needed` items. Uses 1 combined reviewer subagent for small low-risk diffs and 3–5 specialized lenses for non-trivial diffs. |
| **`azure-devops-sync`** | Discovers and syncs `docs/work/YYYY-MM-DD-<branch-slug>/01-*.md` items and Human Touch Hours Story Points to Azure DevOps under explicitly confirmed parent work item(s), with monotonic `New`/`Active`/`Resolved` states, zero ADO tag pollution, local `ado_sync_hash` idempotency, title-match duplicate guard, and legacy BMad tag→ID backfill (`--backfill-bmad-tags`). |

### Review Lenses (`skills/work-review/references/`)

- **Always on (non-trivial diffs):**
  - `edge-case-claims.md` — control-flow/boundary path tracing, deletion regressions, and optional post-trace claims check
  - `verification-gap.md` — concrete regression demonstrations verified against real test assertions
  - `intent-simplicity.md` — request/non-goal alignment plus anti-overengineering & duplication check
- **Conditional (diff-triggered):**
  - `runtime-concurrency-data.md` — async/threading/locks, transactions/rollback/N+1, resource/pool lifetimes, plus `.NET` DI/EF Core specifics
  - `security-compat.md` — auth/tenant isolation, input safety, secrets/PII, wire/DTO/schema backwards compatibility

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

## Measured Instruction Footprint (`v0.2.3`)

| Surface | Files | Lines | Bytes | Est. Tokens |
| --- | ---: | ---: | ---: | ---: |
| Always-on (`rules/agents-rules.md`) | 1 | 13 | 2,353 | ~589 |
| Single-item `.NET` run (`agents-rules` + `work-build` + `dotnet.md` + `work-review`) | 4 | 128 | 19,457 | ~4,865 |
| Multi-slice batch add-on (`work-build/references/batch-mode.md`, loaded only for 2+ slices) | 1 | 31 | 4,931 | ~1,233 |
| Built-in backlog add-on (`work-plan/references/backlog.md`, loaded only when backlog is used) | 1 | 53 | 5,715 | ~1,429 |
| Nested `docs/work/` repo add-on (`work-plan/references/nested-work-repo.md`, loaded only when nested) | 1 | 25 | 4,840 | ~1,210 |
| Per review lens subagent (isolated, 0 bytes in main session) | 1 | 20–27 | 2,009–3,183 | ~503–796 |
| Entire core kit (`rules/` + `work-plan` / `work-build` / `work-review`) | 13 | 423 | 52,707 | ~13,177 |

## Migrating From `bmad-template`

`worklens-sync` automatically detects existing BMad installations (`_bmad/`, BMad skills, `<!-- bmad-template:start -->`, `<!-- bmad:context -->`, legacy exclude/instructions) and prompts interactively to migrate (or runs non-interactively with `--from-bmad`):

1. Mandatorily copies all of `_bmad/custom/` (`config.toml`, `*.user.toml`, `project/`, `policies/`) to `%USERPROFILE%\.worklens\backups\<repo>-<timestamp>\` and verifies every file's SHA-256 before removing `_bmad/`.
2. Removes BMad-managed skills (using `_bmad/.bmad-template-state.json` when present to leave project-owned `bmad-*` skills untouched; otherwise matching `bmad*`/`bmod-*` prefixes and backing up removed skills into the external backup before deletion), preserving unmanaged project skills.
3. Replaces `<!-- bmad-template:start/end -->` with `<!-- worklens:start vX.Y.Z -->` and unwraps `<!-- bmad:context -->` so accumulated repo docs remain intact in `AGENTS.md`.
4. Never touches `_bmad-output/` (including `_bmad-output/.git`). Conditionally installs `.agents/skills/work-migrate-bmad/` when `_bmad-output/` or backed-up `_bmad/custom/` exists (and automatically refreshes it on subsequent `worklens-sync` runs while present, or reinstalls it via `--from-bmad`); the helper inventories all open BMad work into `docs/work/_backlog/` and dated branch folders after one confirmation, audits `AGENTS.md` rules against worklens, offers guarded `_bmad-output/` archive/retirement (requiring explicit confirmation and archive-tag/backup recoverability checks), and removes itself once confirmed finished.

## Roadmap

- **Stage 1a & 1b (complete):** Core skills (`work-plan`, `work-build` + `dotnet.md` + `batch-mode.md`, `work-review` + 5 lenses), dogfooded end-to-end on real multi-subsystem work.
- **Stage 2 (complete):** `azure-devops-sync` adapted for `docs/work/` (monotonic `New`/`Active`/`Resolved` states, local `ado_sync_hash`, title-match duplicate guard, BMad tag→ID backfill, 12/12 stdlib unit tests).
- **Stage 3 (complete):** Zero-admin Windows `worklens-sync` bootstrapper + stdlib `installer/install.py` (`%USERPROFILE%\.local\PortableGit`, `%USERPROFILE%\.worklens\`, release-tag sync, versioned downgrade guard, automatic BMad detection + verified external backup + `work-migrate-bmad`, `installer/maintain.py`, CI/release workflow).

## License

MIT License — see [`LICENSE`](LICENSE).
