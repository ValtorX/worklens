---
name: work-build
description: Build, verify, review, patch, and commit a work item in one shot. Use when given a change request, a work item number (e.g. 2 or 02), a branch/folder name, or a docs/work/ file path. Halts only for genuine ambiguity or contract-changing review decisions.
---

# Work Build

Deliver a work item end-to-end in one shot: prepare, implement, verify, run `work-review`, auto-patch safe findings, finalize the work record, and commit locally on the feature branch.

## Step 1: Prepare, Branch & Resume

1. Read `AGENTS.md` (when present). If the repo contains `*.sln` or `*.csproj`, read `{skill-root}/references/dotnet.md`.
2. Resolve the target (raw prompt, item number/range, branch/folder name, or explicit `.md` path):
   - **Detached HEAD** with no explicit `docs/work/<folder>` path: HALT and ask the user to check out a branch or provide the path.
   - **Protected branch (`main`, `master`, `develop`)** with a new prompt: require a clean working tree (HALT if dirty), derive a short branch (`feat/<slug>` or `fix/<slug>`; append `-2` only if the local/remote branch or today's exact folder exists), run `git checkout -b <branch>`, and create `docs/work/YYYY-MM-DD-<branch-slug>/01-<slug>.md` (flattening `/` and Windows-unsafe chars to `-`, 48-char cap on `<branch-slug>` and `<slug>`).
   - **Existing feature branch:** Match the newest `docs/work/YYYY-MM-DD-<branch-slug>/` folder (ask if unclear; create today's folder for a raw prompt if none exists). Load `00-overview.md` if present.
   - **Multiple pending items:** If `{skill-root}/references/batch-mode.md` exists and multiple items are targeted, follow it. Otherwise select the `blocked` item first or else the first `planned` item, finish and commit it, then stop and list remaining pending items.
3. **Resume vs. clean-tree check:**
   - If the selected item has `status: blocked`: read `## Blocked` (step, pass, question/decision, unapplied findings), fold the user's answer into `Request` (`Clarified:`), delete `## Blocked`, keep its dirty files in place, and resume at the recorded step.
   - If non-`blocked` and unexpected dirty files exist outside this work folder: HALT and ask the user (commit, stash, or abort). If only planned files inside this work folder are uncommitted (and `docs/work/` is not git-ignored), stage only that folder by explicit path and commit them first (`docs: plan <branch-slug>`).
4. Inspect the codebase before asking anything. **HALT only** on genuine behavioral ambiguity, contradiction, or missing prerequisite — never add an "approve plan?" checkpoint. Before halting, set `status: blocked` and write `## Blocked` (`Step`, `Open question / decision`, `Unapplied findings`).

## Step 2: Implement & Verify

- Implement against `Request` and `Definition of Done`.
- **Test restraint:** Write the **minimum boundary/integration tests** that prove `Definition of Done` (and bug repros). Do **not** add unit tests for internal classes or mock-wired collaborators when a boundary test exercises the behavior — reserve unit tests strictly for pure, complex, self-contained algorithms with tricky edge cases. Prefer extending existing parameterized tests over creating new test methods or files.
- **Red → Green discipline:**
  - `type: bug` (mandatory): write a failing reproduction test and observe it fail on the bug *before* editing production code, then fix until green.
  - `type: feature` with a pre-existing `work-plan` DoD: write the boundary test(s) and observe Red before implementing the core logic.
  - Small ad-hoc `type: feature` or `type: chore`: pragmatic one-shot build + boundary tests.
- **Performance / optimization baseline:** When the request is a performance optimization (or DoD names a measurable metric), capture the "before" baseline measurement *before* editing code and re-measure after implementation.
- Run all applicable verification checks until green. Leave `What Was Done & Why` unwritten until Step 4 so review lenses never see author prose.

## Step 3: Auto-Run `work-review`

- Invoke `work-review` on the uncommitted code diff (excluding `docs/work/`), passing `Request`, `Definition of Done`, and `Out of scope` inline — no confirmation pause.
- Apply all safe verified `patch` findings and re-run verification checks **before** halting on any `decision_needed` finding.
- Cap automatic review-fix loops at **2 passes**; pass 2 re-runs selected lenses on the **full** updated diff. After pass-2 patches, re-run verification checks: if green and no unresolved serious findings remain, continue to Step 4; otherwise set `status: blocked` + `## Blocked` (`Step: review pass 2`, open issues, unapplied findings) and HALT.
- On any `decision_needed` finding, set `status: blocked` + `## Blocked` (step, pass, concise options, unapplied findings) and HALT.

## Step 4: Finalize Work Record

Update the work file:
- Fill in `## What Was Done & Why` with short bullets covering key decisions, tradeoffs, and surprises — do not restate `Request` or narrate every modified symbol.
- Fill in `## Verification & Review` (exact commands + post-patch pass counts, before → after metrics when applicable, patched findings, and any unrelated pre-existing bugs reported).
- Check off completed `Definition of Done` items and set `status: done`.

## Step 5: Commit

- Refuse to commit or push code changes directly to `main`, `master`, or `develop`; never force-push.
- Stage only this item's code, test, and (when not git-ignored) `docs/work/` files by explicit path — never `git add -f` ignored paths — and create one concise, attribution-free local commit.
- Push the feature branch when asked or when a PR is approved. Always ask the user before opening a pull request to merge into a protected branch (permission to open a PR is not permission to merge it).
- Close with the commit hash, verification summary (including before → after numbers for optimizations), any unrelated pre-existing bugs (offering to file an ADO/GitHub issue), and remaining pending items if any.
