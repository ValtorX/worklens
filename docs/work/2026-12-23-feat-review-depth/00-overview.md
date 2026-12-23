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
