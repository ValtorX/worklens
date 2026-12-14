# Batch Mode (Multi-Item Feature Folders)

Loaded by `work-build` when executing 2 or more work items in a `docs/work/YYYY-MM-DD-<branch-slug>/` folder (recommended cap: **3–5 slices per run** to keep review batches crisp), or after committing the final remaining slice in a folder that now has ≥ 2 `status: done` slices.

## Preflight

1. Refuse to start on protected branches (`main`, `master`, `develop`).
2. Load `00-overview.md` (if present) as shared context for all slices.
3. Collect all `NN-*.md` files in ascending numeric order inside this dated branch folder whose `status` is not `done` (skipping `00-overview.md` and never reading `docs/work/_backlog/`).
4. **Clean-tree / resume check & base capture:**
   - Record the pre-batch `HEAD` commit (`git rev-parse HEAD`) and whether any `status: done` slices already exist in this folder before this run (for `<base>` resolution in the whole-branch review).
   - If `docs/work/` exists and `git -C docs/work rev-parse --show-toplevel` differs from the outer repo root (checked independently of `git check-ignore`), read [../../work-plan/references/nested-work-repo.md](../../work-plan/references/nested-work-repo.md) and follow it for preflight, per-slice nested commits, failure recovery, and unpushed-commit reporting.
   - If the first pending item has `status: blocked`: fold the user's answer into `Request` (`Clarified:`), remove `## Blocked`, keep its uncommitted changes in place, and resume that item first.
   - Otherwise, verify `git status` is clean. If the *only* uncommitted files are inside this `docs/work/YYYY-MM-DD-<branch-slug>/` folder (plus any moved-from `docs/work/_backlog/<slug>.md` deletions) and `docs/work/` is not git-ignored (or is nested), stage only those paths explicitly in the owning repo and commit `docs: plan <branch-slug>` (deferring to project commit conventions in `AGENTS.md` when specified) before starting. Halt on any other unexpected dirty or staged files.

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
4. **Finalize & Commit Slice:** Update `What Was Done & Why`, `Verification & Review`, DoD checkboxes, and `status: done`. Stage only this slice's files by explicit path, create the main attribution-free local commit (plus separate commit(s) for any cleanly separable unrelated older bug fix with its test change, or note why it stayed in the main commit; defer commit message format to `AGENTS.md` when specified). If `docs/work/` is a nested Git checkout, commit the finalized work record per [../../work-plan/references/nested-work-repo.md](../../work-plan/references/nested-work-repo.md) and advance only after every required commit succeeds.

## Whole-Branch Integration Review

After the final pending slice commits — **only** when zero non-`done` slices remain and ≥ 2 `status: done` slices exist in this dated branch folder — run **1** whole-branch `work-review` pass at the top level (no second loop):

1. **Resolve `<base>..HEAD`:** When zero `status: done` slices existed in this folder at Preflight (fresh full-folder batch), use the recorded pre-batch `HEAD` directly as `<base>`. Otherwise (resumed, multi-run, or single-item final slice), compute `git merge-base HEAD <ref>` across all existing local and remote-tracking candidate base refs (`origin/HEAD`, `origin/main`, `main`, `origin/master`, `master`, `origin/develop`, `develop`) and choose the nearest ancestor to `HEAD` (fewest commits in `<mb>..HEAD`), falling back to the pre-batch `HEAD` recorded in Preflight (when available) only if no candidate shares history with `HEAD`. Run `work-review` (Steps 1–3) against `<base>..HEAD` (excluding `docs/work/`), passing `00-overview.md` (if present), each completed slice's `Request` / `Definition of Done` / `Out of scope` (never `What Was Done & Why`), and aggregated `{fixed_older_bugs}` / `{removed_tests}` inline. Skip with a brief note if no base can be resolved or `<base>..HEAD` has no non-`docs/work/` diff.
2. **Patch & re-verify (when verified `patch` findings exist):** Delegate patching to a fresh patch worker subagent (fed only `AGENTS.md`, `00-overview.md` if present, and the verified `patch` list, preserving the test-integrity rule and extend-first test order), then re-run applicable verification checks until green. If post-patch verification fails, do **not** commit and do **not** alter any completed slice's `status: done` — **HALT** loudly with the failing check details.
3. **Commit & log (respecting `docs/work/` ownership):**
   - The `## Whole-Branch Review` note goes in `00-overview.md` (or as a `Whole-branch review:` entry in the final slice's `## Verification & Review` if no `00-overview.md` exists) recording `<base>..HEAD`, patched findings (or clean), dropped noise count, post-patch checks, and any halted `decision_needed` items.
   - Commit verified safe `patch` fixes into **one** clean attribution-free follow-up commit (never amending prior slice commits; deferring commit message format to `AGENTS.md` when specified), staging only explicit paths:
     - **Outer-repo tracked `docs/work/`:** Write the note and include it in that same follow-up commit (or commit just the note if no code patches exist); HALT without altering slice statuses if the commit fails.
     - **Nested `docs/work/` Git checkout:** Commit outer code patches first (if any) and **HALT** without mutating `docs/work/` if the outer commit fails; once the outer commit succeeds (or directly when no code patches exist), write and commit the note separately inside `docs/work/` per [../../work-plan/references/nested-work-repo.md](../../work-plan/references/nested-work-repo.md) (halting per its recovery rule if the nested commit fails).
     - **Git-ignored `docs/work/` (not nested):** Commit outer code patches first (if any) and **HALT** without mutating `docs/work/` or altering slice statuses if the outer commit fails; once the outer commit succeeds (or directly when no code patches exist), write the note on disk without staging (`never git add -f`).
4. **Halt on `decision_needed`:** If any `decision_needed` finding exists, finish applying, re-verifying, committing, and logging safe `patch` findings first (steps 2–3), then present only the concise `decision_needed` options and **HALT** without altering any completed slice's `status: done`.

## Closing

Report every committed slice (ID + commit hash(es)), whole-branch integration review outcome and follow-up commit hash (when run), verification summaries, older bugs fixed, any unpushed nested `docs/work/` status, and any remaining pending or blocked items.
