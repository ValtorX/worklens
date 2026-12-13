---
id: "02"
type: feature
status: done
created: 2026-12-13
---

# Built-In Worklens Backlog (`docs/work/_backlog/`)

## Request
- **Asked:** Add a tracker-independent built-in backlog at `docs/work/_backlog/<slug>.md` (supporting `status: open` and `status: waiting`), update `work-plan`, `work-build`, `rules/agents-rules.md`, and `README.md`, and keep backlog format/rules in one shared reference file loaded only when the backlog is used.
- **Clarified:**
  - Store the shared reference at `skills/work-plan/references/backlog.md` and link it from `skills/work-build/SKILL.md` via `../work-plan/references/backlog.md`, extending `installer/maintain.py` to validate cross-skill relative links.
  - Only the user (or an agent explicitly asked/approved by the user) may add backlog items; agents must never defer verified bugs into `_backlog/`.
  - Check local and remote branches for an existing record with the same slug before starting a backlog item.
  - Confirm `batch-mode.md` and `azure-devops-sync` never pick up `_backlog/`.
- **Out of scope:** Syncing `_backlog/` items to Azure DevOps.

## Definition of Done
- [x] `skills/work-plan/references/backlog.md` defines the exact frontmatter, sections, `open`/`waiting` lifecycle, move-on-start, drop rules, protected-branch/ignored-folder/public-repo notes, and branch-collision check.
- [x] `work-plan` supports saving, listing, and starting backlog items without requiring a branch or tracker; `work-build` accepts a backlog item as target, checks branch collisions, creates the branch, moves the file, and builds.
- [x] No file in `rules/`, `skills/`, `migration/`, or `README.md` says an external tracker is required for the backlog.
- [x] `installer/maintain.py` validates cross-skill relative links (`../<skill>/references/...`) and tests confirm `azure-devops-sync` skips `docs/work/_backlog/`.
- [x] Scratch-repo trials verify saving, listing, starting (single file moved), collision detection across branches, and that bugs are never deferred to `_backlog/`.

## What Was Done & Why
- Created a single canonical backlog reference at `skills/work-plan/references/backlog.md` (loaded on demand) and linked `skills/work-build/SKILL.md` to it via `../work-plan/references/backlog.md` to avoid duplicating instructions across skills.
- Extended `installer/maintain.py` (`_check_skill_dir`) to validate cross-skill relative links (`../<skill>/(references|scripts)/...`) while confining resolved paths inside the skills root.
- Updated `rules/agents-rules.md`, `skills/work-plan/SKILL.md`, `skills/work-build/SKILL.md`, `skills/work-build/references/batch-mode.md`, and `README.md` so `docs/work/_backlog/` is the built-in backlog and external trackers are optional.
- Patched backlog move/staging rules after Trial B and `edge-case-claims`/`intent-simplicity` review: required clean-tree check *before* moving, used `git for-each-ref` + `git ls-tree` with `[0-9][0-9]-<slug>.md` filtering for collision checks (avoiding false positives from `_backlog/` or merged history), and explicitly staged the moved-from `docs/work/_backlog/<slug>.md` deletion alongside `docs/work/YYYY-MM-DD-<branch-slug>/`.

## Verification & Review
- **Automated suites:**
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` — 12/12 PASSED (extended `test_discover_and_json_with_overview_and_bug_inference` with both `future-export.md` and digit-prefixed `404-error-page.md` inside `docs/work/_backlog/`).
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v` — 7/7 PASSED (extended `test_maintain_check_passes_and_detects_pin_drift` with broken cross-skill link and path-traversal escape link).
- **Scratch-repo Trial B (offline git repo outside `worklens`, 3/3 PASS):**
  - Saved `docs/work/_backlog/export-csv.md` on `main` (`828a035`) and listed it with zero tracker/network.
  - Started `export-csv` on `feat/export-csv` via `git mv` (`bf60702`): exactly 1 file (`docs/work/2026-12-13-feat-export-csv/01-export-csv.md`) with Request & DoD preserved; `_backlog/export-csv.md` removed.
  - Branch-collision check on `main` detected `feat/shared-item -> docs/work/2026-12-13-feat-shared-item/01-shared-item.md` and HALTed naming `feat/shared-item`.
- **Review lenses (`edge-case-claims`, `verification-gap`, `intent-simplicity`):** Patched missing `_backlog/` deletion staging + clean-tree ordering, tightened collision check to live branch tips, added digit-prefixed `_backlog/404-error-page.md` test case, and added `outside skills root` confinement test case.
- **Tests:** Extended 2 existing tests (`test_discover_and_json_with_overview_and_bug_inference`, `test_maintain_check_passes_and_detects_pin_drift`); added 0 new test methods; removed 0.
