---
id: "03"
type: bug
status: done
created: 2026-12-23
---

# Keep Ignore Entries of Offline Locked Worktrees

## Request
- **Asked:** Fix the offline locked worktree bug in the installer. It was found while replaying an older review.
- **Clarified:**
  - **Bug:** linked worktrees share one `.git/info/exclude`. The installer skipped every worktree whose folder is missing, even one Git reports as locked, for example on an unplugged drive. Syncing or uninstalling another worktree could then remove ignore entries the offline one still needs, so its `worklens` files would show up as untracked when it returns.
  - **Expected:** a locked worktree that is offline cannot be inspected, so the shared entries that exist are kept and none are added. Entries its registry record shows it does not need can still go. A missing worktree that is not locked still counts as deleted.
  - The shared BMad ignore block has the same bug and gets the same protection.
- **Out of scope:** Git versions too old to report locked worktrees in `git worktree list --porcelain`.

## Definition of Done
- [x] Syncing or uninstalling another worktree keeps the `worklens` and BMad ignore entries of an offline locked worktree, and normal cleanup applies again once it is back.
- [x] Sync and `doctor` never suggest syncing a folder that is offline.
- [x] A missing worktree that is not locked keeps nothing.
- [x] Existing high-level tests are extended to cover this, failing before the fix and passing after it.
- [x] All three verification commands pass:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why
- The installer now recognizes locked worktrees whose files are unavailable, including an unmounted drive that leaves an empty folder behind. Other worktrees keep the shared `worklens` entries that already exist for them, and nothing new is added.
- Registry records still narrow this: an offline worktree in committed mode keeps nothing, and one synced with `--local-rules none` does not hold on to `AGENTS.md`.
- The shared BMad ignore block stays while any locked worktree is offline.
- Keeping what is there is safer than guessing. A leftover ignore entry is harmless, while a missing one lets local files be committed by accident. An offline locked worktree that never used `worklens` can therefore also keep entries in place until it returns or is unlocked. Uninstall names it.

## Verification & Review
- **Checks:** `maintain.py check` passed, installer tests 9/9, `azure-devops-sync` tests 12/12, `git diff --check` clean, self-sync run.
- **Tests extended:** `test_linked_worktrees_exclude_guard_and_missing_worklens_reporting` (`worklens` entries) and `test_post_pull_bmad_cleanup` (BMad block). Both failed against the old installer and pass now. None added or removed.
- **Review:** 2 passes at `standard` plus `risk-and-compat`. Pass 1 replaced a registry-based first version, which could add entries that were never there, and closed three test gaps. Pass 2 led to 4 small fixes. Dropped: support for old Git versions, a hint to commit the temporary migration helper, and a drive reconnecting between two Git calls.
- **Unsettled:** an unusual drive error, such as from a locked encrypted drive, may stop the installer instead of counting as offline. Running it with such a drive attached would settle it.
