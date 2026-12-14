# Batch Mode (Multi-Item Feature Folders)

Loaded by `work-build` only when executing 2 or more work items in a `docs/work/YYYY-MM-DD-<branch-slug>/` folder (recommended cap: **3–5 slices per run** to keep review batches crisp).

## Preflight

1. Refuse to start on protected branches (`main`, `master`, `develop`).
2. Load `00-overview.md` (if present) as shared context for all slices.
3. Collect all `NN-*.md` files in ascending numeric order inside this dated branch folder whose `status` is not `done` (skipping `00-overview.md` and never reading `docs/work/_backlog/`).
4. **Clean-tree / resume check:**
   - First check `docs/work/` ownership (for both `blocked` and non-`blocked` items): check whether `docs/work/` has a distinct `git -C docs/work rev-parse --show-toplevel` independently of `git check-ignore` and **HALT** if that nested checkout is on a detached HEAD; otherwise the outer repo owns `docs/work/` unless `git check-ignore -q docs/work` ignores it.
   - If the first pending item has `status: blocked`: fold the user's answer into `Request` (`Clarified:`), remove `## Blocked`, keep its uncommitted changes in place, and resume that item first.
   - Otherwise, verify **both** the outer repo (excluding the nested `docs/work/` checkout entry itself) **and** nested `docs/work/` (when nested, including already-staged files) have no unrelated dirty files. If the *only* uncommitted files are inside this `docs/work/YYYY-MM-DD-<branch-slug>/` folder (plus any moved-from `_backlog/<slug>.md` deletions) and `docs/work/` is owned by a Git repo, stage only those paths explicitly in that owning repo (keeping any unrelated staged files out, never creating/switching branches in a nested `docs/work/`, and never running `git add -f` in the outer repo) and commit `docs: plan <branch-slug>` (deferring to project commit conventions in `AGENTS.md` when specified) before starting. Halt on any other unexpected dirty or staged files.

## Per-Slice Orchestration (Flat, Non-Nested Subagents)

Keep the top-level orchestrator thin so context does not rot across slices — never nest subagents inside subagents:

1. **Delegate Build & Verify (fresh worker subagent):** Launch a fresh subagent reading only `AGENTS.md`, `00-overview.md` (if present), `NN-<slug>.md`, and `{skill-root}/references/dotnet.md` (if `.NET`). Instruct it to follow `work-build` Step 2 (minimal high-level test order, extend-first Red → Green for bugs, redundant-test removal, fix encountered verified bugs, optimization baseline if applicable, verification checks) without committing or filling `What Was Done & Why`.
   - **Strict return contract:** Workers cannot interview the user mid-run and must never guess through ambiguity. Require the worker to return either:
     - `STATUS: OK` — changed file paths, exact verification commands + pass counts, before → after metrics (if applicable), any **older bugs fixed** (with covering test), and **tests extended / added (with 1-line reason) / removed (with covering high-level test)**, or
     - `STATUS: BLOCKED` — exact step, concrete ambiguity/question or failing check details.
   - On `STATUS: BLOCKED`: write `status: blocked` and `## Blocked` to `NN-<slug>.md` and **HALT immediately** to ask the user.
2. **Run `work-review` at the top level:** Execute `work-review` (Step 1–3) from the top-level orchestrator against the uncommitted code diff (excluding `docs/work/`), passing `Request`, `Definition of Done`, `Out of scope`, `{fixed_older_bugs}`, and `{removed_tests}` inline so parallel session-context-free lenses run without subagent nesting.
3. **Delegate Patch & Re-Verify (fresh patch worker subagent):** When triage produces verified `patch` findings, launch a fresh patch subagent fed only `AGENTS.md`, `NN-<slug>.md`, and the verified `patch` list (preserving the test-integrity rule and extend-first test order). Require it to return any **older bugs fixed** and **tests extended / added / removed**. Re-run verification checks; cap at **2** review-fix passes (pass 2 re-reviews the full updated slice diff with updated inline lists).
   - Apply all safe `patch` findings before halting on any `decision_needed` finding. On `decision_needed` or unresolved verified bug / pass-2 failure, write `status: blocked` + `## Blocked` (step, pass, options, unapplied findings) and **HALT**.
4. **Finalize & Commit Slice:** Update `What Was Done & Why`, `Verification & Review`, DoD checkboxes, and `status: done`. Stage only this slice's files by explicit path, create the main attribution-free local commit in the outer repo (plus separate commit(s) for any cleanly separable unrelated older bug fix with its test change, or note why it stayed in the main commit; defer commit message format to `AGENTS.md` when specified). When `docs/work/` is a nested Git checkout, commit the finalized work record (and any moved-from `_backlog/` deletion) separately inside `docs/work/` on its current branch by explicit path (HALT if detached HEAD; never `git add -f` in the outer repo); if the outer commit succeeds but the nested work-record commit fails (e.g., hook rejection), **do not advance** to the next slice — HALT and recover by retrying only the nested commit in `docs/work/` without repeating the outer commit. Advance to the next slice only after every required commit succeeds (the outer commit, plus the nested work-record commit when `docs/work/` is a nested Git checkout).

## Closing

Report every committed slice (ID + commit hash(es)), verification summaries, older bugs fixed, and any remaining pending or blocked items.
