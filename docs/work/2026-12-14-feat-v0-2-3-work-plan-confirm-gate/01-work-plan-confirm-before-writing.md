---
id: "01"
type: feature
status: done
created: 2026-12-14
---

# `v0.2.3` Require Summary & Confirmation Gate Before Writing in `work-plan`

## Request
- **Asked:** When `work-plan` finishes asking questions, instead of immediately creating the branch and work items, tell the user questioning is complete, present a short summary of what it plans to create, and wait for the user to agree so they can add more info or ask for another round of adversarial back-and-forth before proceeding. Ship as `v0.2.3`.
- **Clarified:**
  - Add an explicit **Confirm before writing** rule to `skills/work-plan/SKILL.md`: once there are no more questions, say so, summarize target branch, single file vs. numbered slices, key clarified decisions, out-of-scope items, and Definition of Done, and wait for explicit agreement before creating a branch, moving a backlog item, writing any work file, or committing.
  - Keep quick backlog saves in `skills/work-plan/references/backlog.md` immediate (no confirmation pause), and skip the pause only if the user explicitly tells the agent to write the plan right away.
  - Update `README.md` (`work-plan` summary and `v0.2.3` measured instruction footprint), bump `manifest.toml` to `0.2.3`, and run local dogfood self-sync (`--mode local --local-rules agents`).
- **Out of scope:**
  - Changing `work-build` (which intentionally has no "approve plan?" checkpoint).
  - Adding a confirmation pause to quick `docs/work/_backlog/` saves.

## Definition of Done
- [x] `skills/work-plan/SKILL.md` contains the **Confirm before writing** rule requiring the agent to announce it has no more questions, summarize the planned branch/files/decisions/out-of-scope/DoD, and wait for explicit agreement before creating a branch, moving a backlog item, writing work files, or committing (preserving immediate quick backlog saves and explicit write-now overrides).
- [x] `manifest.toml` is bumped to `0.2.3`, `README.md` (`work-plan` description and `v0.2.3` measured instruction footprint) is updated, and local dogfood self-sync updates `.agents/` and `AGENTS.md` cleanly.
- [x] All three verification commands pass with zero errors:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why
- Added a **Confirm before writing** rule to `skills/work-plan/SKILL.md` so once questioning ends (including 0-question flows), the agent announces it has no more questions, summarizes the planned branch, single file vs. slices, clarified decisions, out-of-scope items, and Definition of Done, and waits for explicit user agreement before creating a branch, moving a backlog item, writing work files, or committing.
- Preserved immediate saves and existing deletion confirmations for quick `_backlog/` saves and drops (in `references/backlog.md`), added the `work-plan` confirmation gate to `backlog.md` Start (keeping `work-build` immediate), and honored an explicit write-now override when the user already asked to write the plan immediately.
- Bumped `manifest.toml` to `0.2.3`, removed the obsolete Roadmap section in `README.md`, re-measured every row in the `README.md` footprint table consistently with LF-normalized UTF-8 bytes (`v0.2.3` core kit: 13 files / 424 lines / 52,645 LF bytes / ~13,162 est. tokens), and synced `.agents/` and `AGENTS.md`.

## Verification & Review
- **Tests:** Markdown/manifest-only change; 0 tests extended, 0 added, 0 removed, 0 older bugs found.
- **`work-review` & PR #8 CodeRabbit review:** Combined fast-path review returned clean (0 findings, 0 dropped noise, 0 `decision_needed`; mutation-guard digest matched). PR #8 CodeRabbit review patched 3 findings: exempted confirmed backlog drops from the plan-summary gate in `skills/work-plan/SKILL.md`, added the `work-plan` confirmation gate to Operation 3 (Start) in `skills/work-plan/references/backlog.md` (keeping `work-build` immediate), and standardized every row in `README.md`'s footprint table to LF-normalized UTF-8 bytes (`Bytes (LF)`).
- **Verification commands (with `PYTHONDONTWRITEBYTECODE=1`):**
  - `uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .` → synced `v0.2.3` cleanly
  - `uv run --no-project --python 3.12 installer\maintain.py check` → PASSED (`v0.2.3`, 4 managed skills, migration helper `work-migrate-bmad`)
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v` → 8/8 OK
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` → 12/12 OK
