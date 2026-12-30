---
id: "01"
type: feature
status: planned
created: 2026-12-30
---

# Recommend and run independent batch slices in parallel

## Request
- **Asked:** For v0.6.1, have `work-build` batch mode assess whether and which slices can run in parallel, propose an appropriate number to run concurrently and account for harnesses with multiple model providers.
- **Clarified:** Include the recommendation in existing batch preflight. Show eligible slice IDs, dependencies, proposed order, concurrency limit and reasoning. Let the user accept, adjust or decline. Require approval before parallel dispatch. Use an adaptive limit without an arbitrary fixed cap. Start newly eligible work as capacity frees up.
- **Clarified:** Keep orchestration flat. Run independent builds, verification, reviews and patches in isolated worktrees. The coordinator integrates, re-verifies and commits one slice at a time on the feature branch. Repeat reviews invalidated by integration.
- **Clarified:** Respect user and host routing, isolation, model tiers and fallback rules. Distribute implementation across providers only when routing explicitly permits it and equivalent capability is available. Otherwise keep the default implementation route. Account for review lenses separately.
- **Out of scope:** Single-item behavior changes, a standalone scheduler, new runtime dependencies, hardcoded harness or model integrations, changes to routing policies, and releasing, tagging or publishing v0.6.1.

## Definition of Done
- [ ] Demonstrate independent, mixed and fully dependent batches. Assess planned changes, overlapping files, shared contracts, resource and test interference, and isolation and integration overhead. When safe parallelism offers no benefit, proceed sequentially without an extra question.
- [ ] Demonstrate acceptance, a changed limit and decline. Never exceed the approved limit or dispatch dependent work before prerequisites integrate. Reduce concurrency as needed and fill available slots without waiting for unrelated slices.
- [ ] Exercise single-provider, multi-provider and unknown-capacity cases. Use exposed capabilities, shared and per-provider limits and eligible routes for builds, lenses and patches. Do not assume advertised models imply independent capacity. Handle quota loss or unavailable routes without unauthorized substitutions or skipped reviews.
- [ ] Show independent slices building and undergoing review concurrently when capacity permits. Keep each diff, test run and review isolated. Preserve review depth, lens independence, patch limits, decision logging and authorization gates.
- [ ] Integrate in dependency order with deterministic ordering for ready results. Re-verify each slice against the updated branch before committing, re-review affected changes and demonstrate safe conflict handling. Preserve per-slice commits, nested work records and the final extensive whole-branch review.
- [ ] Interrupt and resume a batch with completed, in-flight and blocked work. Persist the approved limit, slice progress, bases, worktree locations and review state locally. Reconcile actual work and authority on resume. Preserve partial changes, avoid duplicate commits, allow unaffected work to proceed and clean up only safely integrated or otherwise preserved work.
- [ ] Before changing the skill, time a representative sequential batch. Replay the same workload from the same base with parallelism enabled under comparable conditions. Record elapsed time, actual concurrency and completed review coverage for both runs, explaining any differences.
- [ ] Keep conditional instructions in focused batch references, update user documentation and refresh local skills with `uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .`.
- [ ] `uv run --no-project --python 3.12 installer\maintain.py check` passes.
- [ ] `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` passes.
- [ ] `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passes.

## What Was Done & Why

## Verification & Review
