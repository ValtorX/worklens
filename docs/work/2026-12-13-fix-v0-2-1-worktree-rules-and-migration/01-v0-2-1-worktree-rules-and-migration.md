---
id: "01"
type: bug
status: planned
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
- [ ] `installer/install.py` escapes `%%USERPROFILE%%` in `--no-shim` help text, and a test verifies `worklens-sync --help` (via `build_parser().format_help()` / CLI invocation) exits cleanly without `ValueError` and renders `%USERPROFILE%`.
- [ ] Uninstalling `worklens` from one linked worktree (or switching one worktree to `--mode committed`) preserves the shared `.git/info/exclude` entries still needed by live sibling local-mode worktrees, removes the exclude block once no sibling needs it, and is covered by high-level multi-worktree test(s) in `installer/tests/test_installer.py`.
- [ ] `cmd_install` and `cmd_doctor` detect and list live linked worktrees missing `worklens` (with `worklens-sync <path>`), with `cmd_doctor` treating unsynced sibling worktrees as a warning (`exit 0`), covered by high-level test(s) in `installer/tests/test_installer.py`.
- [ ] `rules/agents-rules.md` includes the concise project-rule precedence clause and updated worktree rule (running `worklens-sync` in new worktrees when `worklens` isn't tracked there), without pushing always-on footprint up materially.
- [ ] `skills/work-plan/SKILL.md`, `skills/work-plan/references/backlog.md`, `skills/work-build/SKILL.md`, `skills/work-build/references/batch-mode.md`, and `skills/azure-devops-sync/SKILL.md` support nested Git `docs/work/` checkouts (commit on `docs/work/`'s current branch via explicit paths, halt if detached HEAD, owning-repo `git mv`/collision/public-repo checks) and defer commit subject templates to project conventions when specified.
- [ ] `migration/work-migrate-bmad/SKILL.md` proactively offers `_bmad-output/` archive/retirement as the default final step before helper self-removal, with tracked / nested-git / untracked recoverability guardrails, fact copy, `git show <commit>:<path>` link rewriting, and explicit user confirmation before deletion.
- [ ] `manifest.toml` is bumped to `0.2.1`, `README.md` (including measured instruction footprint if changed) is updated, and local dogfood self-sync (`installer/install.py --template-root . --mode local --local-rules none --non-interactive --no-shim .`) is clean.
- [ ] All three verification commands pass with zero errors:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why

## Verification & Review
