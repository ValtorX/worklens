---
name: work-build
description: Build, verify, review, patch, and commit a work item in one shot. Use when given a change request, a work item number (e.g. 2 or 02), a branch/folder name, a docs/work/ file path, or a docs/work/_backlog/ item. Batches resolve reversible choices and report them at completion.
---

# Work Build

Deliver a work item end-to-end in one shot: prepare, implement, verify, run `work-review`, auto-patch safe findings, finalize the work record, and commit locally on the feature branch.

## Step 1: Prepare, Branch & Resume

1. Read `AGENTS.md` (when present). If the repo contains `*.sln` or `*.csproj`, read `{skill-root}/references/dotnet.md`.
2. Resolve the target (raw prompt, `docs/work/_backlog/<slug>.md` item, item number/range, branch/folder name, or explicit `.md` path):
   - **Backlog item (`docs/work/_backlog/<slug>.md`):** Read [../work-plan/references/backlog.md](../work-plan/references/backlog.md), verify no unrelated dirty files exist (allowing the selected `docs/work/_backlog/<slug>.md` itself if freshly saved) and no other local/remote branch holds `<slug>` (HALT and name the branch if taken), follow `backlog.md` to cut/select the feature branch and move (`git mv` when tracked, never copy) the file to `docs/work/YYYY-MM-DD-<branch-slug>/NN-<slug>.md` with `id` and `status: planned`, and continue. Do not list remaining `_backlog/` items unless asked.
   - **Detached HEAD** with no explicit `docs/work/<folder>` path: HALT and ask the user to check out a branch or provide the path.
   - **Protected branch (`main`, `master`, `develop`)** with a new prompt: require a clean working tree (HALT if dirty), derive a short branch (`feat/<slug>` or `fix/<slug>`; append `-2` only if the local/remote branch or today's exact folder exists), run `git checkout -b <branch>`, and create `docs/work/YYYY-MM-DD-<branch-slug>/01-<slug>.md` (flattening `/` and Windows-unsafe chars to `-`, 48-char cap on `<branch-slug>` and `<slug>`).
   - **Existing feature branch:** Match the newest `docs/work/YYYY-MM-DD-<branch-slug>/` folder (ask if unclear; create today's folder for a raw prompt if none exists). Load `00-overview.md` if present.
   - **Batch routing:** Before filtering items, check `git rev-parse --git-path worklens/batches/<dated-folder>.md` (folder name only) for local state. Resume a matching active batch via [references/batch-mode.md](references/batch-mode.md) even with one or zero items left. For a matching completed batch, route resume or report requests to report-only recovery under Closing in the same reference. Route explicit revision requests to its revision instructions. Otherwise, if `{skill-root}/references/batch-mode.md` exists and multiple items are targeted, follow it. Otherwise select the `blocked` item first or else the first `planned` item, finish and commit it, then stop and list remaining pending items.
3. **Resume vs. clean-tree check:**
   - First search changed code for a leftover `WORKLENS-BREAK-CHECK` marker. If found, follow `## Leftover break` in [references/test-removal.md](references/test-removal.md) before anything else.
   - If `docs/work/` exists and `git -C docs/work rev-parse --show-toplevel` differs from the outer repo root (checked independently of `git check-ignore`), read [../work-plan/references/nested-work-repo.md](../work-plan/references/nested-work-repo.md) and follow it for clean-tree checks, commits, failure recovery, and unpushed-commit reporting.
   - If the selected item has `status: blocked`: read `## Blocked` (step, pass, question/decision, unapplied findings, and any recorded pass-1 patched lenses/files), fold only publishable requirement clarifications from the user's answer (never operational permissions or sensitive details) into `Request` (`Clarified:`), move its older-bug and test lists to `## Verification & Review`, delete `## Blocked`, keep its dirty files in place, and resume at the recorded step (merging any decision-resolution or intervening edits into the restored pass-1 scope and recomputing pass-2 lens triggers, or falling back to a full review if recorded scope is absent or intervening edits cannot be reliably identified).
   - If zero non-`done` slices remain in this dated branch folder, ≥ 2 `status: done` slices exist, and `00-overview.md` (or the final slice's `## Verification & Review`) holds an uncommitted `## Whole-Branch Review` halt note (from failed post-patch verification), load [references/batch-mode.md](references/batch-mode.md) and resume at `## Whole-Branch Integration Review` Steps 2–4 keeping the uncommitted whole-branch edits in place.
   - If non-`blocked` and unexpected dirty files exist outside this work folder (excluding an intentional `docs/work/_backlog/<slug>.md` move deletion just performed in step 2): HALT and ask the user (commit, stash, or abort). If *pre-existing* planned files inside this work folder (e.g., left uncommitted by `work-plan`) or a just-moved tracked backlog item are uncommitted and `docs/work/` is not git-ignored (or is nested), stage only that folder (plus any moved-from `docs/work/_backlog/<slug>.md` deletion) by explicit path in the owning repo and commit them first (`docs: plan <branch-slug>`, or project commit conventions in `AGENTS.md` when specified). For a raw prompt that just created a single new work file, keep it uncommitted so Step 5 commits it with the implementation. When starting the first slice in a multi-slice branch folder (≥ 2 `NN-*.md` items, zero `status: done` yet), capture `git rev-parse HEAD` (after any `docs: plan` commit) and persist `Base commit: <sha>` in `00-overview.md` (if present) or this slice's `## Verification & Review` at Step 4.
4. Inspect the codebase before asking anything. **HALT only** on genuine behavioral ambiguity, contradiction, or missing prerequisite — never add an "approve plan?" checkpoint. Before halting, set `status: blocked` and write `## Blocked` (`Step`, `Open question / decision`, `Unapplied findings`).

## Step 2: Implement & Verify

- For batch workers, follow the coordinator’s batch decision instructions over the ambiguity and `decision_needed` stops below. Implement against `Request` and `Definition of Done`. If you encounter a verified pre-existing bug in code you work through, fix it in the same work (or set `status: blocked` + `## Blocked` and HALT for `decision_needed` if the fix changes a public API, wire contract, schema, auth, or restricted file) rather than deferring it — without auditing unrelated parts of the repo.
- **Minimal high-level test order (every change, bugs included):**
  1. Find the high-level test that already runs this path.
  2. If it would already fail without the change, add nothing.
  3. Otherwise extend it (a step, data row, or assertion).
  4. Add one new high-level test **only** if no existing test can reasonably be extended.
  - Measure coverage against `Definition of Done` (each item covered by a test or runnable command; one test may cover several items), any fixed bug, and any new high-risk safety/guardrail branch added in the change. Reserve unit tests strictly for logic a high-level test cannot reasonably reach (e.g., pure, complex algorithms).
  - Run the real entry point and wiring, faking only external boundaries. Unit tests need no database, network, or sign-in. Name tests for behavior, not tickets, and place new test files per the project's existing layout (mirroring the source path when there is none).
- **Extend-first Red → Green for bugs:** For `type: bug` or any older bug fixed during work, extend the existing high-level test first (or add one only if none fits), run it to observe Red, then apply the fix, observe Green, and record that.
- **Coverage moves up (touched code only, unless the project opts out in `AGENTS.md`):** When code you change has passing lower-level tests, move the assertions only they make into a high-level test, then delete them; also delete tests that prove nothing. Keep a small test when no high-level test can reasonably reach what it checks. Before deleting any test, read [references/test-removal.md](references/test-removal.md) and follow it, including its break check for safety tests. Never delete, skip, or weaken a failing test to get a pass.
- **Performance / optimization baseline:** When the request is a performance optimization (or DoD names a measurable metric), capture the "before" baseline measurement *before* editing code and re-measure after implementation.
- Track any older bugs fixed and tests extended, added (with 1-line reason), or removed (with covering high-level test plus break-check result when required, or the 1-line reason `test-removal.md` accepts). Include these lists in every `## Blocked` section. Run all applicable verification checks until green, and leave `What Was Done & Why` unwritten until Step 4 so review lenses never see author prose.

## Step 3: Auto-Run `work-review`

- Invoke `work-review` on the uncommitted code diff (excluding `docs/work/`), passing `Request`, `Definition of Done`, `Out of scope`, `{fixed_older_bugs}`, and `{removed_tests}` inline — no confirmation pause.
- Apply all safe verified `patch` findings (including verified older bugs) and re-run verification checks **before** halting on any `decision_needed` finding.
- Cap automatic review-fix loops at **2 passes**; pass 2 runs `work-review`'s scoped pass-2 re-check on the updated diff (passing updated `{fixed_older_bugs}`, `{removed_tests}`, and the pass-1 patched lenses/files inline). After pass-2 patches, re-run verification checks: if green and no unresolved verified bugs or serious findings remain, continue to Step 4; otherwise set `status: blocked` + `## Blocked` (`Step: review pass 2`, open issues, unapplied findings) and HALT.
- On any `decision_needed` finding, set `status: blocked` + `## Blocked` (step, pass, concise options, unapplied findings, and pass-1 patched lenses/files when pass-1 patches were applied) and HALT.

## Step 4: Finalize Work Record

Update the work file:
- Fill in `## What Was Done & Why` with short bullets covering key decisions, tradeoffs, and surprises — do not restate `Request` or narrate every modified symbol.
- Fill in `## Verification & Review` (exact commands + post-patch pass counts, before → after metrics when applicable, tests extended/added with 1-line reason per new test, tests removed with covering high-level test and break-check result or 1-line reason, patched findings, and each older bug fixed with its covering test and whether it stayed in the main commit).
- Check off completed `Definition of Done` items and set `status: done`.

## Step 5: Commit

- Repeat the Step 1 search for a leftover `WORKLENS-BREAK-CHECK` marker; never commit one.
- Refuse to commit or push code changes directly to `main`, `master`, or `develop`; never force-push.
- Stage only this item's files by explicit path — never `git add -f` ignored paths — and create attribution-free local commit(s) (deferring commit message format to project conventions in `AGENTS.md` when specified):
  - Commit the requested change (plus any bug caused or exposed by it and, when `docs/work/` is not git-ignored in the outer repo and is not a nested Git checkout, the updated `docs/work/` file(s) — including `00-overview.md` when `Base commit:` was recorded — and any uncommitted moved-from `docs/work/_backlog/<slug>.md` deletion) as the main commit. If `docs/work/` is a nested Git checkout, commit and report its unpushed status per [../work-plan/references/nested-work-repo.md](../work-plan/references/nested-work-repo.md).
  - Commit each unrelated older bug fix (with its test change) in its own separate commit on the same branch when cleanly separable; if it touches the same lines or cannot be staged cleanly without hunk-splitting (e.g., both changes extend the same test file), keep it in the main commit and note why in `Verification & Review`.
- If committing this item leaves zero remaining non-`done` slices in this dated branch folder and ≥ 2 `status: done` slices exist there, load [references/batch-mode.md](references/batch-mode.md) and run `## Whole-Branch Integration Review` before closing.
- Push the feature branch when asked or when a PR is approved. Always ask the user before opening a pull request to merge into a protected branch (permission to open a PR is not permission to merge it). Explicit scoped batch grants satisfy these requests separately.
- Close with the commit hash(es), whole-branch integration review outcome and follow-up commit hash (when run), verification summary (including before → after numbers for optimizations), older bugs fixed, any unpushed nested `docs/work/` status, and remaining pending items if any.
