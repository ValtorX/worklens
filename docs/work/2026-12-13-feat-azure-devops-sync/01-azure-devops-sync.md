---
id: "01"
type: feature
status: done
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
- [x] `skills/azure-devops-sync/scripts/sync_work_to_ado.py` discovers, renders, and syncs `docs/work/YYYY-MM-DD-<branch-slug>/` items using Python 3.12+ stdlib only (no third-party dependencies).
- [x] Automated unit tests in `skills/azure-devops-sync/scripts/tests/test_sync_work_to_ado.py` pass and cover: `--discover` / `--discover --json`, `--branch` disambiguation & `--current-branch`, monotonic state mapping (never regressing `Closed` or `Removed`), zero tag pollution + `--no-tags`, local `ado_sync_hash` idempotency + BOM/CRLF-safe atomic YAML write-back, normalized title-match duplicate guard + `--link-existing`, parent create-time field inheritance + cross-project safety, `--points-only` + Human Touch Hours conversion, and `--backfill-bmad-tags`.
- [x] `skills/azure-devops-sync/SKILL.md` documents the `worklens` workflow, safety rules, write-back commit hygiene, and verification checklist cleanly with zero hardcoded org/project/secret values.
- [x] `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passes with zero failures and zero `__pycache__` left behind.

## What Was Done & Why
- Adapted `skills/azure-devops-sync/scripts/sync_work_to_ado.py` from the proven ADO REST/auth/frontmatter foundation while replacing all 4 BMad parsers with a single unified `docs/work/YYYY-MM-DD-<branch-slug>/01-*.md` scanner (`00-overview.md` prepended as shared context and skipped as a child unless explicitly passed via `--file`).
- Added deterministic `--current-branch` (newest matching dated folder; errors on detached HEAD) and `--branch` / `--group` resolution (exact folder name or unique branch slug, failing loudly on ambiguous multi-date matches, with `-`-boundary 48-char truncation matching `work-plan`/`work-build`).
- Implemented monotonic state progression (`planned -> New`, `blocked -> Active`, `done -> Resolved`, never moving backwards or altering `Closed`/`Removed`/`Done` or regressing Scrum/custom active states to `New`), zero ADO tag pollution (`<branch-slug>` only or `--no-tags`, preserving manual ADO tags), and local content-only `ado_sync_hash` idempotency written atomically alongside `ado_work_item_id`, `ado_url`, and `ado_parent_id` (preserving UTF-8 BOM and CRLF/LF).
- Added a normalized title-match duplicate guard before creating unlinked children (halting unless `--link-existing` is passed, with store-wide `claimed_ids` protection against double-linking) and `--backfill-bmad-tags` to resolve legacy `story-*` / `bmad-item-*` tags (including `plan-`/`-plan` stripped slugs and `story-10.p1`) to ADO IDs ahead of Stage 3 migration.
- Authored `skills/azure-devops-sync/SKILL.md`, added 12 boundary unit tests in `skills/azure-devops-sync/scripts/tests/test_sync_work_to_ado.py`, and updated `README.md`.

## Verification & Review
- **Tests:** `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` — 12/12 passed (`0.84s`), zero `__pycache__` left behind; live smoke checks of `--discover` and `--current-branch --discover --json` passed against `docs/work/`.
- **Review Pass 1 (4 parallel read-only lenses: `edge-case-claims`, `verification-gap`, `intent-simplicity`, `security-compat`; pre/post mutation guard passed):** Patched all verified findings, including content-only `ado_sync_hash` (preventing ephemeral CLI flags from clobbering manual ADO HTML), legacy BMad `plan-`/`-plan` tag stripping & `story-10.p1` matching, `-`-boundary 48-char branch truncation, explicit `type:` precedence over `fix-` branch/slug heuristics, `--offline` requiring `--dry-run`, `--org-url` HTTPS/no-userinfo validation & `safe=""` quoting, backtick-in-link HTML attribute escaping, fence-aware `## ` section scanner, Windows UTF-8 BOM/subprocess hardening, dead-code removal, and comprehensive auth/REST/CLI/payload boundary tests.
- **Review Pass 2 (`edge-case-claims` + `security-compat`; pre/post mutation guard passed):** Caught and patched Windows cp1252/cp437 stdout `UnicodeEncodeError` via UTF-8 stdio reconfigure, store-wide `claimed_ids` seeding for filtered `--link-existing` runs, and per-reason ambiguity reporting in `--backfill-bmad-tags`. Zero open findings remaining.
