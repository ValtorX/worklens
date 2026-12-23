---
id: "01"
type: feature
status: planned
created: 2026-12-23
---

# Add `standard` and `extensive` Review Depth to `work-review`

## Request
- **Asked:** Investigate BMad v7.3's new code review levels (`low`, `medium`, `high`) and whether they should inspire `worklens`. Do not implement `low`. Have `standard` and `extensive`, where `extensive` is used only when the prompt requests it or asks to review something broad, such as a whole branch, a whole bunch of slices or a whole codebase. Keep `worklens` lean, do not replicate BMad, and leave modern agents the freedom they need to perform better.
- **Clarified:**
  - **`standard` (default):** today's lenses and scoped pass-2 re-check. Never reduced because a diff is small: the v0.3.0 replay of an 11-line diff caught 0 of 3 known findings with the old small-diff shortcut and 2 of 3 with all lenses.
  - **`extensive`:** `standard`, plus `risk-and-compat` every time and one fresh context-free reviewer that looks at the whole result after fixes for anything missed or introduced by the fixes. That final sweep runs once. Its verified findings are triaged, patched and re-verified without repeating it.
  - **When `extensive` runs:** the user asks for it, or the review covers a whole branch, PR, set of slices or codebase. The whole-branch integration review after a multi-slice build uses it. Each slice's own review stays on `standard` unless the user asks otherwise.
  - **What lenses receive:** `extensive` still uses a diff whenever one exists. A branch, PR or set of slices is reviewed as a unit through one combined diff from the starting commit to the latest. Only a review of a codebase (or a folder in it) has no diff: lenses get the list of files in scope and read them in full. The diff never limits what lenses may read. When the correctness lens is split up, each reviewer still gets the full diff or full file list.
  - **Codebase reviews auto-patch** safe verified fixes like every other review, unless the user asks for read-only. The rule against auditing untouched parts of the repo does not apply to code the user asked to review. Contract-changing findings still halt as `decision_needed` after safe fixes are applied, presented together. On a protected branch, create a feature branch before patching. Leave fixes uncommitted, as standalone reviews do now.
  - **Fixes that apply at both depths:**
    1. Lenses read the code actually under review, using a temporary worktree when the target is not what is checked out.
    2. Each lens lists what it checked. Failed or missing work is retried once, then the review is reported as incomplete, never clean.
    3. `intent-simplicity` checks the diff against the project rules in `AGENTS.md`. When the diff edits those rules, every lens uses the base version, so a change cannot relax its own review (including the test-removal opt-out).
    4. `intent-simplicity` also looks for untouched docs that the change made stale.
    5. Realistic risks that cannot be settled are reported with the check that would settle them. They do not block and are not patched speculatively.
  - **Lean by design:** state the outcome each rule needs and leave the method to the agent. Pay for additions by trimming over-prescriptive text.
- **Out of scope:** a `low` level, config files, staging scripts, severity grades, resumable audit campaigns, new lens files, and the version bump or release.

## Definition of Done
- [ ] `skills/work-review/` defines both depths, their triggers, what lenses receive with and without a diff, codebase auto-patching and the five fixes. `skills/work-build/SKILL.md` and `skills/work-build/references/batch-mode.md` use the depths consistently (slices on `standard`, whole-branch integration on `extensive`, including the final sweep despite its current one-pass wording).
- [ ] `skills/work-review/SKILL.md` plus its `references/*.md` total no more than the current 24,440 LF-normalized bytes, with the same four lens files.
- [ ] Blind replays in isolated checkouts with no future history and no `docs/work/` catch at least as many CodeRabbit findings as recorded for v0.3.0: 2 of 3 on `a803c61` with `standard`, and 9 of 15 on `28814f8` with `extensive`. Catch rates and dropped noise are recorded in `Verification & Review`.
- [ ] A trial codebase review on a disposable copy applies safe fixes on a feature branch, passes the checks, and leaves contract-changing findings unpatched for a decision.
- [ ] A trial review of a commit that is not checked out reads that commit's code and leaves the user's branch and working tree unchanged, with the temporary worktree removed.
- [ ] `README.md` review descriptions and the measured footprint table match the result, and the local dogfood self-sync is run.
- [ ] All three verification commands pass:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why

## Verification & Review
