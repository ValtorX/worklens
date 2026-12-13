---
id: "03"
type: feature
status: planned
created: 2026-12-13
---

# Overhaul BMad Migration, Helper Refresh, and `v0.2.0` Release Prep

## Request
- **Asked:** Overhaul `migration/work-migrate-bmad/SKILL.md` to inventory and migrate all open BMad work (unstarted → `_backlog/`, in-progress with branch → dated branch folder, built waiting on someone → `_backlog/` with `status: waiting`, done/dropped stays archived) after one user confirmation, audit backed-up policies and `AGENTS.md` against `worklens` rules, handle nested repos/worktrees/public-repo warnings, and update `installer/install.py` so already-migrated projects receive updated `work-migrate-bmad` copies on sync. Bump `manifest.toml` to `0.2.0` and refresh `README.md` footprint table.
- **Clarified:**
  - `installer/install.py` refreshes `.agents/skills/work-migrate-bmad/` automatically during `worklens-sync` whenever that directory is already present, and reinstalls it when `--from-bmad` is passed on an already-migrated repo with `_bmad-output/` or `last_bmad_backup`.
  - `_bmad-output/` remains read-only unless the user agrees to a change there, and is never deleted by the skill.
- **Out of scope:** Auto-editing linked worktrees' `AGENTS.md` files (report them instead).

## Definition of Done
- [ ] `migration/work-migrate-bmad/SKILL.md` covers full read-only inventory (`tickets.toml`, `*-plan.md`, story-only entries, `deferred-work.md`, retro action items, waiting notes, unmerged epics vs. git), single confirmation, destinations table, public-repo/visibility check, idempotent re-runs, 3-list rule comparison, nested repo/worktree handling, and pre-self-removal verification.
- [ ] `installer/install.py` refreshes an existing `work-migrate-bmad` helper on normal sync and reinstalls it via `--from-bmad` when `_bmad-output/` or `last_bmad_backup` exists, covered by `installer/tests/test_installer.py`.
- [ ] `manifest.toml` bumped to `0.2.0`, `README.md` updated (including re-measured instruction footprint), and all 3 verification suites pass (`maintain.py check`, `installer/tests`, `azure-devops-sync` tests).
- [ ] Scratch-repo migration trial verifies full inventory, confirmation gate, idempotency, public-repo warning, and conflicting `AGENTS.md` rule detection.

## What Was Done & Why

## Verification & Review
