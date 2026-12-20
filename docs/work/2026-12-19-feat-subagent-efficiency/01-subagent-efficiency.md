---
id: "01"
type: feat
status: done
created: 2026-12-19
---

# Subagent efficiency, model-tier guidance, and scoped pass-2 review

## Request
- **Asked:** Add tool-neutral subagent model-tier guidance, narrow pass-2 `work-review` re-checks to patched lenses and affected files, clarify OS-native `{diff_file}` paths and sliced native-tool diff reading for large diffs, and instruct subagents not to invoke top-level session/plan/wrap-up tools across `work-review` and `work-build`.
- **Out of scope:** Harness-specific routing or model IDs, release version bump/tagging, and changes to `rules/agents-rules.md`.

## Definition of Done
- [x] `skills/work-review/SKILL.md` adds tool-neutral model-tier guidance, scoped pass-2 lens selection (preserving pass-1 full-lens rigor, including `verification-tests` when patches touch tests, fix bugs, or add guardrails, and `risk-and-compat` when patches trigger new domains), OS-native `{diff_file}` paths, sliced native-tool reading for large diffs, and the subagent top-level-tool prohibition.
- [x] `skills/work-build/SKILL.md` and `skills/work-build/references/batch-mode.md` align pass-2 re-checks with `work-review`, keep build/patch workers on strongest/default tier (deferring to user/host routing rules), preserve/merge pass-1 scope across blocked-item resumes, and keep workers off top-level session/plan/wrap-up tools.
- [x] `README.md` accurately reflects pass-1 vs pass-2 `work-review` behavior.
- [x] Local dogfood self-sync and all three verification suites (`maintain.py check`, `installer/tests`, `azure-devops-sync/scripts/tests`) pass.

## What Was Done & Why
- Kept all model-tier guidance strictly capability-based and tool-neutral (`strongest/default` vs `faster/mid-tier`, deferring to any user/host routing rules and never escalating upward when faster/mid-tier is requested) so `worklens` stays harness-agnostic.
- Narrowed pass-2 `work-review` to pass-1 reporting lenses plus scoped `correctness-adversarial` (passing the patched file list even when unsharded, and sizing pass-2 sharding off patched files/hunks), re-enabling `verification-tests` on test changes, bug fixes, or new guardrails and `risk-and-compat` on newly matched trigger domains.
- Added fail-closed blocked-resume handling: persist pass-1 patched lenses/files in `## Blocked`, merge any decision-resolution or intervening edits into restored scope on resume, and fall back to a full pass-1 lens set when scope is absent or intervening edits cannot be reliably identified.
- Clarified OS-native `{diff_file}` paths, sliced native-tool reading for large diffs, and the prohibition on subagents calling top-level session, plan, or wrap-up tools across review lenses and build/patch workers.

## Verification & Review
- **Work review (pass 1 — `correctness-adversarial`, `intent-simplicity`, `verification-tests`):** `intent-simplicity` and `verification-tests` reported no findings; `correctness-adversarial` found 3 pass-2 scoping edge cases (sharding thresholds vs. patched files, `verification-tests` trigger on bug fixes/new guardrails without test edits, and persisting pass-1 scope across `## Blocked` resumes) — all 3 patched.
- **Work review (pass 2 — scoped `correctness-adversarial`):** Found 2 edge cases (passing patched file list to unsharded pass-2 correctness workers, and merging decision-resolution/intervening edits on resume with fail-closed full-review fallback) — both patched.
- **Post-patch checks:**
  - `uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .` — synced `v0.4.0` (4 skills).
  - `git diff --check` — clean.
  - `uv run --no-project --python 3.12 installer\maintain.py check` — PASSED (`v0.4.0`, 4 managed skills).
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` — 9/9 passed.
  - `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` — 12/12 passed.
