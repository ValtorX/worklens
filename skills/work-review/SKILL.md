---
name: work-review
description: Run session-context-free specialized review lenses against a diff, triage findings against actual code, and auto-patch safe verified fixes. Use standalone on uncommitted changes, a branch diff, or a PR, or automatically from work-build.
---

# Work Review

Review a diff with session-context-free read-only subagents, verify every finding against real code, auto-patch safe fixes (unless invoked read-only), and halt only for contract-changing decisions.

## Step 1: Prepare Diff, Static Check & Mutation Guard

1. Identify review scope (uncommitted diff by default, or the specified commit range / branch diff). Confirm subagents are available in this host (if not, **HALT** before writing temp files and ask the user to enable subagents or run `work-review` in a fresh chat session). Run zero-dependency whitespace and conflict-marker checks excluding `docs/work/`: `git diff --check HEAD` for uncommitted tracked changes (falling back to `git diff --cached --check` + `git diff --check` when `HEAD` is unborn) or `git diff --check <range>` for commit/branch ranges, plus — for uncommitted reviews (including unborn `HEAD`) — `git diff --no-index --check -- <null-device> <file>` (`NUL` on Windows, `/dev/null` on POSIX; non-empty output / exit `3` reports errors, never staging the file) on each untracked non-binary, non-cache file outside `docs/work/`. Keep any reported conflict-marker or whitespace errors for Step 3 triage.
2. Search changed code for a leftover `WORKLENS-BREAK-CHECK` marker. If found, follow `## Leftover break` in [../work-build/references/test-removal.md](../work-build/references/test-removal.md) first (in a read-only or committed-range review, report it as a finding instead).
3. Write the unified diff — including untracked files from `git ls-files --others --exclude-standard` for uncommitted reviews (skipping binary/cache artifacts such as `.NET` `bin/`/`obj/` and Python `__pycache__`/`.pyc`), and **excluding `docs/work/`** — to a uniquely named file in OS temp (`%TEMP%` or `$TMPDIR`), never inside the repo. Set `{diff_file}` to its absolute path.
4. Compute a pre-review working-tree content digest over `git diff HEAD` (falling back to `git diff --cached` + `git diff` when `HEAD` is unborn, and failing closed — deleting `{diff_file}` — if `git diff` exits non-zero) plus the sorted paths and SHA-256 hashes of untracked files from `git ls-files --others --exclude-standard` (skipping ignored/cache artifacts such as `bin/`, `obj/`, `__pycache__/`). After all lenses return, recompute this digest; if it changed, **HALT loudly** and report that a read-only lens mutated the working tree.

## Step 2: Launch Session-Context-Free Lenses

- Lenses **always** run in session-context-free subagents (zero build conversation history).
- Every lens gets **read-only repository access** (file read and code search) to verify surrounding invariants, and must **never** read `docs/work/`, edit files, run builds/tests, or launch nested subagents.
- Launch all selected lenses in parallel on **every** diff (no small-diff fast-path):
  - **Always on:**
    1. [references/correctness-adversarial.md](references/correctness-adversarial.md) — pass `{diff_file}` only (**zero prose**; no `{request}` or `{claims}`).
       - **Large-diff sharding:** When the diff touches `> 6` changed files or `> ~300` changed lines, shard **only** this lens into 2–4 parallel workers by disjoint coherent file groups (or disjoint hunk/line ranges when a single file accounts for `> ~300` changed lines). Give every shard the **full** `{diff_file}` and read-only repo access (preserving cross-file visibility) plus its assigned file list or hunk/line range to trace exhaustively.
    2. [references/verification-tests.md](references/verification-tests.md) — pass `{diff_file}` + inline `{request}` (`Request`, `Definition of Done`, `Out of scope`), `{fixed_older_bugs}`, and `{removed_tests}` (removed test → covering high-level test plus break-check result when required, or the 1-line reason `test-removal.md` accepts), when available.
    3. [references/intent-simplicity.md](references/intent-simplicity.md) — pass `{diff_file}` + inline `{request}`, `{fixed_older_bugs}`, and optional `{claims}` (PR/summary narrative for standalone reviews), when available.
  - **Conditional (include in parallel when diff matches any trigger domain; pass matched trigger domain(s) inline):**
    4. [references/risk-and-compat.md](references/risk-and-compat.md) — trigger whenever the diff touches:
       - **Concurrency, state & lifetimes:** async/threading/locks, DI or shared mutable state, multi-step state mutations/atomicity, or resource/handle/I/O lifetimes.
       - **Data & persistence:** DB/ORM/SQL/transactions/migrations.
       - **Security, shell, filesystem & exposure:** HTTP endpoints/controllers/auth/policies/query filters, external calls, shell/subprocess/CLI quoting or git/destructive ops, filesystem/path/symlink ops, or config/secrets/PII/public-remote data exposure.
       - **Contracts & compatibility:** public APIs, wire/DTO/serialization, CLI flags/exit codes, config/schema formats, or cross-platform contracts.

