---
id: "01"
type: bug
status: done
created: 2026-12-13
---

# `v0.2.2` Skip Nested `docs/work` Worktree, BMad Content/Routing Fixes & Single Nested-Repo Reference

## Request
- **Asked:** Address five field findings from real-world `v0.2.1` usage and ship as `v0.2.2` (100% project-agnostic):
  1. `worklens-sync` and `doctor` warn about a linked worktree mounted at `<worktree-root>/docs/work` (records-only branch) and advise syncing skills + `AGENTS.md` into it.
  2. `work-migrate-bmad` Step 4 routes every "Not started" item to `docs/work/_backlog/`, splitting remaining stories of an in-progress branch/epic away from their branch folder; `rules/agents-rules.md` and `README.md` (and `work-plan/SKILL.md`) also describe `_backlog/` as holding all unstarted items rather than branchless/waiting items.
  3. `work-migrate-bmad` Step 6.1 verifies that migrated items have destinations, not that acceptance criteria, proof types, thresholds, and accepted exceptions survived intact.
  4. Nested `docs/work/` checkouts commit locally without reporting unpushed commits or missing upstream in closing messages, and need an explicit rule to push only when the user or `AGENTS.md` says to and only to the checkout's configured upstream (never guessing a remote, since a linked worktree shares remotes with a possibly public code repo).
  5. Deduplicate the repeated nested `docs/work/` rules across 5 skill files into one lazy-loaded reference file (`skills/work-plan/references/nested-work-repo.md`), keeping a one-line check and link in each skill to shrink the default instruction footprint.
- **Clarified:**
  - **Item 1 (`installer/install.py` + `rules/agents-rules.md`):** Filter out sibling worktrees whose resolved path matches `<root>/docs/work` of any live worktree of the repo (including `target` itself) inside `find_unsynced_sibling_worktrees()` using `_same_path`. Do **not** filter `list_live_sibling_worktrees()`, because `_sibling_needed_exclude_entries()` must still protect shared `.git/info/exclude` entries if a user already synced `docs/work`. Update the "Git worktrees" rule in `rules/agents-rules.md` to exempt a nested `docs/work/` worktree.
  - **Item 2 (`migration/work-migrate-bmad/SKILL.md`, `rules/agents-rules.md`, `README.md`, `skills/work-plan/SKILL.md`):** Split "Not started" in `work-migrate-bmad` Step 4 into: (a) part of work that already has a branch or dated folder → next `NN-<slug>.md` (`status: planned`) in that folder numbered in build order with any closing/release item last; (b) no branch yet → `docs/work/_backlog/<slug>.md` (`status: open`). Align wording in `rules/agents-rules.md`, `README.md`, and `skills/work-plan/SKILL.md` so dated folders hold planned, active, and completed branch work and `_backlog/` holds work with no branch yet plus waiting items.
  - **Item 3 (`migration/work-migrate-bmad/SKILL.md`):** In Step 4, copy acceptance criteria verbatim; if rewording is unavoidable, preserve proof type (test, measurement, or manual check), threshold, and accepted exceptions. In Step 6.1, before offering `_bmad-output/` retirement, reread each migrated item side-by-side against its source (item, plan, and parent "Done when" / constraints) and fix any discrepancies.
  - **Items 4 & 5 (`skills/work-plan/references/nested-work-repo.md` + 5 skill files):** Extract all nested `docs/work/` rules (detection, branch/detached-HEAD guard, explicit-path commits, outer-vs-nested failure recovery, backlog `git mv`/collision/public-repo checks, plus unpushed-commit/missing-upstream reporting and configured-upstream-only push rule) into `skills/work-plan/references/nested-work-repo.md`, loaded only when `docs/work/` is a nested checkout. Replace inline copies in `work-plan/SKILL.md`, `work-plan/references/backlog.md`, `work-build/SKILL.md`, `work-build/references/batch-mode.md`, and `azure-devops-sync/SKILL.md` with concise one-line checks pointing to it.
  - **Release prep:** Bump `manifest.toml` to `0.2.2`, update `README.md` measured instruction footprint, and run local dogfood self-sync.
- **Out of scope:**
  - Filtering `list_live_sibling_worktrees()` (breaks exclude protection if `docs/work` was already synced).
  - Auto-pushing nested `docs/work/` commits without explicit user or `AGENTS.md` instruction.

