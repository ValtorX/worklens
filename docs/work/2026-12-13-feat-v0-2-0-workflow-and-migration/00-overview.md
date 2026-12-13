---
created: 2026-12-13
---

# Feature Overview: `v0.2.0` Workflow Hardening, Built-In Backlog & BMad Migration

## Request
Evolve `worklens` after its first real-world BMad migration so that:
1. Verified bugs discovered during work (including pre-existing ones) are fixed rather than deferred to issues.
2. Test output stays minimal via a strict high-level test order, extend-first Red → Green for bugs, DoD-scoped verification auditing, and safe redundant-test removal.
3. `worklens` ships a tracker-independent built-in backlog under `docs/work/_backlog/`.
4. `work-migrate-bmad` inventories and migrates all open BMad work (unstarted, in-progress, waiting), audits rule conflicts/losses in `AGENTS.md`, and is automatically refreshed by `worklens-sync` on already-migrated repos.
5. Bump `manifest.toml` to `0.2.0` for release.

## Shared Out of Scope
- Changing `azure-devops-sync` to sync `_backlog/` items (future optional enhancement; verify it continues to skip `_backlog/`).
- Auditing untouched parts of a repository for bugs or redundant tests outside the active change.
- Deleting `_bmad-output/` automatically.

## Ordered Slices
1. [01-fix-older-bugs-and-fewer-tests.md](01-fix-older-bugs-and-fewer-tests.md) — Sections 1 & 2: fix verified bugs regardless of age + minimal high-level testing and safe redundant-test removal.
2. [02-builtin-backlog.md](02-builtin-backlog.md) — Section 4: `docs/work/_backlog/` format, shared reference, `work-plan` & `work-build` support, cross-skill link validation.
3. [03-bmad-migration-and-v0-2-0.md](03-bmad-migration-and-v0-2-0.md) — Section 3 + release prep: full `work-migrate-bmad` inventory/migration/rule-audit workflow, `installer/install.py` helper refresh + tests, `manifest.toml` `0.2.0` bump, `README.md` updates, and scratch-repo trials.
