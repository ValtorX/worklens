---
id: "01"
type: feature
status: done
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
- [x] No file in `rules/` or `skills/` tells an agent to report a verified bug and offer an issue instead of fixing it.
- [x] No file in `rules/` or `skills/` requires writing a brand-new test for every bug.
- [x] `rules/agents-rules.md`, `skills/work-build/SKILL.md`, `skills/work-build/references/dotnet.md`, `skills/work-build/references/batch-mode.md`, `skills/work-review/SKILL.md`, `skills/work-review/references/verification-gap.md`, and `skills/work-review/references/intent-simplicity.md` reflect all Section 1 & 2 rules cleanly.
- [x] `installer/maintain.py check` passes (after self-sync) and scratch-repo trials verify older-bug fixing, separate/combined commits, API-change halt, test extension vs. new test, DoD-scoped `verification-gap`, and redundant unit-test removal.

## What Was Done & Why
- Replaced the "unrelated pre-existing bugs -> report and offer issue" rule across `rules/agents-rules.md`, `skills/work-review/SKILL.md`, `skills/work-build/SKILL.md`, and `skills/work-build/references/batch-mode.md` so every verified bug encountered is triaged as `patch` or `decision_needed` (never deferred to an issue or `_backlog/`), and reworded `patch` from "behavior-preserving" to "safe verified fixes".
- Passed `{fixed_older_bugs}` and `{removed_tests}` inline into `intent-simplicity` (pass 1 & pass 2) and `verification-gap` so intentional older-bug fixes are never flagged as scope creep while still being checked for test coverage.
- Added separate-commit guidance for cleanly separable unrelated older fixes (keeping fixes in the main commit with a note when touching the same lines or shared test file without clean hunk-splitting).
- Replaced mandatory per-bug reproduction tests with the 4-step minimal high-level test order, extend-first Red → Green for bugs, DoD+fixed-bug scoping in `verification-gap`, and guarded redundant-test removal (requiring `verification-gap` step 5 to read both tests and flag any dropped edge cases).
- Aligned `work-review` triggers (`public APIs` on `security-compat.md`, cache/binary exclusions in Step 1) and `work-build` pre-review `decision_needed` halt wording based on Trial A feedback.

## Verification & Review
- **Static checks:** Zero matches for `unrelated pre-existing`, `offer to file`, `failing reproduction`, or `behavior-preserving` across `rules/` and `skills/`; `installer/maintain.py check` PASSED (`v0.2.0`).
- **Scratch-repo Trial A (isolated Python repo outside `worklens`, 3/3 PASS):**
  - Sub-trial 1: Fixed planted older bug in `formatting.py` via extend-first Red → Green on `test_formatting.py` in a separate commit (`fb38d18`) from the main feature commit (`289b9ae`); `work-review` Pass 1 caught a negative-discount bug (`billing.py:5`) which stayed in the main commit (shared line/test file) and Pass 2 reported 0 scope-creep findings; extended 2 existing high-level tests, added 0 new tests, removed 1 redundant unit test (`test_normalize_tax_rate_clamps`, covered by `test_checkout_flow`), preserved `test_shipping_oversize_and_invalid` (unique edge cases), and never created `docs/work/_backlog/`.
  - Sub-trial 2: Public API dict-schema change (`api.py:get_invoice_summary`) classified as `decision_needed`, left `api.py` untouched, wrote `status: blocked` + `## Blocked`, and HALTed.
  - Sub-trial 3: Bug in a brand-new module with no covering high-level test added exactly 1 high-level test (`tests/test_coupons.py`) and recorded the 1-line reason in `Verification & Review`.
- **Review lenses (`edge-case-claims`, `verification-gap`, `intent-simplicity`):** Patched all verified wording & trigger findings from Pass 1 and Trial A.
- **Tests:** 0 new test methods added; 0 extended in this slice (skill/rule markdown updates verified via `maintain.py check` and Trial A).
