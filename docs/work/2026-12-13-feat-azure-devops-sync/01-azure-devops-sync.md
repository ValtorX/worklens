---
id: "01"
type: feature
status: planned
created: 2026-12-13
---

# Adapt azure-devops-sync skill for worklens docs/work

## Request
- **Asked:** Implement Stage 2 of `worklens`: adapt `azure-devops-sync` (`SKILL.md`, `scripts/sync_work_to_ado.py`, and unit tests) for `docs/work/YYYY-MM-DD-<branch-slug>/` while retaining battle-tested ADO REST, Entra/PAT/Credential Manager auth, parent field inheritance, Human Touch Hours bands, and BOM/CRLF-safe YAML frontmatter write-back.
- **Clarified:**
  - Single unified scanner over `docs/work/YYYY-MM-DD-<branch-slug>/01-*.md`..`NN-*.md` (`00-overview.md` loaded as shared context, not synced as a child unless passed via `--file`).
  - Deterministic `--current-branch` (newest matching folder) and `--branch <slug>` (fails loudly when multiple dated folders match a bare `<branch-slug>`).
  - Explicit monotonic state mapping (`planned` -> `New`, `blocked` -> `Active`, `done` -> `Resolved`); never move state backwards and never touch `Closed` or `Removed` items' state.
  - Zero ADO tag pollution: emit at most one clean `<branch-slug>` tag (or none with `--no-tags`), store `ado_sync_hash` in local YAML frontmatter alongside `ado_work_item_id`, `ado_url`, and `ado_parent_id`.
  - Crash/partial-failure duplicate guard: check existing children under the confirmed parent for a normalized title match before creating; halt unless `--link-existing` is passed.
  - Provide `--backfill-bmad-tags` support to resolve existing BMad `story-*` / `bmad-item-*` tags under a parent to ADO work item IDs ahead of Stage 3 migration.
- **Out of scope:**
  - Stage 3 `worklens-sync` bootstrapper/installer and `work-migrate-bmad` skill.
  - Modifying `ValtorX/bmad-template`'s existing `sync_stories_to_ado.py`.

## Definition of Done
- [ ] `skills/azure-devops-sync/scripts/sync_work_to_ado.py` discovers, renders, and syncs `docs/work/YYYY-MM-DD-<branch-slug>/` items using Python 3.12+ stdlib only (no third-party dependencies).
- [ ] Automated unit tests in `skills/azure-devops-sync/scripts/tests/test_sync_work_to_ado.py` pass and cover: `--discover` / `--discover --json`, `--branch` disambiguation & `--current-branch`, monotonic state mapping (never regressing `Closed` or `Removed`), zero tag pollution + `--no-tags`, local `ado_sync_hash` idempotency + BOM/CRLF-safe atomic YAML write-back, normalized title-match duplicate guard + `--link-existing`, parent create-time field inheritance + cross-project safety, `--points-only` + Human Touch Hours conversion, and `--backfill-bmad-tags`.
- [ ] `skills/azure-devops-sync/SKILL.md` documents the `worklens` workflow, safety rules, write-back commit hygiene, and verification checklist cleanly with zero hardcoded org/project/secret values.
- [ ] `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passes with zero failures and zero `__pycache__` left behind.

## What Was Done & Why

## Verification & Review