## Definition of Done
- [x] Extend `test_linked_worktrees_exclude_guard_and_missing_worklens_reporting` in `installer/tests/test_installer.py` first (Red → Green): add a linked worktree at `<wt_main>/docs/work`, assert neither `worklens-sync` nor `doctor` lists it when run from `wt_main` or from a sibling worktree, while ordinary unsynced worktrees are still listed (and `_sibling_needed_exclude_entries` still protects an already-synced `docs/work`).
- [x] `find_unsynced_sibling_worktrees()` in `installer/install.py` skips any sibling whose root matches `<live-wt-root>/docs/work` (including `target`) via `_same_path`, while `list_live_sibling_worktrees()` remains unfiltered.
- [x] `rules/agents-rules.md` exempts a nested `docs/work/` worktree from `worklens-sync` and states dated folders hold planned, active, and completed branch work while `_backlog/` holds work with no branch yet plus waiting items.
- [x] `migration/work-migrate-bmad/SKILL.md` splits "Not started" into existing-branch/folder (`NN-<slug>.md`, `status: planned`, build order, closing/release item last) vs. no-branch-yet (`_backlog/`), preserves verbatim acceptance criteria / proof types / thresholds / accepted exceptions in Step 4, and requires side-by-side source rereading in Step 6.1 before offering retirement.
- [x] `skills/work-plan/references/nested-work-repo.md` captures all nested `docs/work/` rules including reporting unpushed commits / missing upstream in closing messages and pushing only when instructed by the user or `AGENTS.md` and only to the configured upstream (never guessing a remote); all 5 skill files (`work-plan/SKILL.md`, `work-plan/references/backlog.md`, `work-build/SKILL.md`, `work-build/references/batch-mode.md`, `azure-devops-sync/SKILL.md`) replace repeated inline blocks with a concise check linking to it.
- [x] `manifest.toml` is bumped to `0.2.2`, `README.md` layout text and measured instruction footprint table are updated (verifying default footprint shrinks vs `v0.2.1`), and local dogfood self-sync is clean.
- [x] All three verification commands pass with zero errors:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why
- Extracted `_list_live_worktree_roots()` and `_map_roots_to_siblings()` in `installer/install.py` so `find_unsynced_sibling_worktrees()` filters out any live worktree root mounted at `<live-wt-root>/docs/work` (and `<live-wt-root>/<prefix>/docs/work` in monorepo subdirs) via `_same_path`, while leaving `list_live_sibling_worktrees()` unfiltered so `_sibling_needed_exclude_entries()` continues protecting shared `.git/info/exclude` entries if a user already synced `docs/work`.
- Consolidated all nested `docs/work/` checkout rules into one lazy-loaded reference (`skills/work-plan/references/nested-work-repo.md`) and replaced the five inline copies across `work-plan`, `backlog.md`, `work-build`, `batch-mode.md`, and `azure-devops-sync` with concise one-line checks/links, reducing default instruction footprint across `agents-rules.md` + `work-plan` + `backlog.md` + `work-build` + `batch-mode.md` from ~30.4 KB (`v0.2.1`) to ~27.1 KB (`v0.2.2`).
- Added unpushed-commit / missing-upstream reporting for nested `docs/work/` checkouts and guarded against `remote.pushDefault` / `branch.<name>.pushRemote` leaking private linked-worktree records to a public outer remote by requiring `"@{push}"` to match `"@{upstream}"` (or explicit push to `branch.<name>.remote` + `branch.<name>.merge`).
- Split "Not started" in `migration/work-migrate-bmad/SKILL.md` Step 4 by whether a branch/dated folder already exists, added verbatim acceptance-criteria preservation (proof type, threshold, accepted exceptions) in Step 4 and side-by-side source rereading in Step 6.1, aligned `_backlog/` vs. branch-folder wording across `rules/agents-rules.md`, `README.md`, and `skills/work-plan/SKILL.md`, bumped `manifest.toml` to `0.2.2`, and re-synced local `.agents/` and `AGENTS.md`.

## Verification & Review
- **Red → Green (bug fix):** Extended `test_linked_worktrees_exclude_guard_and_missing_worklens_reporting` in `installer/tests/test_installer.py` with a linked worktree at `<wt_main>/docs/work`, ran it before the fix to observe Red (`AssertionError: ...\wt-main\docs\work unexpectedly found in ...`), applied the fix in `installer/install.py`, and observed Green.
- **Tests extended / added / removed:** Extended 1 existing high-level test (`test_linked_worktrees_exclude_guard_and_missing_worklens_reporting` — covers sync and `doctor` from both `wt_main` and sibling `wt_a`, plus unfiltered `list_live_sibling_worktrees` check); 0 new tests added; 0 tests removed; 0 older bugs found.
- **`work-review` (2 passes, 0 dropped noise, 0 `decision_needed`, mutation-guard digests matched on both passes):**
  - Pass 1 patched 5 verified findings: double-quoted `"@{upstream}"` / `"@{upstream}..HEAD"` in `nested-work-repo.md` so PowerShell does not parse `@{...}` as a hashtable; restored `when tracked` guard on `git -C docs/work mv` in `nested-work-repo.md` so freshly saved untracked backlog items move safely; updated preflight/backlog commit guards so git-ignored nested `docs/work/` checkouts are not skipped; extracted `_map_roots_to_siblings()` in `installer/install.py` to remove the duplicated mapping loop.
  - Pass 2 patched 2 verified findings: added `"@{push}"` vs. `"@{upstream}"` verification in `nested-work-repo.md` so `remote.pushDefault` on a linked worktree cannot redirect a push to a public outer remote; changed `tracked` to `not git-ignored` in `work-build/SKILL.md` and `batch-mode.md` so a repository's first uncommitted `docs/work/` record is always committed.
- **Post-patch verification commands (with `PYTHONDONTWRITEBYTECODE=1`):**
  - `uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .` → synced `v0.2.2` cleanly
  - `uv run --no-project --python 3.12 installer\maintain.py check` → PASSED (`v0.2.2`, 4 managed skills, migration helper `work-migrate-bmad`)
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v` → 8/8 OK
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` → 12/12 OK
