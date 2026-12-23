---
name: work-review
description: Run session-context-free review lenses against a diff or codebase at `standard` or `extensive` depth, triage findings against actual code, and auto-patch safe verified fixes. Use on uncommitted changes, a commit, branch, PR or codebase, or automatically from work-build.
---

# Work Review

Depth:

- **`standard`** (default): the pass-1 lenses, then one scoped re-check of any fixes. Never reduce it for a small diff.
- **`extensive`**: `standard`, plus `risk-and-compat` every time and the final sweep in Step 5. Use on request, or for a whole branch, PR, set of slices, codebase or folder.

**Review state:** depth, pass reached, patched and unapplied findings with their lenses and files, missing coverage, unsettled risks, whether the final sweep completed (not if it failed to report), and any saved patch file or kept worktree, each with its base commit. Record it on every halt. On resume, restore it, reuse a kept worktree as `{root}`, and first apply any saved patch file whose edits `{root}` lacks. Count edits made since as patched and findings whose edits are gone or fail to apply as unapplied, then finish what is open. If patched files or their lenses are uncertain, rerun the full pass-1 set.

## Step 1: Prepare

Without subagents, **HALT** first and ask the user to enable them or run `work-review` in a fresh chat. Leave `docs/work/` and binary, build or cache files out of all diffs, lists and checks. In a repo with no commits, use the empty tree as `HEAD`.

1. **Scope:** uncommitted changes by default, including untracked files. A single commit or explicit range covers only itself. A branch, PR or set of slices is one combined diff from the base the caller gave or recorded (otherwise the merge base) to its latest state, with uncommitted changes if checked out. Only a codebase or folder review has no diff: list its files, including untracked but not ignored ones.
2. **`{root}`:** the tree holding the code under review. If the target is committed code and the checkout differs from it outside `docs/work/`, leave it alone and use a detached temporary worktree outside the repo (never run `worklens-sync` there). Run every step below in `{root}`.
3. **`{rules}`:** the project's `AGENTS.md` (from the user's checkout if untracked). If the diff or a later fix edits or deletes it, use a temp copy of the base version (none if the diff adds it), so a change cannot relax its own review.
4. **Static checks** (keep errors for Step 3): `git diff --check` over the whole target, including its uncommitted changes. Untracked files, never staged, need `git diff --no-index --check -- <null-device> <file>` (`NUL` on Windows; only output or exit `3` means errors). Without a diff, search for conflict markers.
5. **Leftover break:** if the code under review contains a `WORKLENS-BREAK-CHECK: <path>` marker comment (not prose mentioning it), follow `## Leftover break` in [test-removal.md](../work-build/references/test-removal.md) first, or report it as a finding if committed or read-only.
6. **`{diff_file}`** (or **`{file_list}`** without a diff): write it to a uniquely named file in OS temp and pass its absolute path (`C:/...` on Windows, never `/c/...`).
7. **Mutation guard:** before every launch (relaunches and the sweep too), digest `HEAD`, `git diff HEAD`, and the paths and SHA-256 of untracked files. Cover `docs/work/` too, skip only ignored or cache files and a nested `docs/work/` repo, and fail closed if Git errors. If the digest differs once all lenses return, **HALT loudly**: a read-only lens mutated the tree.

## Step 2: Launch Lenses

Run the lenses in parallel, each in a subagent without build history, given its lens file, the available inputs below, and this brief:

> Review the code in `{root}` read-only. `{diff_file}` shows what changed but never limits what you may read. If you get `{file_list}`, treat everything in those files as the change and read your assigned ones in full (default: all). Read large files in slices with built-in file/search tools, not the shell. Take project rules only from `{rules}`, if any. Never read `docs/work/`, edit files, run builds/tests, launch subagents, or use top-level session, plan, or wrap-up tools. Report realistic risks that reading cannot settle as `Unsettled`, with the check that would. Not running builds or tests is not such a risk. End with `Checked:` listing the files or ranges and the concerns you examined, and any assigned part you did not.

**Model tier** (when selectable, deferring to user/host routing rules): strongest for `correctness-adversarial`, `risk-and-compat` and the sweep; mid tier for the rest and narrow pass-2 re-checks, never above the main session's model.

- **Always on (pass 1):**
  1. [correctness-adversarial](references/correctness-adversarial.md): **zero prose** (no `{request}` or `{claims}`), plus the patched file list on pass 2.
     - **Sharding:** at `> 6` files or `> ~300` changed lines (on pass 2, patched ones only), split this lens into 2–4 workers by disjoint coherent file groups, or line ranges of one large file. Each gets the **full** `{diff_file}` or `{file_list}` plus its own assignment to trace exhaustively. For a codebase, split every lens as far as full reading needs.
  2. [verification-tests](references/verification-tests.md): inline `{request}` (`Request`, `Definition of Done`, `Out of scope`), `{fixed_older_bugs}`, and `{removed_tests}` (as recorded per `test-removal.md`).
  3. [intent-simplicity](references/intent-simplicity.md): inline `{request}`, `{fixed_older_bugs}`, and `{claims}` (PR/summary narrative, standalone only).
