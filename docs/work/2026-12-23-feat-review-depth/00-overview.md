# Review Depth and Merge Approval

## Request
- **Why:** Let reviews go deeper when the target is broad, and let one approval carry finished work through to a merged, cleaned-up branch.
- **Out of scope for all items:** replicating BMad, adding config files or scripts, and the version bump or release.
- **Shared constraint:** Keep `worklens` lean. State the outcome each rule needs and leave the method to the agent.

## Slices
1. [01-review-depth.md](01-review-depth.md): `standard` and `extensive` review depth, plus five review safeguards.
2. [02-merge-approval.md](02-merge-approval.md): one approval to open a PR or merge covers push, PR, merge and branch cleanup.
3. [03-offline-locked-worktrees.md](03-offline-locked-worktrees.md): installer fix, added while the first two were being built.

Base commit: 83b1db67a47d8d744f423c533b4e1b39dea7837c

## Whole-Branch Review
- **Status:** `status: complete`
- **Scope:** `83b1db67a47d8d744f423c533b4e1b39dea7837c..HEAD` at `extensive` depth, covering all three slices as one combined diff.
- **Review state:** one pass with all four lenses (`correctness-adversarial` split three ways), then one final sweep, which completed. No unapplied findings and no missing coverage.
- **Fixed after pass 1:** the installer lists worktrees once instead of twice; a PR-only grant never counts as merge approval; a halted branch review resumes at the right step; a failed nested `docs/work/` commit is recorded as halted; a resumed review reuses its kept worktree; a fix cannot change the rules its own review runs under; lenses no longer assume a diff exists.
- **Fixed after the final sweep:** the sweep waits until pass-1 coverage is complete; one rule decides whether a sweep completed; a test step that could not fail now can; one README footprint row.
- **Older bugs fixed:**
  - Shared ignore entries of an offline locked worktree were dropped. Covered by `test_linked_worktrees_exclude_guard_and_missing_worklens_reporting` and `test_post_pull_bmad_cleanup`.
  - `update-all` installed into an empty registered folder, such as one left by an unmounted drive. Covered by `test_doctor_update_all_and_uninstall`, which fails without the fix.
- **Tests:** extended the three tests above. None added or removed.
- **Dropped noise:** 4 findings.
- **Post-patch checks:** `maintain.py check` passed, installer tests 9/9, Azure DevOps tests 12/12, `git diff --check` clean.
- **Unsettled:**
  - A locked encrypted drive may raise an unusual `OSError` and stop the installer. Settle by running it against a locked BitLocker volume.
  - With OS long paths disabled, a live locked worktree whose root path is about 255 characters could be judged offline, which keeps an extra ignore entry. Settle by testing on such a machine.
