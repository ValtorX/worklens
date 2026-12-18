---
id: "01"
type: feature
status: planned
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
- [ ] `rules/agents-rules.md` contains the Testing bullet, and `work-build` (`SKILL.md`, `references/dotnet.md`, `references/batch-mode.md`) and `work-review` (`SKILL.md`, `references/verification-tests.md`) agree with it; no wording remains that allows deletion only when a high-level test already covers the same outcomes.
- [ ] A scratch-repo trial shows all four outcomes: a small test moved up and deleted; a safety test deleted after a passing break check; a safety test kept because the high-level test did not fail; and a mock-count-only test deleted with a recorded reason.
- [ ] `README.md` skill/lens descriptions match the new rules, and its instruction footprint table (still labelled `v0.3.1`) is re-measured.
- [ ] Rules and skills stay project-agnostic and tool-neutral, and local self-sync updates `.agents/` and the managed `AGENTS.md` block cleanly.
- [ ] All three verification commands pass:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why

## Verification & Review
