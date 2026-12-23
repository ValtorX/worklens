---
id: "02"
type: feature
status: planned
created: 2026-12-23
---

# Let One Approval Cover the Whole Merge

## Request
- **Asked:** When the user asks to merge, or to proceed with a PR, that implies permission to push, open the PR, merge once green, and then clean up the local and remote branches. All of this should happen when approval to merge or open a PR is given.
- **Clarified:**
  - This replaces the current rule that permission to open a PR is not permission to merge it.
  - **Sequence:** push the branch, open the PR (or use the existing one), wait for green, merge using the repo's usual method, switch to the updated target branch, then delete the local and remote feature branches.
  - **Green:** all checks passed, no conflicts, and no unresolved review comments or requested changes. When the repo has no checks, passing local verification counts.
  - **Fixes along the way:** the approval still holds when the agent fixes a failed check or review comment within the original request. Stop when a fix needs a contract or scope decision, or when the PR cannot get to green.
  - **Limits the user states win:** "open a draft PR" or "open it but don't merge" stops there.
  - **No bypassing:** never override branch protection, force-push or skip required approvals.
  - **Safe cleanup:** delete branches only once the merge is confirmed and nothing on them is unmerged.
  - **What counts as approval:** finishing a build or asking for a review does not. The agent still asks before starting this process.
  - **Batches:** the upfront question becomes one choice covering PRs and merges instead of two. Approval still covers only the agreed batch and ends with it. Corrective PRs after a merge need fresh approval, which again covers the whole sequence.
  - **Accepted consequence:** in repos that publish or deploy on merge, approving a PR now leads to that too unless the user says not to merge.
- **Out of scope:** changing repository settings, auto-merge configuration, release tagging, and `azure-devops-sync` states.

## Definition of Done
- [ ] `rules/agents-rules.md`, both rule sections in `AGENTS.md`, `skills/work-build/SKILL.md`, `skills/work-build/references/batch-mode.md` and `README.md` state this consistently, with no trace of the old rule or of separate PR and merge permissions.
- [ ] `rules/agents-rules.md` is no larger than its current 3,358 LF-normalized bytes.
- [ ] Walkthroughs of the final instructions, recorded in `Verification & Review`, reach the agreed outcome for: a normal merge, a failed check, a review comment needing a decision, "don't merge", a declined batch approval, and unmerged local commits at cleanup.
- [ ] The measured footprint table in `README.md` matches the result, and the local dogfood self-sync is run.
- [ ] All three verification commands pass:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why

## Verification & Review
