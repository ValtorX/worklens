---
name: azure-devops-sync
description: Discover and sync worklens work items (docs/work/YYYY-MM-DD-<branch-slug>/01-*.md) with Human Touch Hours Story Points to Azure DevOps under explicitly confirmed parent work item(s), recording ADO metadata back in local YAML frontmatter.
---

# Azure DevOps Work Item Sync

Use this skill when the user asks to discover unsynced worklens work items, sync `docs/work/` items or estimates to Azure DevOps, or backfill legacy BMad ADO tags before migrating. The bundled Python 3.12+ stdlib utility is [`scripts/sync_work_to_ado.py`](scripts/sync_work_to_ado.py).

## Non-negotiable safety rules

- Start with `--discover` (zero network calls, zero disk writes) to show unsynced work items grouped by dated folder (`YYYY-MM-DD-<branch-slug>`) with inferred ADO work item type (`Bug` or `User Story`) and mapped state.
- Always require parent work item ID(s) confirmed in the current request (`--parent-id` for one shared parent, or `--parent-map <folder-or-item>=<ID>`). The script has no default parent ID and refuses to run if any item lacks one.
- Reconcile with a live `--dry-run` before writing. Confirm every printed parent ID, parent title, project, work item type, resolved create-time assignee/sprint/area path, and planned frontmatter write-back.
- Sign in with `az login` first: default `--auth auto` uses the signed-in Entra token (`az account get-access-token`, never printed) and needs no PAT. Use `--auth entra` to require Entra; only when `az` is missing or signed out does it fall back to a PAT (`--auth pat` forces PAT).
- Never pass a PAT on the command line, print it, or commit it. For PAT fallback, set `AZDO_PAT` in the environment or store a generic Windows Credential Manager entry and pass its target name via `--credential-target`.
- Pass `--points-default 0.5` on creation syncs unless item-specific estimates (`--points`, `--points-file`, or embedded estimates) are supplied. Use `--points-only` when the user only wants to update Story Points on existing children.
- Never alter `Closed`, `Removed`, or `Done` items' state, and never move `System.State` backwards (`planned -> New`, `blocked -> Active`, `done -> Resolved`).
- Never silently create duplicates: if an unlinked item matches an existing child under the confirmed parent by normalized title, the script halts; pass `--link-existing` only after confirming with the user that it is the same item.
- Never commit automatically. When live sync updates `docs/work/` YAML frontmatter, report the modified files so the user/agent commits them cleanly in the repo that owns `docs/work/`: if `docs/work/` is its own nested Git checkout (`git -C docs/work rev-parse --show-toplevel` differs from outer root, checked independently of `git check-ignore`), commit inside `docs/work/` on its current branch by explicit path (HALT if `docs/work/` is on a detached HEAD, never create/switch branches there, and never `git add -f` in the outer repo); otherwise commit on the outer feature branch (or directly on `main` if only non-code docs changed).

## Auto-detection & selection

- `--project-root` defaults to the nearest `.git` ancestor (fallback: nearest `docs/work/`, then cwd); `--store` defaults to `<project-root>/docs/work`.
- `--org-url` and `--project` are inferred from `git remote get-url origin` when it points to Azure DevOps (`dev.azure.com` or `*.visualstudio.com`); pass them explicitly otherwise. `--credential-target` defaults to `<project>-AzureDevOps`.
- **Folders & files:** scans `docs/work/YYYY-MM-DD-<branch-slug>/01-*.md`..`NN-*.md`. Optional `00-overview.md` is prepended as Feature Overview context (omit with `--no-context`) and is not synced as a child unless explicitly passed via `--file`.
- **Selection flags:**
  - `--current-branch` — selects the newest dated folder matching the active git branch (fails on detached HEAD).
  - `--branch <name-or-folder>` — selects an exact `YYYY-MM-DD-<branch-slug>` folder or unique branch slug (fails loudly if a bare slug matches multiple dated folders).
  - `--group <folder-or-slug>`, `--file <path>`, `--only <numbers-or-slugs>` (e.g. `1,2-4` or `01,03`), `--include-synced`, `--unsynced-only`.

## Mapping, tags, inheritance & write-back

