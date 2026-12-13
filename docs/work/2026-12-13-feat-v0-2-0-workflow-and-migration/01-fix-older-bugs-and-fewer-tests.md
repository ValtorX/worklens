---
id: "01"
type: feature
status: planned
created: 2026-12-13
---

# Fix Older Bugs and Minimize Test Sprawl

## Request
- **Asked:** Update `worklens` rules, `work-build`, `work-review`, and review lenses so verified bugs discovered during work are fixed in the same piece of work (even if pre-existing, split into a separate commit when cleanly separable), and so `worklens` produces far fewer tests by preferring existing high-level tests, scoping `verification-gap` to Definition of Done + fixed bugs, and removing redundant tests of touched code when a named high-level test asserts the same outcomes and edge cases.
- **Clarified:**
  - Remove the "unrelated pre-existing bugs -> offer issue" triage rule everywhere; `decision_needed` still wins for contract/API/schema/auth/policy-restricted changes.
  - Pass fixed older bugs and removed-test mappings inline to `intent-simplicity` (pass 1 & pass 2) and `verification-gap` (lenses never read `docs/work/`).
  - Batch workers return fixed older bugs and extended/added/removed tests to the orchestrator.
  - Use extend-first Red → Green for bugs (extend existing high-level test first, observe Red, fix, observe Green).
  - `verification-gap` step 5 reads both tests to confirm no edge-case coverage was dropped when a redundant test is removed.
- **Out of scope:** Repository-wide bug or test audits outside the touched change.

## Definition of Done
- [ ] No file in `rules/` or `skills/` tells an agent to report a verified bug and offer an issue instead of fixing it.
- [ ] No file in `rules/` or `skills/` requires writing a brand-new test for every bug.
- [ ] `rules/agents-rules.md`, `skills/work-build/SKILL.md`, `skills/work-build/references/dotnet.md`, `skills/work-build/references/batch-mode.md`, `skills/work-review/SKILL.md`, `skills/work-review/references/verification-gap.md`, and `skills/work-review/references/intent-simplicity.md` reflect all Section 1 & 2 rules cleanly.
- [ ] `installer/maintain.py check` passes (after self-sync) and scratch-repo trials verify older-bug fixing, separate/combined commits, API-change halt, test extension vs. new test, DoD-scoped `verification-gap`, and redundant unit-test removal.

## What Was Done & Why

## Verification & Review