- **Conditional (always in `extensive`; pass matched domains inline, or all if none match):**
  4. [risk-and-compat](references/risk-and-compat.md) whenever the diff touches:
     - **Concurrency & state:** async/locks, DI/shared state, multi-step mutations, resource/I/O lifetimes.
     - **Data:** DB/ORM/SQL/transactions/migrations.
     - **Security & I/O:** endpoints/auth/query filters, external calls, shell/subprocess/git/destructive ops, paths/symlinks, config/secrets/PII/public remotes.
     - **Compatibility:** public APIs, wire/DTO/serialization, CLI flags/exit codes, config/schema formats, cross-platform behavior.
- **Pass 2 (after pass-1 fixes, on a `{diff_file}` refreshed from the original base through the working tree, with uncommitted fixes and new files, or a `{file_list}` of the patched files and a diff of the fixes):** re-run the lenses whose findings were patched, plus `correctness-adversarial` scoped to the patched files, `verification-tests` if the patches changed tests, fixed a bug, or added a safety/guardrail branch, and `risk-and-compat` if they newly match a domain.

## Step 3: Triage

Once all lenses return and the mutation guard passes, compare each `Checked:` list with its assignment and relaunch failed, missing or unexamined work once. If a gap remains, finish the review but report it as **incomplete**, never clean, naming the gap. Add the static-check errors, deduplicate, and check **every** finding against the cited `file:line` and surrounding code before acting:

- **Drop** false positives and low-value style nitpicks with 1-line evidence.
- **Unsettled:** settle anything unproven that would matter by reading the code or running a test (standalone reviews may also run read-only checks from `{rules}`), then fix or drop it. Otherwise report it with the check that would settle it, without blocking or patching speculatively.
- **`decision_needed` always wins over `patch`** (e.g., adding `CancellationToken` to a private helper is `patch`, to a public method `decision_needed`).
- **`patch`**: violations of `Request`, `Definition of Done` or `{rules}`; verified bugs of any age or size, never deferred (without auditing code outside the target); static-check errors; missing test coverage for a `Definition of Done` item, fixed bug, or new high-risk safety/guardrail branch (extend a high-level test first); test moves or removals the test-integrity rule allows (including completing a removed test's missing proof, or restoring it); factual drift in touched docs/config or docs the change made stale; or dead-code removal without behavior change.
- **`decision_needed`** *(HALT, unless a batch coordinator resolves it under its rules)*: any fix altering public APIs, wire/DTO/CLI/config/schema contracts, DB schemas, or auth semantics beyond `Request`; genuine product ambiguity; edits outside `Request` to shared infra, agent/CI config (`AGENTS.md`, CI workflows, rules), or files `{rules}` restricts; or unresolved verified bugs/serious findings after pass 2.
- **Test-integrity rule:** Never delete, skip, or weaken an existing test assertion to force a pass. Removing a passing lower-level test of changed code is allowed only by following `test-removal.md`, unless `{rules}` opts out. In a codebase review, only report removals. Run break checks only after the mutation guard passes, never in a read-only review.

## Step 4: Patch & Re-Verify

Unless read-only, apply all verified `patch` findings **before** halting on `decision_needed`, re-run applicable checks until green, then run pass 2 if anything was patched and patch its findings too (cap: 2 passes). Leave fixes uncommitted in `{root}`. On a protected branch, create a feature branch first unless the target is only uncommitted changes.

## Step 5: Final Sweep (`extensive` only)

Run this **once**, after the last pass, when checks are green and before presenting decisions, even if nothing was patched. Launch one fresh subagent with the Step 2 brief and all its inputs, refreshed to the whole result, plus the patched file list but no earlier findings. Ask what is still wrong: anything missed or introduced by the fixes. It picks its own method and focus, so only a missing report counts as a gap. Triage its findings and, unless read-only, patch and re-verify them without another pass or sweep.

## Step 6: Clean Up & Report

When the review ends or halts:

1. **Temporary worktree:** save all fixes, including new files, as one uniquely named patch file outside the repo. Remove the worktree once that file is confirmed written or there are no fixes. If writing it fails, keep the worktree and report its path. After a mutation-guard failure, save nothing, remove the worktree and report the fixes as unapplied.
2. **Temp files:** delete the rest now, never earlier.
3. **Report** the review state, older bugs fixed with their covering tests, tests removed per `test-removal.md`, dropped noise count, and post-patch checks. Present `decision_needed` findings together with concise options and HALT.
