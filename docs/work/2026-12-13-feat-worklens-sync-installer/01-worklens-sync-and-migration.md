---
id: "01"
type: feature
status: planned
created: 2026-12-13
---

# Build worklens-sync bootstrapper, installer, and BMad migration

## Request
- **Asked:** Implement Stage 3 of `worklens`: `manifest.toml`, zero-admin Windows `bootstrap/worklens-sync.cmd`, stdlib-only `installer/install.py`, conditional `migration/work-migrate-bmad/SKILL.md`, `installer/maintain.py`, `.github/workflows/release.yml`, and comprehensive installer/bootstrapper unit tests.
- **Clarified:**
  - Zero tracked state files in target repos: managed skills + `retired_skills` come from `manifest.toml`; machine-local sync metadata lives in `%USERPROFILE%\.worklens\registry.json` (avoiding Windows MSIX `%LOCALAPPDATA%` virtualization).
  - PortableGit installs to `%USERPROFILE%\.local\PortableGit` (shared with `bmad-sync.cmd` so existing PortableGit installs are reused cleanly).
  - `bootstrap/worklens-sync.cmd` defaults to latest `v*` release tag (falling back to `main` if no tag exists yet) with `--ref <tag|branch>` / `WORKLENS_REF` opt-in, SHA-256 verified `uv` and PortableGit, PowerShell .NET User `PATH` updates (never `setx`), and zero Git-reserved env vars.
  - `installer/install.py` supports `bootstrap`, `install` (default), `update-all`, `doctor`, `uninstall`; `committed` (default) and `local` (`--local-rules agents|none`, no legacy `.github/instructions/` fallback); stamps `<!-- worklens:start vX.Y.Z -->` / `<!-- worklens:end -->` in `AGENTS.md` with downgrade refusal unless `--force`; infers `committed` on fresh clones from `git ls-files`; never touches, creates, or git-ignores `.claude/` or `CLAUDE.md`; never overwrites unmanaged project skills or `docs/work/`.
  - Automatic BMad detection & migration (interactive `[Y/n]` prompt; non-interactive safe-by-default unless `--from-bmad`): removes only BMad-managed skills (`bmad*`, `bmod-*`), replaces `<!-- bmad-template:start/end -->` with versioned `worklens` markers, unwraps `<!-- bmad:context -->` to preserve accumulated repo context, performs a **mandatory verified external backup** of all `_bmad/custom/` to `%USERPROFILE%\.worklens\backups\<repo>-<timestamp>\` before deleting `_bmad/`, cleans `# >>> bmad-template` in `.git/info/exclude` and legacy `.github/instructions/bmad-template.instructions.md`, never touches `_bmad-output/`, and conditionally installs `.agents/skills/work-migrate-bmad/` only when `_bmad-output/` or backed-up `_bmad/custom/` exists.
  - `migration/work-migrate-bmad/SKILL.md` guides distilling backed-up custom project rules into `AGENTS.md`, running ADO ID backfill, migrating only in-progress BMad work that already has a feature branch, and self-cleaning `.agents/skills/work-migrate-bmad/`.
- **Out of scope:**
  - Publishing the first GitHub Release / tagging `v0.1.0` (performed after PR review and merge).

## Definition of Done
- [ ] `manifest.toml` declares repo metadata, semver `version`, pinned `uv` / `python` / `PortableGit` toolchain hashes, managed `skills`, and `retired_skills`.
- [ ] `bootstrap/worklens-sync.cmd` bootstraps `uv`, `PortableGit`, `Python 3.12`, release-tag checkout (`--ref` override), and hands off to `installer/install.py` with zero admin rights and zero Git-reserved env vars.
- [ ] `installer/install.py` implements `bootstrap`, `install`, `update-all`, `doctor`, `uninstall`, `committed`/`local` modes, fresh-clone mode inference, versioned `AGENTS.md` downgrade guard, zero `.claude/` touching, and automatic BMad detection + verified external `_bmad/custom/` backup + migration.
- [ ] `migration/work-migrate-bmad/SKILL.md` provides the conditional, self-cleaning BMad migration guide aligned with "ADO is the backlog".
- [ ] `installer/maintain.py check` validates `manifest.toml` ↔ `bootstrap/worklens-sync.cmd` pins, managed skills frontmatter, `rules/agents-rules.md`, `LICENSE`, `AGENTS.md` managed block, dogfood sync, and absence of secrets/stale refs, and exits `0`.
- [ ] `.github/workflows/release.yml` runs `maintain.py check` + both unit test suites on push/PR and publishes `worklens-sync.cmd` on `v*` tag releases.
- [ ] `installer/tests/test_installer.py` passes with zero failures, covering `committed`/`local` installs, fresh-clone mode inference, `retired_skills` cleanup, version downgrade refusal/`--force`, unmanaged skill preservation, `AGENTS.md` markers, zero `.claude` tampering, `uninstall`, `doctor`, and full BMad auto-detection + verified external backup + `<!-- bmad:context -->` unwrapping + `_bmad-output/` & `_bmad-output/.git` safety.

## What Was Done & Why

## Verification & Review
