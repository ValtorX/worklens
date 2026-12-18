---
id: "01"
type: feature
status: done
created: 2026-12-18
---

# Shared Testing Rules

## Request
- **Asked:** "I would like our agent rules to get inspiration from this file [another project's `AGENTS.md`] regarding testing."
- **Clarified:**
  - **Placement:** One concise Testing bullet in `rules/agents-rules.md` (which has none today), with the detailed mechanics in `work-build` and `work-review` so the always-loaded text stays small. Agreed draft:
    > **Testing:** Prefer few high-level tests that assert observable outcomes through the real entry point and wiring, faking only external boundaries. Extend an existing test before adding one; use unit tests only for logic a high-level test cannot reasonably reach. In code you touch, move a small test's unique assertions up into a high-level test, then delete it. Never delete, skip, or weaken a failing test to get a pass. Name tests for behavior, not tickets.
  - **Coverage moves up (touched code only):** When a change touches code covered by a small test, move its unique assertions into a high-level test, confirm that passes, then delete the small one. This replaces today's "delete only if a high-level test already asserts the same outcomes". Projects can opt out in `AGENTS.md`.
  - **No protected test categories:** Safety tests follow the same move-then-delete rule. A small test stays only when no high-level test can reasonably reach what it checks (e.g., complex pure logic, or a second authorization check hidden from end-to-end tests by the first).
  - **Proof before deleting:** Always read both tests and see the high-level one pass. When the small test covers authorization, secrets, concurrency/rollback, or destructive operations, also break the guarded code temporarily, confirm the high-level test fails, then restore the code. If it does not fail, the small test stays.
  - **Break-check mechanics:** Undo the break by reversing the edit, never with `git checkout` or another destructive git command. `work-build` runs the check, because review lenses are read-only, and passes the result to the lens with `{removed_tests}`.
  - **Tests that prove nothing (touched code only):** For tests that only exercise the compiler/framework, only copy DTOs, or only assert a mock call count or that nothing threw, first check what behavior they were meant to protect. If it is real and untested, add a high-level assertion, then delete the test; otherwise delete it with a one-line reason. A call check stays when the call itself is the outcome (e.g., exactly one payment request to an external service).
  - **Conventions:** New test files follow the project's existing layout, or mirror the source path when there is none. Unit tests need no database, network, or sign-in.
- **Out of scope:**
  - Stack-specific rules from the source file (MSTest, bUnit, LocalDB, FastEndpoints).
  - Test cleanup outside touched code.
  - Changes to the other project's `AGENTS.md`.
  - Version bump and release (separate work, as with v0.3.3).

## Definition of Done
- [x] `rules/agents-rules.md` contains the Testing bullet, and `work-build` (`SKILL.md`, `references/dotnet.md`, `references/batch-mode.md`) and `work-review` (`SKILL.md`, `references/verification-tests.md`) agree with it; no wording remains that allows deletion only when a high-level test already covers the same outcomes.
- [x] A scratch-repo trial shows all four outcomes: a small test moved up and deleted; a safety test deleted after a passing break check; a safety test kept because the high-level test did not fail; and a mock-count-only test deleted with a recorded reason.
- [x] `README.md` skill/lens descriptions match the new rules, and its instruction footprint table (still labelled `v0.3.1`) is re-measured.
- [x] Rules and skills stay project-agnostic and tool-neutral, and local self-sync updates `.agents/` and the managed `AGENTS.md` block cleanly.
- [x] All three verification commands pass:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why
- Added the Testing bullet to `rules/agents-rules.md`. It differs from the agreed draft in one clause: "then delete it, following `work-build`'s `references/test-removal.md`", so agents working outside `work-build` also find the proof steps.
- Put the deletion steps in a new conditional file, `work-build/references/test-removal.md`, instead of `SKILL.md`. Batch workers, `work-review`, and the shared rule can all point to it by path, and it loads only before a test is deleted.
- The break check runs the high-level test on its own. The first trial ran the whole suite, so the small test's own failure counted as proof and a safety test was wrongly deleted.
- Each break saves a copy of the file in OS temp and names it in a `WORKLENS-BREAK-CHECK` marker. The always-loaded steps search for that marker on resume, after a worker returns, before review, and before commit, so an interrupted break is not committed or guessed back.
- Added a path the plan had missed: tests of behavior that `Request` retires are deleted with a reason, since their coverage cannot move anywhere.
- Older-bug and test lists now survive halts and resumes, and standalone reviews report any test they remove.

## Verification & Review
- **Checks after the last patch:**
  - `uv run --no-project --python 3.12 installer\maintain.py check` → PASSED (v0.3.3, 4 managed skills)
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` → 9/9 OK
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` → 12/12 OK
- **Scratch-repo trial (outside this repo, scripted by the author, rerun on the final steps):** 4/4 outcomes as expected.
  - Zero-quantity test moved up and deleted.
  - Team-scope test deleted after its break check (high-level test failed with `200 != 404`).
  - Second delete-permission test kept, because the high-level test still passed with the guard broken.
  - Mock-count-only test deleted with a reason.
  - Not exercised: an independent agent following the text, a batch run, or a real interrupted session.
- **`work-review`:** 2 passes, 5 lens runs each (`correctness-adversarial` in 2 shards, `verification-tests`, `intent-simplicity`, `risk-and-compat`); mutation guard clean both times. All verified findings patched, 0 `decision_needed`. The pass-2 patches were checked by the commands and trial above, not by a third review pass.
- **Tests in this repo:** 0 extended, 0 added, 0 removed (instruction text only). Older bugs fixed: 0.
- **Instruction size, `v0.3.1` table → now (LF bytes):** always-on 2,617 → 3,135; single-item `.NET` run 22,630 → 24,821; new test-removal add-on 3,207, loaded only when needed.
