---
id: "01"
type: bug
status: done
created: 2026-12-17
---

# Clean up local BMad remnants after migration and pull

## Request
- **Asked:** Finish retiring `_bmad-output/` on the migrating machine. When teammates pull the migration commit, let them clean up previously ignored files and local Git exclusions through normal `worklens-sync` without restarting migration.
- **Clarified:** Each clone has its own backups. A teammate accepts a cleanup prompt during interactive sync. A verified personal-only backup created by that cleanup must never trigger helper installation on the same run or a later `--from-bmad` run.
- **Out of scope:** Root ignore rules, Git hooks, changes to unrelated migration behavior, and managing or ignoring `.claude/` or `CLAUDE.md`.

## Definition of Done
- [x] In `installer/install.py`, sync and doctor recognize a migrated clone by a valid Worklens block in `AGENTS.md`, no BMad template or context markers, no BMad skills, no legacy `.github/instructions/bmad-template.instructions.md`, no `_bmad/.bmad-template-state.json` or state error, and zero tracked entries under both BMad trees. Local remnants include any untracked `_bmad/`, disposable-only `_bmad-output/`, or local BMad exclude block, even in isolation.
- [x] A confined inspection permits output cleanup only for a real, untracked directory tree containing only directories and `*.pyc` files. Reject any `.git` entry, symlink or junction at any depth, including a linked root. Preserve and report real files even inside `__pycache__/`. If Git or filesystem checks fail or contents change, leave uncertain content intact.
- [x] `worklens-sync doctor` distinguishes post-pull remnants from an unmigrated installation and explains interactive sync and explicit `--from-bmad` cleanup without modifying files. Interactive sync prompts for cleanup and continues normal sync. Declining, `--no-migrate-bmad`, and non-interactive sync without explicit consent leave remnants intact. Non-interactive sync reports the cleanup command.
- [x] After consent, externally back up all of `_bmad/custom/` when present and verify every file by SHA-256 before deleting `_bmad/`. Preserve recovery on failure. Remove only the BMad block from `.git/info/exclude`, retain the existing notice when `.claude/` exists, and delete only verified disposable output. Report retained output.
- [x] Separate backup from helper eligibility. Personal preferences (`*.user.toml`, `config.toml`), `.gitignore` and Python caches alone require no helper during post-pull cleanup. Preserve project and policy files in the backup and install the helper for them. Preserve first-time migration, pending recovery, and explicit helper reinstall for real output or a live prior migration backup, including the existing config-only recovery case.
- [x] In `migration/work-migrate-bmad/SKILL.md` Step 6.2, retain archive and consent safeguards. After tracked `git rm -r _bmad-output`, inspect ignored and untracked leftovers and empty directories on disk. Apply the same disposable-only checks. Report other files and require verified backup and confirmation before removal. Never follow links or remove nested repositories during cleanup.
- [x] Step 6 tells teammates that pulling removes nested ignore rules and can expose local preferences and render caches, leave output caches or empty directories, and retain the clone-local `# >>> bmad-template` exclude block. Direct them to run `worklens-sync` and accept cleanup.
- [x] In `installer/tests/test_installer.py`, reproduce a committed migration pulled into a second clone with no prior backup, local `*.user.toml`, rendered files, `ops/__pycache__/*.pyc`, empty output directories and a legacy exclude block. Verify doctor guidance, consent paths, backup contents, cleanup, unrelated exclude preservation, clean follow-up diagnosis and no helper on repeat explicit runs.
- [x] Cover output-only and exclude-only remnants, tracked entries, ignored and untracked notes, nested `.git`, symlinks and junctions where supported, backup failure and project customizations. Existing migration tests pass unchanged.
- [x] `uv run --no-project --python 3.12 installer\maintain.py check` passes.
- [x] `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` passes.
- [x] `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passes.

## What Was Done & Why

- Keep verified cleanup backups separate from migration recovery so repeat syncs do not resurrect the helper or overwrite earlier project backups.
- Recheck Git and the output inventory after consent. Delete verified entries bottom-up so newly added files survive. Stop on unexpected runtime content outside custom and render, or nested repositories and links.
- Keep the shared exclude block while a sibling worktree has a BMad runtime. Document cleanup and retirement in the README and migration handoff.

## Verification & Review

- Added `test_post_pull_bmad_cleanup` because existing migration fixtures do not reproduce a second clone pulling tracked ignore-file deletions. It failed first on the original doctor guidance and passed after implementation. Existing tests unchanged, none removed.
- Review pass 1 corrected access-time sensitivity, changed-output handling, unsafe runtime content, nested project config classification and documentation. Extended the regression for late writes, nested Git and prior backup recovery.
- Review pass 2 protected local runtime files alongside tracked output, kept non-Git sync working and verified prior backup identity. The same test reproduced premature shared exclude removal, an existing issue fixed here because the cleanup path shares the migration block. Both review digest checks passed. No findings dismissed.
- Final checks passed on Windows, including junctions. The POSIX symlink branch was not executed.

```powershell
uv run --no-project --python 3.12 python -B -m unittest discover -s installer/tests -k post_pull -v
uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .
uv run --no-project --python 3.12 installer\maintain.py check
uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v
uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v
uv run --no-project --python 3.12 installer/install.py doctor .
git diff --check
```

Maintenance, local self-sync and doctor passed. Installer tests passed 9/9 and Azure DevOps sync tests passed 12/12.