- **Work item type (`--work-item-type auto`):** explicit frontmatter `type: bug` / `type: bugfix` maps to `Bug` (description written to `Microsoft.VSTS.TCM.ReproSteps`) while explicit `type: feature` / `type: chore` maps to `User Story` (`System.Description`); when `type:` is omitted, `bug-`/`fix-` file or branch slugs fall back to `Bug`. Acceptance criteria receive `## Definition of Done` + `## Verification & Review`.
- **Monotonic states:** `planned -> New`, `blocked -> Active`, `done -> Resolved` (never auto-`Closed` before PR merge). Existing `Closed`/`Removed`/`Done` states are never touched; use `--no-state` to skip state updates.
- **Zero tag pollution:** emits at most one clean `<branch-slug>` tag (or none with `--no-tags`, plus any explicit `--extra-tag`) and preserves all manually-added ADO tags. Never emits `work-*` or hash tags into ADO.
- **Parent create-time inheritance:** when `--assigned-to`, `--iteration-path`, or `--area-path` is omitted, new children inherit those fields from their confirmed parent (skipping cross-project area/iteration paths and inactive assignees). On updates, omitted flags never overwrite existing ADO values.
- **Frontmatter write-back:** atomically records `ado_work_item_id`, `ado_url`, `ado_parent_id`, and `ado_sync_hash` in YAML frontmatter (preserving UTF-8 BOM, CRLF/LF line endings, and body byte-for-byte; opt out with `--no-write-metadata`). `ado_sync_hash` drives local content idempotency while live `Title`, `Points`, monotonic `State`, and missing tags still reconcile.

## Human Touch Hours & Story Points

Estimate active human involvement in an AI-assisted workflow (not elapsed wall time or AI runtime):

- `0.20x` prior baseline for docs/ADR-only work
- `0.30x` for standard implementation work
- `0.40x` for external integrations, cross-repo work, deployment evidence, or high-risk ops

| Human Touch Hours | Story Points |
|---:|---:|
| `<= 6h` | 1 |
| `<= 12h` | 2 |
| `<= 18h` | 3 |
| `<= 30h` | 5 |

Above `30h` (`8+`) is rejected and must be split into smaller items. Default points field is `Microsoft.VSTS.Scheduling.StoryPoints` (use `--points-field Microsoft.VSTS.Scheduling.Effort` for Scrum).

## Standard workflow

Run from the repository root with `uv`:

```powershell
$script = ".agents\skills\azure-devops-sync\scripts\sync_work_to_ado.py"

# 1. Discover unsynced work items (zero network calls, zero disk writes).
uv run --no-project --python 3.12 $script --discover
uv run --no-project --python 3.12 $script --current-branch --discover --json

# 2. Preview against live ADO under confirmed parent ID(s).
uv run --no-project --python 3.12 $script `
  --current-branch --parent-id <ID> --points-default 0.5 --dry-run

# 3. Apply sync (creates/updates work items and records ado_* frontmatter).
uv run --no-project --python 3.12 $script `
  --current-branch --parent-id <ID> --points-default 0.5

# 4. Link an existing child matched by title after user confirmation.
uv run --no-project --python 3.12 $script `
  --current-branch --parent-id <ID> --link-existing --dry-run

# 5. Update Story Points only on existing children.
uv run --no-project --python 3.12 $script `
  --current-branch --parent-id <ID> --points "01=1,02=2" --points-only --dry-run

# 6. Pre-migration BMad tag backfill (resolves legacy story-*/bmad-item-* tags).
uv run --no-project --python 3.12 $script `
  --backfill-bmad-tags --parent-id <ID> --bmad-store _bmad-output --dry-run
```

## Verification checklist

- `--discover` listed the expected dated folders, inferred `Bug`/`User Story` types, and states with zero network calls.
- Live `--dry-run` printed confirmed parent ID, title, project, work item type, resolved create-time fields, and planned metadata write-back without modifying files.
- Live apply recorded `ado_work_item_id`, `ado_url`, `ado_parent_id`, and `ado_sync_hash` in YAML frontmatter without altering line endings or document body.
- Follow-up `--dry-run` with `--include-synced` (or `--current-branch`) reports `unchanged` for every item and zero pending metadata updates.
- `git diff --check` passes and no `__pycache__` directory remains.
