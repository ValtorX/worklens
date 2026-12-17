---
name: work-migrate-bmad
description: One-time migration helper installed when worklens-sync migrates a BMad repository (and refreshed on sync while present). Inventories all open BMad work against git, migrates approved items to docs/work/ and docs/work/_backlog/, audits AGENTS.md rules against worklens, guides optional ADO ID backfill, offers guarded _bmad-output/ retirement, and self-cleans after verification.
---

# Migrate Legacy BMad Content to `worklens`

Use this temporary helper after `worklens-sync --from-bmad` has migrated the runtime (removed `_bmad/` after a verified external backup, replaced BMad skills, unwrapped `<!-- bmad:context -->` in `AGENTS.md`, and preserved output for review). On already migrated clones, consented cleanup can remove empty or bytecode-only output. Personal-only cleanup backups do not trigger this helper.

**Safety invariant:** Leave `_bmad-output/` read-only throughout inventory and migration (Steps 1–5). Never delete `_bmad-output/` without satisfying the recoverability guardrails and explicit user confirmation in Step 6.

## Step 1: Read-Only Inventory (Write Nothing Yet)

1. **Locate backup & storage layout:**
   - Find the verified `_bmad/custom/` backup under `%WORKLENS_CACHE_ROOT%\backups\<repo>-<timestamp>\custom\` (default `%USERPROFILE%\.worklens\backups\...`; also recorded as `last_bmad_backup` in `registry.json`, or shown by `worklens-sync doctor`).
   - Inspect `_bmad-output/` read-only and check whether `_bmad-output/.git` is a nested repository or worktree.
   - Determine whether `docs/work/` is committed, git-ignored (`git check-ignore -q docs/work`), or a symlink/nested repo, and whether the repository where `docs/work/` will be committed is **public**.
   - Check `git worktree list` for linked worktrees that carry their own older `AGENTS.md` or BMad references (report them; **never** edit other worktrees, as another agent may be working there).
2. **Read every BMad status source before judging:**
   - Initiatives, epics, stories, and all `tickets.toml` files — including stories that exist *only* as entries in `tickets.toml` with no separate Markdown file.
   - Matching `*-plan.md` files (real status often lives there — e.g. `done`, `built`, `dropped`, `complete`, `measured` — rather than in the ticket file).
   - Loose backlog items with `id` in frontmatter, `deferred-work.md`, retrospective action items, trailing `"waiting on ..."` notes in done items, and epics whose stories are done but which were never closed or merged.
   - Cross-check all items against git: local/remote branches, open pull requests (when `gh` or a tracker CLI is available), and commits (a missing plan file can mean not started *or* stale records).
3. **Present one confirmation table:**
   - Show one table: **Item | State | Evidence | Proposed Destination**.
   - List unclear items separately with one focused question each.
   - State clearly where `docs/work/` will be stored (committed, ignored, or linked), and **warn explicitly** if private notes would be written into a **public** repository.

## Step 2: One User Confirmation

Wait for the user to correct and approve the inventory table before creating, moving, or editing any file.

## Step 3: Optional Azure DevOps ID Backfill

If the repository syncs with Azure DevOps **and `_bmad-output/` exists**, run `azure-devops-sync`'s backfill helper **once** in read-only `--dry-run --json` mode passing **all** confirmed parent work item IDs in that single invocation (`--parent-id <ID>` for one parent, or `--parent-map` with the complete parent set for multiple parents) so legacy `story-*` / `bmad-item-*` tags map to `ado_work_item_id`, `ado_url`, and `ado_parent_id` without modifying `_bmad-output/` and cross-parent collisions are detected as `multiple_ado_items` (if `_bmad-output/` is absent, skip directly to Step 5):

```powershell
uv run --no-project --python 3.12 .agents\skills\azure-devops-sync\scripts\sync_work_to_ado.py `
  --backfill-bmad-tags --parent-id <ID> --bmad-store _bmad-output --dry-run --json
```

Carry those resolved ADO fields from that single combined run into the migrated `docs/work/` frontmatter in Step 4 (never merge separate per-parent runs, honor `multiple_ado_items` skips, keep `_bmad-output/` read-only, and never run without `--dry-run` unless the user explicitly asks to backfill `_bmad-output/` in place).

## Step 4: Migrate Approved Open Work (Idempotent)

Route each approved item by state:

| State | Destination |
| --- | --- |
| Not started, part of work with an existing branch or dated folder | `docs/work/YYYY-MM-DD-<branch-slug>/NN-<slug>.md` (`status: planned`), numbered in build order with any closing or release item last |
| Not started, no branch yet | `docs/work/_backlog/<slug>.md` (`status: open`), one file each |
| In progress, with a branch | `docs/work/YYYY-MM-DD-<branch-slug>/NN-<slug>.md` (`status: planned`), holding only what remains |
| Built, waiting on someone else | `docs/work/_backlog/<slug>.md` (`status: waiting`, with `Waiting on:` stating who/what it waits on and what to do after) |
| Done or dropped | Stays in `_bmad-output/` (or archived Git history if `_bmad-output/` is retired in Step 6) |

- Follow the work-record format (`work-plan`, putting known facts and `_bmad-output/` source links under `- **Clarified:**`) and backlog format (`.agents/skills/work-plan/references/backlog.md`, using `- **Known:**`).
- Write migrated files in the current working tree without switching branches over uncommitted `worklens-sync` changes (for any existing branch named by a dated folder, tell the user how to carry or cherry-pick the new dated folder onto that branch if needed).
- Each migrated item must carry its goal, acceptance criteria, known facts, and the path/link to the original `_bmad-output/` record so it can be picked up without consulting the archive. Copy acceptance criteria from the source as written; if rewording is unavoidable, preserve the proof type (test, measurement, or manual check), its threshold, and any accepted exceptions recorded in the item, plan, or parent. Preserve `ado_work_item_id`, `ado_url`, and `ado_parent_id` in frontmatter if present. Omit secrets and personal data.
- **Safe to run again:** Before creating a file, check existing `docs/work/_backlog/` and `docs/work/YYYY-MM-DD-*/` files (by slug, title, or source-record link) so re-runs never create duplicates. Output an old-item → new-location mapping.
- Stage and commit migrated records only once Steps 4–6 are approved by the user (in Step 6.4 below, rather than making half-finished commits mid-migration).

## Step 5: Audit Rules & `AGENTS.md`

Compare all backed-up `project/*.toml` and `policies/*.md` files **and all of `AGENTS.md` outside `<!-- worklens:start ... -->` / `<!-- worklens:end -->`** against the active worklens rules inside the managed block. Show three explicit lists:

1. **Rules to keep** — valuable repo-specific engineering/domain rules not covered by worklens.
2. **Rules that contradict worklens or reference removed BMad paths** — e.g., an older push/commit or workflow rule conflicting with the managed block, or stale references to `_bmad/`, removed `bmad-*` skills, or BMad scripts.
3. **Rules that worklens absorbs, drops, or changes** — distinguish former BMad policies already absorbed by worklens from policies that differ or are dropped.

Let the user decide on lists 2 and 3, then edit `AGENTS.md` outside the managed block. Drop BMad workflow ceremony overrides and never copy personal `*.user.toml` or `config.toml` preferences into tracked files.

## Step 6: Verify, Offer `_bmad-output/` Retirement, Self-Remove & Commit