## Step 3: Evidence-Checked Triage

Wait for all lenses, verify the mutation-guard digest, delete the temporary `{diff_file}` (even if halting on a mutation-guard failure), include any `git diff --check` errors from Step 1, deduplicate findings across lenses/shards, and check **every** finding against the cited `file:line` and surrounding code before acting:

- **Drop** false positives and low-value stylistic nitpicks with 1-line evidence. If a finding would matter but is not yet proven, settle it by reading the code or running a test — during standalone reviews, top-level triage may also run repo-configured read-only checks from `AGENTS.md` (when present) to settle uncertain findings — then fix it or drop it with evidence.
- **Precedence:** **`decision_needed` always wins over `patch`** (e.g., adding `CancellationToken` to a private helper is `patch`; adding it to a public method changes the public API and is `decision_needed`).
- **`patch`** *(safe verified fixes; apply automatically unless user asked for read-only review)*: violations of `Request` or `Definition of Done`, verified bugs of any age encountered during work (caused, exposed, or pre-existing — never deferred regardless of fix size, though do not audit untouched parts of the repo), verified `git diff --check` conflict-marker or whitespace errors, missing test coverage for a `Definition of Done` item, fixed bug, or new high-risk safety/guardrail branch (preferring extending an existing high-level test), test moves or removals allowed by the test-integrity rule below (including completing the missing proof for a removed test, or restoring it), doc/config factual drift in touched files, or dead-code removal with zero behavioral change.
- **`decision_needed`** *(mandatory HALT)*: any fix altering public APIs, wire/DTO/CLI/config/schema contracts, DB schemas, or auth semantics beyond `Request`; genuine product ambiguity with two valid interpretations; edits outside `Request` to shared infra, agent/CI config (`AGENTS.md`, CI workflows, rules), or project-restricted files in `AGENTS.md`; or unresolved verified bugs/serious findings after the 2-pass cap.
- **Test-integrity rule:** Extending an existing high-level test is allowed and preferred over adding new tests. Never delete, skip, or weaken an existing test assertion to force a pass. Removing a passing lower-level test of changed code is allowed only by following [../work-build/references/test-removal.md](../work-build/references/test-removal.md), unless the project opts out in `AGENTS.md`. Run break checks only after all lenses return and the mutation guard passes, never during a read-only review.

## Step 4: Patch, Re-Verify & Report

1. Unless running read-only, apply all verified `patch` findings **before** halting on any `decision_needed` finding, and re-run applicable verification checks until green.
2. If any `decision_needed` finding remains, present only those concise options, plus any tests removed in the form `test-removal.md` requires, and HALT. Otherwise report patched findings (noting any older bugs fixed and their covering tests, and any tests removed in the form `test-removal.md` requires), dropped noise count, and post-patch check results.
