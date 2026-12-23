---
id: "02"
type: feature
status: done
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
- [x] `rules/agents-rules.md`, both rule sections in `AGENTS.md`, `skills/work-build/SKILL.md`, `skills/work-build/references/batch-mode.md` and `README.md` state this consistently, with no trace of the old rule or of separate PR and merge permissions.
- [x] `rules/agents-rules.md` is no larger than its current 3,358 LF-normalized bytes.
- [x] Walkthroughs of the final instructions, recorded in `Verification & Review`, reach the agreed outcome for: a normal merge, a failed check, a review comment needing a decision, "don't merge", a declined batch approval, and unmerged local commits at cleanup.
- [x] The measured footprint table in `README.md` matches the result, and the local dogfood self-sync is run.
- [x] All three verification commands pass:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why
- One approval to open or merge a PR now covers push, PR, fixes until green, merge, the switch to the updated target and branch cleanup. The user can still limit it. When asking, the agent says what a yes covers, including anything the merge would publish or deploy.
- `rules/agents-rules.md` holds the rule, because every agent loads it. The detailed steps are in a new `work-build/references/pull-request.md`, loaded only once a PR is approved, so ordinary builds stay small.
- Only the exact commit judged green is merged. An empty check list right after a push does not count as "no checks".
- Squash and rebase merges make commits look unmerged, so cleanup compares branch tips with the PR's last commit. Both branches stay if either has unmerged work, the working tree is not clean, or the agent cannot leave the branch.
- Batches ask one question for the whole sequence. A batch interrupted between merge and cleanup stays active and can finish from the target branch.
- Several unrelated rules in `rules/agents-rules.md` were shortened to make room, without changing their meaning.

## Verification & Review
- **Checks:** `maintain.py check` passed, installer tests 9/9, `azure-devops-sync` tests 12/12, `git diff --check` clean, self-sync run. `rules/agents-rules.md` is 3,358 bytes. The managed block in `AGENTS.md` matches it exactly.
- **Walkthroughs of the final text** (read through, not run on a real PR):
  - **Normal merge:** push, PR, wait for green, merge, switch to the updated target, compare tips, delete both branches.
  - **Failed check:** fix within the request, verify, push, wait again, then merge under the same approval. If it cannot be fixed, report it and leave the PR open.
  - **Review comment needing a decision:** ask the user and leave the PR open. Continue under the same approval once answered.
  - **"Open it but don't merge":** stop once the PR is open.
  - **Declined batch approval:** local work finishes, and the PR and merge are listed as pending without asking again.
  - **Unmerged local commits at cleanup:** the merge stands, both branches stay, and the commits are reported.
- **Review:** 2 passes at `standard` plus `risk-and-compat`. Pass 1 led to 16 fixes and pass 2 to 5. Dropped: asking again when the user requested the PR up front (against this request), exact delete commands, a retry limit, a note for approvals saved under the old rule, and announcing when a draft PR is marked ready.
- **Tests:** none added or removed. The change is instructions only.
