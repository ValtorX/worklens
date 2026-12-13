---
id: "01"
type: feature
status: done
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
- [x] `manifest.toml` declares repo metadata, semver `version`, pinned `uv` / `python` / `PortableGit` toolchain hashes, managed `skills`, and `retired_skills`.
- [x] `bootstrap/worklens-sync.cmd` bootstraps `uv`, `PortableGit`, `Python 3.12`, release-tag checkout (`--ref` override), and hands off to `installer/install.py` with zero admin rights and zero Git-reserved env vars.
- [x] `installer/install.py` implements `bootstrap`, `install`, `update-all`, `doctor`, `uninstall`, `committed`/`local` modes, fresh-clone mode inference, versioned `AGENTS.md` downgrade guard, zero `.claude/` touching, and automatic BMad detection + verified external `_bmad/custom/` backup + migration.
- [x] `migration/work-migrate-bmad/SKILL.md` provides the conditional, self-cleaning BMad migration guide aligned with "ADO is the backlog".
- [x] `installer/maintain.py check` validates `manifest.toml` ↔ `bootstrap/worklens-sync.cmd` pins, managed skills frontmatter, `rules/agents-rules.md`, `LICENSE`, `AGENTS.md` managed block, dogfood sync, and absence of secrets/stale refs, and exits `0`.
- [x] `.github/workflows/release.yml` runs `maintain.py check` + both unit test suites on push/PR and publishes `worklens-sync.cmd` on `v*` tag releases.
- [x] `installer/tests/test_installer.py` passes with zero failures, covering `committed`/`local` installs, fresh-clone mode inference, `retired_skills` cleanup, version downgrade refusal/`--force`, unmanaged skill preservation, `AGENTS.md` markers, zero `.claude` tampering, `uninstall`, `doctor`, and full BMad auto-detection + verified external backup + `<!-- bmad:context -->` unwrapping + `_bmad-output/` & `_bmad-output/.git` safety.

## What Was Done & Why
- Added `manifest.toml` (v`0.1.0`, `schema_version = 1`, SHA-256 pinned `uv` + `PortableGit`, `skills`, `retired_skills`, and conditional `migration_skill`) and `.gitattributes` (`*.cmd text eol=crlf` so `cmd.exe` goto/call labels always resolve cleanly on Windows).
- Built zero-admin Windows `bootstrap/worklens-sync.cmd` using `%USERPROFILE%\.worklens` (cache/registry/backups, avoiding MSIX `%LOCALAPPDATA%` virtualization) and `%USERPROFILE%\.local\PortableGit` (shared with `bmad-sync.cmd`), defaulting to latest stable `v*` semver release tag (`-c versionsort.suffix=-`, `--prune-tags`, fallback to `origin/main` when tagless) with `--ref` override, `NoDefaultCurrentDirectoryInExePath=1` + `%SystemRoot%\System32` binary qualification, safe unquoted `set WL_ARGS=%*`, and ref allowlist validation.
- Built stdlib-only `installer/install.py` (`bootstrap`, `install`, `update-all`, `doctor`, `uninstall`) with zero tracked state files, standalone line-anchored `<!-- worklens:start vX.Y.Z -->` / `<!-- worklens:end -->` downgrade protection, fresh-clone mode inference, ancestor path confinement + leaf skill symlink compatibility, zero `.claude/` touching, and automatic BMad detection + SHA-256 verified external `_bmad/custom/` backup before `_bmad/` deletion + `<!-- bmad:context -->` unwrapping + conditional `migration/work-migrate-bmad/SKILL.md`.
- Added `installer/maintain.py` (pin parity, full-tree dogfood sync check, skill frontmatter & relative link checks, banned Git env var & SFX checks), least-privilege `.github/workflows/release.yml`, and `installer/tests/test_installer.py`.
- Updated `README.md` and `AGENTS.md` with Stage 3 Quick Start, BMad migration summary, and verification commands.

## Verification & Review
- **Suites:** `maintain.py check` PASSED (`v0.1.0`, 4 managed skills, `work-migrate-bmad`), `installer/tests` `7/7` passed (`19.1s`, including real `cmd.exe` bootstrapper tests), `skills/azure-devops-sync/scripts/tests` `12/12` passed (`1.0s`). Zero `__pycache__` directories remaining; `git diff --check` clean.
- **Review Pass 1 (4 parallel lenses: `edge-case-claims`, `verification-gap`, `intent-simplicity`, `security-compat`; mutation guard passed):** Caught and fixed `set "WL_ARGS=%*"` quote-inversion command injection, unquoted `%LATEST_TAG%`/`%WORKLENS_REF%` echo & option injection, `:uv_ready` skipping User `PATH` setup when `uv` was pre-installed, `-c versionsort.suffix=-` + `--prune-tags` for semver release tags, least-privilege CI permissions, `manifest_skills()` name validation, symlink/NTFS junction safety, shim-after-preflight ordering, unclosed `.git/info/exclude` block guard, `has_bmad_context` detection, `update-all` per-project resilience, full-tree dogfood sync check, CRLF `.gitattributes`, and full boundary test coverage.
- **Review Pass 2 (`edge-case-claims` + `security-compat`; mutation guard passed):** Caught and fixed CWD binary hijacking via `NoDefaultCurrentDirectoryInExePath=1` + `%SystemRoot%\System32` full paths, ancestor path-confinement helper vs. leaf skill symlink compatibility (so `npx skills` symlinks clean up cleanly), and resolving install mode before BMad migration. Zero open findings remaining.
