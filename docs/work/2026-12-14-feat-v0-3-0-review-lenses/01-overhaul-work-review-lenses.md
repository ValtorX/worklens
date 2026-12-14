---
id: "01"
type: feature
status: planned
created: 2026-12-14
---

# `v0.3.0` Overhaul `work-review` Lenses and Add Post-Batch Whole-Branch Review

## Request
- **Asked:** Explore and implement improvements to make `work-review` lenses both simpler (without losing value) and stronger at catching subtle defects that external PR reviewers like CodeRabbit currently catch after `work-review` passes cleanly.
- **Clarified:**
  - **Consolidate 5 lenses into 4 non-overlapping lenses** under `skills/work-review/references/` (removing retired `edge-case-claims.md`, `verification-gap.md`, `runtime-concurrency-data.md`, and `security-compat.md`), linked via relative Markdown links (`references/...`) in `skills/work-review/SKILL.md` so `installer/maintain.py check` validates every lens path:
    1. `correctness-adversarial.md` *(always on, zero prose, single-step)* — hunk-by-hunk adversarial falsification across **all** file types (code, scripts, CI, configs, procedural Markdown/skills): control-flow/boundary/condition-ordering bugs, implicit enum/state gaps, partial-state and mid-flight failure/re-entry bugs, platform/shell/tool semantics, deletion regressions, and **two-way cross-file impact** (callees, callers, and sibling files/rules sharing invariants).
    2. `verification-tests.md` *(always on)* — owns **all** test auditing in one place (removing overlap with `intent-simplicity.md`): strict extend-first anti-test-bloat, `{removed_tests}` and `AGENTS.md` opt-out checks, new/edited test assertion portability/tautology/flakiness checks, and coverage scoped to `Definition of Done` + fixed bugs + new high-risk safety/guardrail branches added in the diff (always extend-first, never requesting internal unit tests).
    3. `intent-simplicity.md` *(always on, slimmed down)* — drops test auditing; checks `{request}` (`Request`, `Definition of Done`, `Out of scope`), `{fixed_older_bugs}`, and optional `{claims}` (for standalone PR/branch reviews, removing the 2-step round-trip); verifies **cross-file rule/doc consistency and factual/numeric claims** in touched docs/configs (e.g., `README.md` tables, CLI flags); and flags speculative abstractions, duplicated repo helpers, and dead/defensive bloat.
    4. `risk-and-compat.md` *(conditional)* — merges runtime/concurrency/data and security/compatibility with **broadened triggers** covering async/threading/locks, DI/shared mutable state, DB/ORM/SQL/transactions/migrations, multi-step state mutations/atomicity, resource/handle/I/O lifetimes, HTTP endpoints/auth/policies/query filters, external calls, shell/subprocess/CLI quoting or git/destructive ops, filesystem/path/symlink ops, config/secrets/PII/public-remote data exposure, and wire/DTO/CLI/config/schema/cross-platform contracts (retaining `.NET` DI/EF Core specifics when `.cs` files are touched). Step 2 passes the **matched trigger domain(s)** inline so the lens stays focused without attention dilution.
  - **Diff sizing (no fast-path + cross-file-aware sharding):** Remove the `< ~50 line` single-agent fast-path completely so all 3 always-on lenses always run in parallel (plus `risk-and-compat.md` when triggered). On large diffs (`> 6` changed files or `> ~300` changed lines), shard **only** `correctness-adversarial.md` into 2–4 parallel workers by coherent file group; every shard receives the full `{diff_file}` and read-only repo access (preserving cross-file visibility) while exhaustively tracing its disjoint assigned file list.
  - **Deterministic checks & read-only lenses:** Keep all lens subagents 100% read-only (enforced by the working-tree SHA-256 mutation guard), add zero-dependency `git diff --check` in `work-review` Step 1, and allow top-level Step 3 triage during standalone reviews to run repo-configured read-only checks from `AGENTS.md` (when present) to settle uncertain findings.
  - **Whole-branch integration review in `skills/work-build/references/batch-mode.md`:** After the final pending slice commits (only when ≥ 2 completed slices exist in the branch folder), run **1** whole-branch `work-review` pass against `<base>..HEAD` (`git merge-base HEAD <base-branch>` or the pre-batch starting commit, excluding `docs/work/`). Apply and re-verify safe `patch` fixes into **one** clean attribution-free follow-up commit (never amending prior slice commits), log a short `## Whole-Branch Review` note in `00-overview.md` (or the final slice's `Verification & Review` if no `00-overview.md` exists, committed in the repo owning `docs/work/` per `nested-work-repo.md` when nested), and HALT on any `decision_needed` finding or failed post-patch verification without altering completed slice statuses.
  - **Release & footprint update:** Bump `manifest.toml` to `0.3.0`, update `README.md` lens summary and LF-normalized measured footprint table (comparing against `v0.2.5` baseline: 13 core-kit files / 425 lines / 52,922 LF bytes / ~13,231 est. tokens; per-lens 20–27 lines / 2,009–3,157 LF bytes / ~503–790 est. tokens), and run local dogfood self-sync.
- **Out of scope:**
  - Bundling, installing, or assuming external linters (`ruff`, `shellcheck`, `markdownlint`, etc.) inside `worklens`.
  - Including `docs/work/` inside `{diff_file}` during `work-build` reviews.
  - Changing `installer/install.py`, `bootstrap/worklens-sync.cmd`, or `azure-devops-sync` behavior.

## Definition of Done
- [ ] `skills/work-review/references/` contains exactly the 4 redesigned lenses (`correctness-adversarial.md`, `verification-tests.md`, `intent-simplicity.md`, `risk-and-compat.md`), with the 4 retired files (`edge-case-claims.md`, `verification-gap.md`, `runtime-concurrency-data.md`, `security-compat.md`) removed, and `skills/work-review/SKILL.md` links all 4 via relative Markdown links (`references/...`) with no fast-path, large-diff sharding, inline matched trigger domains, `git diff --check`, and standalone Step 3 check guidance.
- [ ] `skills/work-build/references/batch-mode.md` specifies the 1-pass post-batch whole-branch integration review, clean follow-up commit, `docs/work/` logging (including nested `docs/work/` ownership handling), and `decision_needed` / failed-reverify halt behavior.
- [ ] Blind historical replay benchmark executes against isolated temporary checkouts at `a803c61` (PR #8 pre-CodeRabbit) and `28814f8` (PR #6 pre-CodeRabbit) with zero future git history and excluding `docs/work/`, demonstrating catch of the majority of CodeRabbit's verified findings on both commits (including `risk-and-compat.md` triggering and large-diff sharding running on `28814f8`), with catch rate and dropped false-positive/noise count recorded in `Verification & Review`.
- [ ] Before → after LF-normalized instruction footprint (per-lens and core-kit files, lines, LF bytes, est. tokens vs. `v0.2.5` baseline) is measured and recorded in `README.md` and `Verification & Review`, `manifest.toml` is bumped to `0.3.0`, `README.md` lens summary is updated, and local dogfood self-sync updates `.agents/` and `AGENTS.md` cleanly.
- [ ] All three verification commands pass with zero errors:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why

## Verification & Review