1. **Pre-retirement verification:**
   - Confirm every approved open item from Step 1 has a destination in `docs/work/` or `docs/work/_backlog/`.
   - Before offering to retire `_bmad-output/`, reread each migrated item side-by-side against its source (the item, its `*-plan.md`, and the parent's "Done when" and constraints) and fix any missing facts, changed proof types or thresholds, or dropped accepted exceptions.
   - Search outside `_bmad-output/` (`AGENTS.md`, `README.md`, scripts, CI/docs) for remaining references to `_bmad/`, removed `bmad-*` skills, or BMad scripts, and report anything left plus any linked worktrees whose `AGENTS.md` still needs manual attention.
   - If `docs/work/` is a nested Git checkout, verify it is **not** on a detached HEAD before retiring `_bmad-output/` or removing this helper (HALT and let the user check out a branch first so migrated records are not left uncommitted).
2. **Proactively offer `_bmad-output/` retirement (default final step when `_bmad-output/` exists):**
   Offer to archive and remove `_bmad-output/` now so legacy BMad files do not linger (requiring explicit user confirmation before any deletion; if the user declines, leave `_bmad-output/` intact and skip to step 3). Before any deletion, satisfy every guardrail below:
   - **Recoverability check by storage type:**
     - **Tracked in the main repo:** Ensure all `_bmad-output/` contents are committed, then create an archive tag (e.g., `archive/bmad-output`) at the pre-removal commit `<commit>`. Before pushing the tag to a remote, inspect all Git history reachable from `<commit>` (not only the current `_bmad-output/` tree) for private notes or sensitive content and warn the user if the remote is **public** (pushing the tag publishes that reachable history); if publication is not approved, do **not** push the tag and keep a verified private/external backup instead. Otherwise, push the tag when a remote exists before any shared `docs/work/` record links to `<commit>`.
     - **Nested Git repo, linked worktree, or submodule (`_bmad-output/.git`):** Verify `_bmad-output/` has a clean working tree, check for ignored files (`git -C _bmad-output status --ignored --short`) and require a verified external backup of any ignored content (clean status and archive tags do not preserve ignored files), create an archive tag (e.g., `archive/bmad-output`) at `<commit>`, inspect all reachable history from `<commit>` for private notes before pushing (warning if its remote is **public**; if publication is not approved, do **not** push and require a verified private/external backup instead), and verify the tag is pushed to its remote — **refuse deletion** if dirty, unbacked-up ignored files exist, untagged, or unpushed (without an approved private backup).
     - **Untracked / git-ignored (not in Git history):** **Refuse** `git show` link rewriting (the files do not exist in Git history) and require a verified external backup/archive outside the repository before any deletion.
   - **Preserve facts & rewrite links:**
     - Copy any still-needed context or decisions from `_bmad-output/` into the migrated `docs/work/` records so they stand on their own.
     - Rewrite `_bmad-output/<path>` links in `docs/work/` (and elsewhere in the repo):
       - **Tracked in the main repo (published tag or local-only repo):** rewrite to `git show <commit>:_bmad-output/<path>` and state that the command runs in the **outer/main repository** (important when `docs/work/` is a separate checkout).
       - **Nested archive repo / worktree / submodule (pushed tag):** before deleting `_bmad-output/.git`, record the archive repository's remote URL alongside `<repo>@<commit>:<path>` and a retrieval command (e.g., clone/fetch the recorded remote and run `git show <commit>:<path>`).
       - **Untracked / git-ignored, or when tag publication was declined:** replace links with the verified private/external backup location and retrieval steps instead of linking to an unpushed commit or `git show`.
     - Verify zero broken `_bmad-output/` links remain anywhere outside `_bmad-output/`.
   - **Remove only after explicit confirmation:** Once all checks above pass and the user explicitly confirms deletion, remove `_bmad-output/` using the matching mechanism (`git rm -r _bmad-output` when tracked in the main repo, `git worktree remove` when it is a linked Git worktree, `git submodule deinit` + `git rm` when it is a Git submodule, or filesystem removal for a verified standalone nested repo or externally backed-up untracked directory).
   - After tracked removal, check whether `_bmad-output/` still exists. Check `git status --ignored --short -- _bmad-output` and `git ls-files -- _bmad-output`, then inspect the whole remaining tree including empty directories without following links. Only remove verified bytecode files (`*.pyc`) and empty directories bottom-up when no tracked entries remain and the entire tree consists of these alone. Stop and report any inspection failure, link, junction, nested `.git` or other file, even under `__pycache__/`. Require verified external backup and renewed confirmation before removing user files.
3. **Self-remove helper:** Only after explicit user confirmation, delete `.agents/skills/work-migrate-bmad/` so this temporary helper does not linger (always leaving `%USERPROFILE%\.worklens\backups\` intact, and leaving `_bmad-output/` intact if retirement was declined).
4. **Commit approved changes in each owning repository:** Once Steps 4–6 are approved, stage by explicit path (never `git add -f` ignored paths) and commit cleanly in each repository that owns modified files:
   - **Migrated `docs/work/` records:** in the repository that owns `docs/work/` (if `docs/work/` is a nested Git checkout, commit on its current branch and HALT if detached HEAD).
   - **Outer repository changes** (`AGENTS.md` edits from Step 5, tracked `_bmad-output/` removal from Step 6.2 — separate from the pre-removal archive commit — and any tracked helper removal): in the outer repository (deferring commit message conventions to `AGENTS.md` when specified).
5. **Handoff for teammates:** After pulling the migration, deleted ignore files can expose local `_bmad/custom/*.user.toml` and `_bmad/render/` caches. Empty directories or bytecode under `_bmad-output/` and the local `# >>> bmad-template` block in `.git/info/exclude` can also remain. Run `worklens-sync` in each clone and accept the cleanup prompt to back up preferences and remove remnants.
