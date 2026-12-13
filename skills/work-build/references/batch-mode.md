# Batch Mode (Multi-Item Feature Folders)

Loaded by `work-build` only when executing 2 or more work items in a `docs/work/YYYY-MM-DD-<branch-slug>/` folder (recommended cap: **3–5 slices per run** to keep review batches crisp).

## Preflight

1. Refuse to start on protected branches (`main`, `master`, `develop`).
2. Load `00-overview.md` (if present) as shared context for all slices.
3. Collect all `NN-*.md` files in ascending numeric order whose `status` is not `done` (skipping `00-overview.md`).
4. **Clean-tree / resume check:**
   - If the first pending item has `status: blocked`: fold the user's answer into `Request` (`Clarified:`), remove `## Blocked`, keep its uncommitted changes in place, and resume that item first.
   - Otherwise, verify `git status` is clean. If the *only* uncommitted files are inside this `docs/work/YYYY-MM-DD-<branch-slug>/` folder (and `docs/work/` is not git-ignored), stage only that folder by explicit path and commit `docs: plan <branch-slug>` before starting. Halt on any other unexpected dirty files.

## Per-Slice Orchestration (Flat, Non-Nested Subagents)

Keep the top-level orchestrator thin so context does not rot across slices — never nest subagents inside subagents:

1. **Delegate Build & Verify (fresh worker subagent):** Launch a fresh subagent reading only `AGENTS.md`, `00-overview.md` (if present), `NN-<slug>.md`, and `{skill-root}/references/dotnet.md` (if `.NET`). Instruct it to follow `work-build` Step 2 (test restraint, Red → Green discipline, optimization baseline if applicable, verification checks) without committing or filling `What Was Done & Why`.
   - **Strict return contract:** Workers cannot interview the user mid-run and must never guess through ambiguity. Require the worker to return either:
     - `STATUS: OK` — changed file paths, exact verification commands + pass counts, and before → after metrics (if applicable), or
     - `STATUS: BLOCKED` — exact step, concrete ambiguity/question or failing check details.
   - On `STATUS: BLOCKED`: write `status: blocked` and `## Blocked` to `NN-<slug>.md` and **HALT immediately** to ask the user.
2. **Run `work-review` at the top level:** Execute `work-review` (Step 1–3) from the top-level orchestrator against the uncommitted code diff (excluding `docs/work/`) so parallel session-context-free lenses run without subagent nesting.
3. **Delegate Patch & Re-Verify (fresh patch worker subagent):** When triage produces verified `patch` findings, launch a fresh patch subagent fed only `AGENTS.md`, `NN-<slug>.md`, and the verified `patch` list (preserving the test-integrity rule). Re-run verification checks; cap at **2** review-fix passes (pass 2 re-reviews the full updated slice diff).
   - Apply all safe `patch` findings before halting on any `decision_needed` finding. On `decision_needed` or unresolved pass-2 failure, write `status: blocked` + `## Blocked` (step, pass, options, unapplied findings) and **HALT**.
4. **Finalize & Commit Slice:** Update `What Was Done & Why`, `Verification & Review`, DoD checkboxes, and `status: done`. Stage only this slice's code, test, and (when not git-ignored) `docs/work/` files by explicit path, create one atomic attribution-free local commit, and advance to the next slice.

## Closing

Report every committed slice (ID + commit hash), verification summaries, any unrelated pre-existing bugs (offering to file an ADO/GitHub issue), and any remaining pending or blocked items.
