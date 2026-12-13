---
id: "03"
type: feature
status: done
created: 2026-12-13
---

# Overhaul BMad Migration, Helper Refresh, and `v0.2.0` Release Prep

## Request
- **Asked:** Overhaul `migration/work-migrate-bmad/SKILL.md` to inventory and migrate all open BMad work (unstarted → `_backlog/`, in-progress with branch → dated branch folder, built waiting on someone → `_backlog/` with `status: waiting`, done/dropped stays archived) after one user confirmation, audit backed-up policies and `AGENTS.md` against `worklens` rules, handle nested repos/worktrees/public-repo warnings, and update `installer/install.py` so already-migrated projects receive updated `work-migrate-bmad` copies on sync. Bump `manifest.toml` to `0.2.0` and refresh `README.md` footprint table.
- **Clarified:**
  - `installer/install.py` refreshes `.agents/skills/work-migrate-bmad/` automatically during `worklens-sync` whenever that directory is already present, and reinstalls it when `--from-bmad` is passed on an already-migrated repo with `_bmad-output/` or a live backed-up `custom/` directory.
  - `_bmad-output/` remains read-only unless the user agrees to a change there, and is never deleted by the skill.
- **Out of scope:** Auto-editing linked worktrees' `AGENTS.md` files (report them instead).

## Definition of Done
- [x] `migration/work-migrate-bmad/SKILL.md` covers full read-only inventory (`tickets.toml`, `*-plan.md`, story-only entries, `deferred-work.md`, retro action items, waiting notes, unmerged epics vs. git), single confirmation, destinations table, public-repo/visibility check, idempotent re-runs, 3-list rule comparison, nested repo/worktree handling, and pre-self-removal verification.
- [x] `installer/install.py` refreshes an existing `work-migrate-bmad` helper on normal sync and reinstalls it via `--from-bmad` when `_bmad-output/` or a live `last_bmad_backup` custom backup exists, covered by `installer/tests/test_installer.py`.
- [x] `manifest.toml` bumped to `0.2.0`, `README.md` updated (including re-measured instruction footprint), and all 3 verification suites pass (`maintain.py check`, `installer/tests`, `azure-devops-sync` tests).
- [x] Scratch-repo migration trial verifies full inventory, confirmation gate, idempotency, public-repo warning, and conflicting `AGENTS.md` rule detection.

## What Was Done & Why
- Overhauled `migration/work-migrate-bmad/SKILL.md` into a 6-step read-only inventory → single confirmation → optional ADO backfill → idempotent migration → 3-list `AGENTS.md`/policy rule audit → pre-removal verification workflow.
- Updated `installer/install.py` so already-migrated repos refresh `.agents/skills/work-migrate-bmad/` automatically on normal sync while the folder exists, do not reinstall it once deleted on normal sync, and reinstall it on explicit `--from-bmad` when `_bmad-output/` or a live backed-up `custom/` dir exists.
- Fixed two bugs caught by our `work-review` lenses: (1) `migrate_from_bmad` now returns `helper_installed` so fresh migrations no longer invoke `_install_migration_helper` twice in the same run; (2) `live_prior_backup` checks `(Path(raw_prior_backup) / "custom").is_dir()` before using `last_bmad_backup` for `--from-bmad` reinstalls.
- Bumped `manifest.toml` to `0.2.0`, re-measured and updated the `README.md` instruction footprint table, and self-synced `worklens` (`AGENTS.md` stamped `v0.2.0`).

## Verification & Review
- **Automated suites (post-patch):**
  - `uv run --no-project --python 3.12 installer\maintain.py check` — PASSED (`v0.2.0`, 4 managed skills, `work-migrate-bmad`)
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v` — 7/7 PASSED
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` — 12/12 PASSED
- **Scratch-repo Trial C (legacy BMad repo outside `worklens`, Phase 1 & 2 PASS):**
  - Phase 1 read-only inventory left `git status` unchanged, classified all 5 items accurately (`S-01` in-progress with branch, `S-02` `tickets.toml`-only, `S-03` built waiting on vendor per `s03-webhook-plan.md`, `S-04` done, `deferred-work.md` item), warned about committing `docs/work/` to a public remote, and flagged both the conflicting push rule and stale `_bmad/scripts/old_check.py` reference in `AGENTS.md`.
  - Phase 2 migrated all 4 open items to their exact destinations while keeping `_bmad-output/` byte-for-byte intact; a second run created 0 duplicate files.
- **Review lenses (`edge-case-claims`, `verification-gap`, `intent-simplicity`):** Patched duplicate `_install_migration_helper` call on fresh migration, verified live `custom/` dir before `last_bmad_backup` reinstall, extended `test_bmad_auto_detection_verified_external_backup_and_migration` for single-banner assertion + `_bmad-output/`-only fresh clone + `ctx_only` negative guard + deleted-backup guard, and applied Trial C's 5 wording clarifications (`WORKLENS_CACHE_ROOT`, current-tree write guidance, `- **Clarified:**` mapping, Step 5 stale-ref/absorbed-rule listing, and commit timing).
- **Tests:** Extended 1 existing test (`test_bmad_auto_detection_verified_external_backup_and_migration`); added 0 new test methods; removed 0.
