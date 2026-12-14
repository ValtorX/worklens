---
id: "01"
type: bug
status: done
created: 2026-12-14
---

# `v0.2.4` Force-Update Moved Tags in `worklens-sync.cmd` Cache Fetch

## Request
- **Asked:** Update `bootstrap/worklens-sync.cmd` to pass `--force` when fetching tags into the local `%USERPROFILE%\.worklens\repo` cache so re-pointed tags / rewritten upstream history do not break future `worklens-sync` runs, and ship as `v0.2.4`.
- **Clarified:**
  - Change line 307 of `bootstrap/worklens-sync.cmd` from `fetch --prune --prune-tags --tags origin` to `fetch --force --prune --prune-tags --tags origin`.
  - Extend `test_bootstrapper_cmd_help_release_tag_ref_and_pgit_guard` in `installer/tests/test_installer.py` first (Red → Green) to force-move an already-cached tag on the remote and verify `worklens-sync.cmd` updates cleanly without clobber rejection.
  - Bump `manifest.toml` to `0.2.4`, update `README.md` footprint header, and sync `.agents/` + `AGENTS.md`.
- **Out of scope:**
  - Rewriting history itself (handled separately after merging `v0.2.4`).

## Definition of Done
- [x] Extend `test_bootstrapper_cmd_help_release_tag_ref_and_pgit_guard` in `installer/tests/test_installer.py` first (Red → Green) so a force-moved tag on `remote_src` fails before the fix and succeeds after the fix.
- [x] `bootstrap/worklens-sync.cmd` line 307 runs `fetch --force --prune --prune-tags --tags origin`.
- [x] `manifest.toml` is bumped to `0.2.4`, `README.md` heading updated to `v0.2.4`, and local dogfood self-sync updates `.agents/` and `AGENTS.md` cleanly.
- [x] All three verification commands pass with zero errors:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why
- Updated `bootstrap/worklens-sync.cmd` line 307 from `fetch --prune --prune-tags --tags origin` to `fetch --force --prune --prune-tags --tags origin` so cached `%USERPROFILE%\.worklens\repo` clones handle re-pointed release tags and rewritten upstream history cleanly instead of failing with `(would clobber existing tag)`.
- Extended `test_bootstrapper_cmd_help_release_tag_ref_and_pgit_guard` in `installer/tests/test_installer.py` to rewrite upstream `main` via `commit --amend` (`v0.3.1`), force-move already-cached `v0.2.0+build.5` to the rewritten commit, and assert that `worklens-sync.cmd` fetches cleanly, updates both the cached tag and `HEAD`, and transitions `target/AGENTS.md` to `v0.3.1`.
- Bumped `manifest.toml` to `0.2.4`, updated `README.md`, and synced `.agents/` and `AGENTS.md`.

## Verification & Review
- **Red → Green:** Extended `test_bootstrapper_cmd_help_release_tag_ref_and_pgit_guard` first and observed Red (`! [rejected] v0.2.0+build.5 -> v0.2.0+build.5 (would clobber existing tag)`), applied `--force` in `bootstrap/worklens-sync.cmd`, and observed Green.
- **Tests extended / added / removed:** Extended 1 existing high-level test (`test_bootstrapper_cmd_help_release_tag_ref_and_pgit_guard`); 0 new tests added; 0 tests removed; 0 older bugs found.
- **`work-review`:** Combined fast-path review (`edge-case-claims`, `verification-gap`, `intent-simplicity`, mutation-guard digest matched) flagged 1 verified `verification-gap` finding — patched the test to exercise a non-fast-forward `commit --amend` (`v0.3.1`) and verify `cache/repo HEAD` and `target/AGENTS.md` transition end-to-end (0 dropped noise, 0 `decision_needed`).
- **Post-patch verification commands (with `PYTHONDONTWRITEBYTECODE=1`):**
  - `uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .` → synced `v0.2.4` cleanly
  - `uv run --no-project --python 3.12 installer\maintain.py check` → PASSED (`v0.2.4`, 4 managed skills, migration helper `work-migrate-bmad`)
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v` → 8/8 OK
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` → 12/12 OK
