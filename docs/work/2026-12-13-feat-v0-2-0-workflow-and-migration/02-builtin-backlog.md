---
id: "02"
type: feature
status: planned
created: 2026-12-13
---

# Built-In Worklens Backlog (`docs/work/_backlog/`)

## Request
- **Asked:** Add a tracker-independent built-in backlog at `docs/work/_backlog/<slug>.md` (supporting `status: open` and `status: waiting`), update `work-plan`, `work-build`, `rules/agents-rules.md`, and `README.md`, and keep backlog format/rules in one shared reference file loaded only when the backlog is used.
- **Clarified:**
  - Store the shared reference at `skills/work-plan/references/backlog.md` and link it from `skills/work-build/SKILL.md` via `../work-plan/references/backlog.md`, extending `installer/maintain.py` to validate cross-skill relative links.
  - Only the user (or an agent explicitly asked/approved by the user) may add backlog items; agents must never defer verified bugs into `_backlog/`.
  - Check local and remote branches for an existing record with the same slug before starting a backlog item.
  - Confirm `batch-mode.md` and `azure-devops-sync` never pick up `_backlog/`.
- **Out of scope:** Syncing `_backlog/` items to Azure DevOps.

## Definition of Done
- [ ] `skills/work-plan/references/backlog.md` defines the exact frontmatter, sections, `open`/`waiting` lifecycle, move-on-start, drop rules, protected-branch/ignored-folder/public-repo notes, and branch-collision check.
- [ ] `work-plan` supports saving, listing, and starting backlog items without requiring a branch or tracker; `work-build` accepts a backlog item as target, checks branch collisions, creates the branch, moves the file, and builds.
- [ ] No file in `rules/`, `skills/`, `migration/`, or `README.md` says an external tracker is required for the backlog.
- [ ] `installer/maintain.py` validates cross-skill relative links (`../<skill>/references/...`) and tests confirm `azure-devops-sync` skips `docs/work/_backlog/`.
- [ ] Scratch-repo trials verify saving, listing, starting (single file moved), collision detection across branches, and that bugs are never deferred to `_backlog/`.

## What Was Done & Why

## Verification & Review
