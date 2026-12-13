---
name: work-review
description: Run session-context-free specialized review lenses against a diff, triage findings against actual code, and auto-patch safe behavior-preserving fixes. Use standalone on uncommitted changes, a branch diff, or a PR, or automatically from work-build.
---

# Work Review

Review a code diff with session-context-free subagents, verify every finding against real code, auto-patch safe fixes (unless invoked read-only), and halt only for contract-changing decisions.

## Step 1: Prepare Diff & Mutation Guard

1. Identify review scope (uncommitted diff by default, or the specified commit range / branch diff).
2. Write the unified diff — including untracked files from `git ls-files --others --exclude-standard` for uncommitted reviews, and **excluding `docs/work/`** — to a uniquely named file in OS temp (`%TEMP%` or `$TMPDIR`), never inside the repo. Set `{diff_file}` to its absolute path.
3. Compute a pre-review working-tree content digest over `git diff HEAD` plus the sorted paths and SHA-256 hashes of untracked files from `git ls-files --others --exclude-standard` (never hashing ignored `.NET` `bin/`/`obj/` outputs). After all lenses return, recompute this digest; if it changed, **HALT loudly** and report that a read-only lens mutated the working tree.

## Step 2: Launch Session-Context-Free Lenses

- Lenses **always** run in session-context-free subagents (zero build conversation history). If subagents are unavailable in this host, **HALT** and tell the user to enable subagents or run `work-review` in a fresh chat session.
- Every lens gets **read-only repository access** (file read and code search) to verify surrounding invariants, and must **never** read `docs/work/`, edit files, run builds/tests, or launch nested subagents.
- **Small, low-risk diff fast-path:** If the diff has fewer than ~50 changed lines and touches no async/threading/locks, DI/shared state, DB/ORM/SQL/migrations, endpoints/auth, or public APIs, launch **one combined subagent** that reads `{diff_file}` and checks edge cases, verification gaps, and intent/simplicity together (with `{request}` inline if available).
- **Standard path (launch selected lenses in parallel):**
  - **Always on:**
    1. `{skill-root}/references/edge-case-claims.md` — pass `{diff_file}` only (zero prose). If reviewing an existing PR/summary narrative (`{claims}`), send `{claims}` only in a **second step** after the lens returns its code trace.
    2. `{skill-root}/references/verification-gap.md` — pass `{diff_file}` + inline `{request}` (`Request`, `Definition of Done`, `Out of scope`, when available).
    3. `{skill-root}/references/intent-simplicity.md` — pass `{diff_file}` + inline `{request}` (when available).
  - **Conditional (include when diff matches trigger):**
    4. `{skill-root}/references/runtime-concurrency-data.md` — when diff touches async/threading/locks, DI or shared mutable state, DB/ORM/SQL/transactions/migrations, or resource/handle/I/O lifetimes.
    5. `{skill-root}/references/security-compat.md` — when diff touches HTTP endpoints/controllers, auth/policies, query filters, external HTTP, DTOs/serialization, config/secrets, or DB migrations.

## Step 3: Evidence-Checked Triage

Wait for all lenses, verify the mutation-guard digest, then check **every** finding against the cited `file:line` and surrounding code before acting:

- **Drop** false positives and low-value stylistic nitpicks with 1-line evidence.
- **Precedence:** **`decision_needed` always wins over `patch`** (e.g., adding `CancellationToken` to a private helper is `patch`; adding it to a public method changes the public API and is `decision_needed`).
- **`patch`** *(behavior-preserving; apply automatically unless user asked for read-only review)*: violations of the stated `Request` or `Definition of Done`, internal crashes or edge-case bugs (nulls, off-by-one, un-disposed resources, internal `CancellationToken` propagation), missing test assertions for already-agreed behavior, or dead-code removal with zero behavioral change.
- **`decision_needed`** *(mandatory HALT)*: any fix altering public APIs, DTO/wire contracts, DB schemas, or auth semantics beyond `Request`; genuine product ambiguity with two valid interpretations; edits to shared infra or agent/CI config (`AGENTS.md`, CI workflows, rules); or unresolved failures after the 2-pass cap.
- **Unrelated pre-existing bugs:** Verified bugs *caused or exposed by this change* are triaged normally. Verified *unrelated pre-existing bugs* elsewhere in the repo are **never** patched into this diff or added as new items on the current branch — list them in the final summary (and `Verification & Review`) and offer to file an ADO or GitHub issue.
- **Test-integrity rule:** Never delete, skip, or weaken an existing test assertion to force a pass. Only update an existing test when `Request` intentionally changes that behavior; if uncertain, route to `decision_needed`.

## Step 4: Patch, Re-Verify & Report

1. Unless running read-only, apply all verified `patch` findings **before** halting on any `decision_needed` finding, and re-run applicable verification checks until green.
2. Delete the temporary `{diff_file}` when done.
3. If any `decision_needed` finding remains, present only those concise options and HALT. Otherwise report patched findings, dropped noise count, post-patch check results, and any unrelated pre-existing bugs found.
