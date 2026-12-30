---
id: "01"
type: feature
status: done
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
- [x] Demonstrate independent, mixed and fully dependent batches. Assess planned changes, overlapping files, shared contracts, resource and test interference, and isolation and integration overhead. When safe parallelism offers no benefit, proceed sequentially without an extra question.
- [x] Demonstrate acceptance, a changed limit and decline. Never exceed the approved limit or dispatch dependent work before prerequisites integrate. Reduce concurrency as needed and fill available slots without waiting for unrelated slices.
- [x] Exercise single-provider, multi-provider and unknown-capacity cases. Use exposed capabilities, shared and per-provider limits and eligible routes for builds, lenses and patches. Do not assume advertised models imply independent capacity. Handle quota loss or unavailable routes without unauthorized substitutions or skipped reviews.
- [x] Show independent slices building and undergoing review concurrently when capacity permits. Keep each diff, test run and review isolated. Preserve review depth, lens independence, patch limits, decision logging and authorization gates.
- [x] Integrate in dependency order with deterministic ordering for ready results. Re-verify each slice against the updated branch before committing, re-review affected changes and demonstrate safe conflict handling. Preserve per-slice commits, nested work records and the final extensive whole-branch review.
- [x] Interrupt and resume a batch with completed, in-flight and blocked work. Persist the approved limit, slice progress, bases, worktree locations and review state locally. Reconcile actual work and authority on resume. Preserve partial changes, avoid duplicate commits, allow unaffected work to proceed and clean up only safely integrated or otherwise preserved work.
- [x] Before changing the skill, time a representative sequential batch. Replay the same workload from the same base with parallelism enabled under comparable conditions. Record elapsed time, actual concurrency and completed review coverage for both runs, explaining any differences.
- [x] Keep conditional instructions in focused batch references, update user documentation and refresh local skills with `uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .`.
- [x] `uv run --no-project --python 3.12 installer\maintain.py check` passes.
- [x] `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` passes.
- [x] `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passes.

## What Was Done & Why
- Kept assessment in batch preflight and isolated execution in a conditional reference. The coordinator counts active slices separately from provider jobs so a blocked slice can release capacity without losing its work.
- Exempted temporary batch trees from persistent sync. Workers receive current inputs from the coordinator. Trial integration on an advanced base keeps stale changes off the feature branch.
- Recorded the base by commit order and made review recovery search completed records. A faster slice can finish before a lower-numbered one.
- Updated the footprint and synced local instructions. Release metadata remains at 0.6.0 pending a separate release.

## Verification & Review
- Ran the self-sync and all three commands above after the last patch. Maintenance passed, installer 9/9 and sync 12/12. Extended the committed-install test to check that the new reference is linked and installed verbatim. No tests added or removed, no older bugs fixed.
- Walked the installed batch instructions against four cases. Three independent expensive slices with room for three propose 3. An adjusted ceiling of 2 starts 01 and 02, and decline keeps all three serial. With 03 depending on 01, accepting 2 permits 03 as soon as 01 commits even if 02 is reviewing. A dependency chain or exclusive shared test resource gives no useful overlap and no extra question.
- Capacity walkthrough: a single shared pool with four available jobs fits one three-lens review and a build, queuing a second review. Separate eligible routes may overlap under the shared ceiling. Unknown quotas provide no evidence of extra capacity. Losing a required provider without authorized fallback parks that path after saving work, releases its slot and leaves independent work eligible. Two parked slices cannot starve a third. These are instruction walkthroughs, not induced provider outages.
- Resume walkthrough: finish dirty in-place work before parallel dispatch. If 02 commits first without an overview, it holds the base. A nested record failure resumes only the missing commit. A blocked return during a guarded review queues the record update. A halted final review resumes from its own note even with zero slices left and retires remaining owned roots before closing.
- Disposable Git replay with two independent Python arithmetic modules, each tested over one million inputs. Before editing, sequential took 1.391 s. Final back-to-back replay took 1.438 s sequential (peak 1) and 2.797 s parallel (peak 2), same final tree `b5e3ab3c`. Worktree creation, trial on advanced HEAD, repeat tests and safe retirement cost more than overlapping these short builds saved.
- Separately timed fresh correctness, verification and simplicity reviews on both inline fixture diffs. Sequential active intervals totaled 148.1 + 81.3 = 229.4 s (peak 1 slice), overlapping reviews took 174.5 s (peak 2). Both covered 6/6 assignments and flagged duplicate arithmetic in the fixture test oracle. A separate repeated-addition check covered both modules. Timings exclude idle time between serial launches. Provider latency varied and the runs partly overlapped. These component measurements do not establish end-to-end speedup.
- Disposable interruption test recovered a committed slice, a pending diff and blocked binary edits. Verified a real patch conflict preserved both sides. A second cleanly applicable patch failed a behavioral check in isolation after a units change, then passed after correction and transfer. Reverse cleanup handled deletion and binary additions, retained a tree with an ignored file and verified the saved patch outside that tree.
- Standard review complete, four lenses then scoped correctness, verification and risk rechecks. Both mutation guards passed. Addressed recovery ordering, stale plans, worktree setup, guarded writes, blocked slots, out-of-order records, trial integration, cleanup and footprint. Pass 2 clarified recovery across every owned root and durable storage, and extended the disposable checks. No uncovered assignments, pending findings or decisions. No extensive sweep for this single item.
