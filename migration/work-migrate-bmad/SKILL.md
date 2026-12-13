---
name: work-migrate-bmad
description: One-time migration helper installed only when worklens-sync migrates a BMad repository. Distills backed-up _bmad/custom/ rules into AGENTS.md, guides ADO ID backfill, migrates in-progress branched work to docs/work/, and self-cleans when finished.
---

# Migrate Legacy BMad Content to `worklens`

Use this temporary helper after `worklens-sync --from-bmad` has migrated the runtime (removed `_bmad/` after a verified backup, replaced BMad skills, unwrapped `<!-- bmad:context -->` in `AGENTS.md`, and left `_bmad-output/` untouched).

## Workflow

1. **Locate the external backup and legacy artifacts:**
   - Find the verified backup of `_bmad/custom/` created by `worklens-sync` under `%USERPROFILE%\.worklens\backups\<repo>-<timestamp>\custom\` (also recorded as `last_bmad_backup` in `%USERPROFILE%\.worklens\registry.json`, or run `worklens-sync doctor`).
   - Inspect `_bmad-output/` (read-only). Note whether `_bmad-output/.git` exists as a separate nested repository.

2. **Distill project rules into `AGENTS.md`:**
   - Read backed-up `project/*.toml` and `policies/*.md` files.
   - Distill only genuinely valuable, repo-specific engineering/domain rules into `AGENTS.md` **outside** `<!-- worklens:start ... -->` / `<!-- worklens:end -->`.
   - Drop BMad workflow ceremony overrides (template bindings, agent persona tweaks, step hooks).
   - Never copy personal `*.user.toml` or `config.toml` preferences into tracked git files.

3. **Backfill Azure DevOps IDs (if the repo uses ADO):**
   - Before migrating or archiving `_bmad-output/`, run `azure-devops-sync`'s backfill helper against each confirmed parent work item ID so legacy `story-*` / `bmad-item-*` tags map back to `ado_work_item_id`:
     ```powershell
     uv run --no-project --python 3.12 .agents\skills\azure-devops-sync\scripts\sync_work_to_ado.py `
       --backfill-bmad-tags --parent-id <ID> --bmad-store _bmad-output --dry-run
     ```
   - Confirm with the user before applying without `--dry-run`.

4. **Migrate ONLY in-progress work with an existing branch:**
   - `worklens` treats external trackers (Azure DevOps / GitHub Issues) as the backlog.
   - Migrate **only** in-progress BMad items that already have an active feature branch into `docs/work/YYYY-MM-DD-<branch-slug>/01-<slug>.md` (carrying over `ado_work_item_id`, `ado_url`, and `ado_parent_id` in YAML frontmatter).
   - **Do not** invent fake branch folders for unstarted backlog items or completed historical epics: sync unstarted items to ADO (or leave them archived in `_bmad-output/`).
   - Leave `_bmad-output/` untouched until the user explicitly chooses to archive or delete it.

5. **Self-clean when finished:**
   - Summarize what was distilled into `AGENTS.md`, which ADO IDs were backfilled, and which in-progress items were migrated.
   - After user confirmation, delete `.agents/skills/work-migrate-bmad/` so this one-time helper does not linger in the repository. Leave the external `%USERPROFILE%\.worklens\backups\` copy intact until the user chooses to remove it.
