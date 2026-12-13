---
id: "01"
type: bug
status: done
created: 2026-12-13
---

# `v0.2.1` Worktree Safety, Nested `docs/work/`, Rule Precedence & BMad Cleanup

## Request
- **Asked:** Address six field findings from real-world `worklens` `0.2.0` usage and ship as `v0.2.1` (keeping everything 100% project-agnostic):
  1. Fix `worklens-sync --help` crash caused by unescaped `%USERPROFILE%` in `--no-shim` help text (`installer/install.py`).
  2. Prevent uninstalling from one git worktree (in local mode) from wiping the shared `.git/info/exclude` block needed by sibling worktrees.
  3. Support private `docs/work/` directories that are ignored by the outer repository but are their own Git checkout.
  4. Detect/report linked git worktrees missing `worklens` and update the shared worktree rule so newly created worktrees get synced.
  5. Add an explicit rule-precedence clause so stricter or more specific project rules win over `worklens` defaults.
  6. Add a final `_bmad-output/` archive/cleanup step to `migration/work-migrate-bmad/SKILL.md`.
- **Clarified:**
  - **All 6 items in `v0.2.1`:** Include all six items plus `manifest.toml` `0.2.1` version bump, `README.md` updates, and local dogfood self-sync in one work item.
  - **Shared `.git/info/exclude` guard (item 2):** Apply sibling-worktree protection in both `cmd_uninstall` and `cmd_install --mode committed`. Inspect live sibling worktrees via `git worktree list --porcelain` (mapped to the same repo-relative prefix, checking both registry entries and untracked worklens-managed files on disk) and retain the union of exclude entries still needed by any remaining sibling; remove the block only when no sibling worktree needs it.
  - **Nested `docs/work/` Git checkout (item 3):** When `docs/work/` is ignored by the outer repo (`git check-ignore -q docs/work`), check whether `docs/work/` belongs to a separate Git work tree (`git -C docs/work rev-parse --show-toplevel` differs from outer repo root). If so, commit work records inside `docs/work/` on whatever branch `docs/work/` is currently on (never creating/switching branches in `docs/work/`; halt only if `docs/work/` is on a detached HEAD), keeping code commits in the outer repo and work-record commits in `docs/work/` via explicit paths (never `git add -f` in the outer repo). Run `git mv`, branch-collision checks, and public-repo warnings against the repo that owns `docs/work/`, and suppress local-only / no-git-history warnings when `docs/work/` is its own Git repo. Update `work-plan`, `work-plan/references/backlog.md`, `work-build`, `work-build/references/batch-mode.md`, and `azure-devops-sync`.
  - **Linked worktrees missing `worklens` (item 4):** Report live linked worktrees missing managed skills (or missing the `AGENTS.md` worklens block when applicable) with the exact `worklens-sync <path>` command in both `cmd_install` (note) and `cmd_doctor` (**warning, exit 0** — do not fail `doctor` exit code for unsynced sibling worktrees). Update `rules/agents-rules.md` worktree guidance to run `worklens-sync` in new worktrees when `worklens` is not tracked there.
  - **Rule precedence (item 5):** Add a concise precedence rule in `rules/agents-rules.md` stating that project-specific rules in `AGENTS.md` outside the managed block win whenever they are stricter or more specific (e.g., commit message conventions, branch/push restrictions, test policies), without weakening core safety invariants (secrets, destructive git, no AI attribution). Ensure commit subject templates in `work-plan`, `work-build`, `backlog.md`, and `batch-mode.md` explicitly defer to project commit conventions when specified.
  - **`_bmad-output/` retirement in `work-migrate-bmad` (item 6):** `installer/install.py` continues to **strictly never** touch or delete `_bmad-output/`. In `migration/work-migrate-bmad/SKILL.md`, proactively offer `_bmad-output/` retirement as the default final step before self-removing the helper (requiring explicit user confirmation before any deletion), with recoverability guardrails:
    - Tracked in main repo: create an archive tag (e.g. `archive/bmad-output`) at the pre-removal commit.
    - Nested Git repo (`_bmad-output/.git`): verify clean state and archive tag pushed to its remote (or refuse deletion).
    - Untracked / git-ignored (not in Git history): refuse `git show` rewriting and require an external backup/archive before any deletion.
    - Copy any still-needed facts into migrated `docs/work/` records, rewrite `_bmad-output/<path>` links to `git show <commit>:<path>` (or `<repo>@<commit>:<path>` for a nested archive repo), verify zero broken links, then remove `_bmad-output/` only after explicit user confirmation.
- **Out of scope:**
  - Automatically modifying or syncing sibling worktrees during `worklens-sync` (always report, never silently mutate another worktree).
  - Ever deleting or modifying `_bmad-output/` from `installer/install.py`.
  - Creating parallel feature branches inside a nested `docs/work/` Git checkout.

## Definition of Done
- [x] `installer/install.py` escapes `%%USERPROFILE%%` in `--no-shim` help text, and a test verifies `worklens-sync --help` (via `build_parser().format_help()` / CLI invocation) exits cleanly without `ValueError` and renders `%USERPROFILE%`.
- [x] Uninstalling `worklens` from one linked worktree (or switching one worktree to `--mode committed`) preserves the shared `.git/info/exclude` entries still needed by live sibling local-mode worktrees, removes the exclude block once no sibling needs it, and is covered by high-level multi-worktree test(s) in `installer/tests/test_installer.py`.
- [x] `cmd_install` and `cmd_doctor` detect and list live linked worktrees missing `worklens` (with `worklens-sync <path>`), with `cmd_doctor` treating unsynced sibling worktrees as a warning (`exit 0`), covered by high-level test(s) in `installer/tests/test_installer.py`.
- [x] `rules/agents-rules.md` includes the concise project-rule precedence clause and updated worktree rule (running `worklens-sync` in new worktrees when `worklens` isn't tracked there), without pushing always-on footprint up materially.
- [x] `skills/work-plan/SKILL.md`, `skills/work-plan/references/backlog.md`, `skills/work-build/SKILL.md`, `skills/work-build/references/batch-mode.md`, and `skills/azure-devops-sync/SKILL.md` support nested Git `docs/work/` checkouts (commit on `docs/work/`'s current branch via explicit paths, halt if detached HEAD, owning-repo `git mv`/collision/public-repo checks) and defer commit subject templates to project conventions when specified.
- [x] `migration/work-migrate-bmad/SKILL.md` proactively offers `_bmad-output/` archive/retirement as the default final step before helper self-removal, with tracked / nested-git / untracked recoverability guardrails, fact copy, `git show <commit>:<path>` link rewriting, and explicit user confirmation before deletion.
- [x] `manifest.toml` is bumped to `0.2.1`, `README.md` (including measured instruction footprint if changed) is updated, and local dogfood self-sync (`installer/install.py --template-root . --mode local --local-rules none --non-interactive --no-shim .`) is clean.
- [x] All three verification commands pass with zero errors:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why
- Escaped `%%USERPROFILE%%` in `installer/install.py` `--no-shim` help text so warm-cache `worklens-sync --help` no longer crashes inside `argparse` `%` formatting.
- Added live sibling-worktree inspection (`git worktree list --porcelain -z` with `--porcelain` fallback, skipping bare/prunable/non-existent entries and mapping to the same repo-relative prefix) so `cmd_install` (`local` and `committed`) and `cmd_uninstall` retain the canonical union of shared `.git/info/exclude` entries needed by remaining local-mode siblings (via registry entries and, when an exclude block already exists, untracked worklens-managed files on disk), never creating a new exclude block in committed-only repos, and removing the block once no sibling needs it.
- Added sibling worktree sync checks in `cmd_install` (note) and `cmd_doctor` (warnings, exit `0`) reporting missing managed skills or missing expected `AGENTS.md` worklens blocks with shell-safe `worklens-sync <path>` commands.
- Fixed a pre-existing mode-inference interaction in `resolve_install_mode`: tracked managed skills now take precedence over a shared `.git/info/exclude` block so committed-mode worktrees are not misclassified as `local` when a sibling worktree retains `.git/info/exclude` (while tracked-`AGENTS.md`-only repos with local excludes still infer `local`).
- Updated `rules/agents-rules.md` with concise project-rule precedence and new-worktree sync guidance (always-on footprint grew by only 1 line / 349 bytes to 2,287 bytes, ~572 tokens).
- Updated `work-plan`, `work-plan/references/backlog.md`, `work-build`, `work-build/references/batch-mode.md`, and `azure-devops-sync` to detect git-ignored nested `docs/work/` Git checkouts, commit work records on `docs/work/`'s current branch via explicit paths (halting on detached HEAD), route `git mv`/collision/public-repo checks to the owning repo, suppress local-only warnings for nested Git checkouts, and defer commit message templates to `AGENTS.md` when specified.
- Updated `migration/work-migrate-bmad/SKILL.md` to proactively offer guarded `_bmad-output/` retirement as the default final step before helper self-removal (covering main-repo tracked, nested Git repo / linked worktree / submodule, and untracked/git-ignored storage, with `git show <commit>:_bmad-output/<path>` / `<repo>@<commit>:<path>` link rewriting and explicit confirmation).
- Bumped `manifest.toml` to `0.2.1`, updated `README.md` with re-measured `v0.2.1` instruction footprint, and ran local dogfood self-sync (`--mode local --local-rules agents` so the tracked `AGENTS.md` managed block updates cleanly to `v0.2.1` instead of being stripped).

## Verification & Review
- **Red → Green (bugs):** Added `--help` and multi-worktree tests before editing `installer/install.py`; observed Red (`ValueError: unsupported format character 'U' (0x55)` in `test_doctor_update_all_and_uninstall` and missing sibling output in `test_linked_worktrees_exclude_guard_and_missing_worklens_reporting`), then Green after implementation.
- **Automated suites (post-patch):**
  - `uv run --no-project --python 3.12 installer\maintain.py check` — PASSED (`v0.2.1`, 4 managed skills, `work-migrate-bmad`)
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v` — 8/8 PASSED
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` — 12/12 PASSED
- **Tests changed:**
  - Extended `test_doctor_update_all_and_uninstall` (cross-platform `wl_install.main(["--help"])` rendering check) and `test_bootstrapper_cmd_help_release_tag_ref_and_pgit_guard` (warm-cache `worklens-sync.cmd --help` fast-path).
  - Added 1 new high-level test (`test_linked_worktrees_exclude_guard_and_missing_worklens_reporting`) — reason: no existing test sets up real linked git worktrees with prunable/monorepo/committed-only scenarios.
  - Removed 0 redundant tests.
- **Review (`work-review`, 2 passes with `edge-case-claims`, `verification-gap`, `intent-simplicity`; mutation guard verified on both passes):**
  - Pass 1 patched 8 verified findings: gated committed-mode/uninstall exclude retention on existing worklens exclude block (preventing spurious exclude creation in committed-only repos), hardened `has_worklens_agents_block` and sibling scans against non-UTF-8/unreadable files and symlinks/junctions, fixed partial-checkpoint `sib_reg` and `cmd_doctor` `expect_agents` handling, quoted shell metacharacters in `_format_sync_cmd`, corrected `git show <commit>:_bmad-output/<path>` in `work-migrate-bmad`, deduplicated `_sibling_needed_exclude_entries`, and removed redundant direct `format_help()` call in tests.
  - Pass 2 patched 6 verified findings: fixed pre-existing `resolve_install_mode` tracked-skills vs. shared-exclude precedence bug (kept in main commit because it shares `installer/install.py` and the multi-worktree test with the exclude-guard changes; covered by Step 7 of `test_linked_worktrees_exclude_guard_and_missing_worklens_reporting`), added `shlex.quote` (POSIX) and `=` quoting (Windows) in `_format_sync_cmd`, made `wt_b` command assertions temp-path-safe, added linked worktree (`git worktree remove`) and submodule (`git submodule deinit` + `git rm`) handling in `work-migrate-bmad`, and extended the multi-worktree test for unregistered `AGENTS.md` disk fallback and `cmd_install --mode committed` exclude narrowing/clearing.
  - PR #6 CodeRabbit review patched 12 verified findings: ordered nested `docs/work/` Git-toplevel detection ahead of `git check-ignore` across all skills; fixed `backlog.md` collision path matching relative to `<work-rel-prefix>` (`.` for nested root); updated `sync_work_to_ado.py` post-sync commit note for nested `docs/work/`; added scoped `git add -f -- <paths>` hint when committed-mode switch retains sibling excludes hiding untracked managed files; used PowerShell single-quoted literals for `$`/backtick paths on Windows in `_format_sync_cmd`; fixed POSIX `wt_a` quoting assertions in `test_installer.py`; aligned `work-migrate-bmad` Step 3 backfill to read-only `--dry-run --json`, added ignored-file backup check before worktree/nested removal, required pushing main-repo archive tag when remote exists, identified outer repo for `git show` and remote URL + retrieval command for nested archives, and added explicit per-owning-repo final commit step.
  - Dropped 0 findings; 0 `decision_needed` items remaining.
