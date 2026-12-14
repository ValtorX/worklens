---
id: "01"
type: feature
status: done
created: 2026-12-14
---

# `v0.2.5` Document Bootstrapped `git` / `uv` / Python 3.12 Toolchain in Shared Rules

## Request
- **Asked:** Make agents aware out of the box that `worklens-sync` provisions `git`, `uv`, and Python 3.12 on `PATH`, so they can rely on them immediately (especially `uv run --no-project --python 3.12 python -B ...` on Windows without probing for a system `python` binary).
- **Clarified:**
  - Add one concise **Toolchain** bullet to `rules/agents-rules.md` covering `git`, `uv`, and Python 3.12 via `uv run --no-project --python 3.12 python -B ...` (avoiding `__pycache__`).
  - Bump `manifest.toml` to `0.2.5`, update `README.md` LF-normalized measured footprint table (`v0.2.5`), and sync `.agents/` + `AGENTS.md`.
- **Out of scope:**
  - Changing `bootstrap/worklens-sync.cmd` or `installer/install.py` toolchain provisioning behavior.

## Definition of Done
- [x] `rules/agents-rules.md` contains a concise **Toolchain** bullet informing agents that repos synced with `worklens-sync` have `git` and `uv` on `PATH` (with Python 3.12 available via `uv`) and recommending `uv run --no-project --python 3.12 python -B ...` for ad-hoc Python tasks.
- [x] `manifest.toml` is bumped to `0.2.5`, `README.md` LF-normalized footprint table is updated for `v0.2.5`, and local dogfood self-sync updates `.agents/` and `AGENTS.md` cleanly.
- [x] All three verification commands pass with zero errors:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why
- Added a concise **Toolchain** bullet to `rules/agents-rules.md` so every agent knows out of the box that repos synced with `worklens-sync` have `git` and `uv` on `PATH` with Python 3.12 available via `uv`, and to run `uv run --no-project --python 3.12 python -B ...` for ad-hoc Python tasks instead of probing for a system `python` binary (while avoiding `__pycache__`).
- Bumped `manifest.toml` to `0.2.5`, updated `README.md` LF-normalized footprint rows (`always-on`: 14 lines / 2,617 LF bytes / ~655 est. tokens; `core kit`: 425 lines / 52,922 LF bytes / ~13,231 est. tokens), and synced `.agents/` and `AGENTS.md`.

## Verification & Review
- **Tests:** Rules/README/manifest-only change; 0 tests extended, 0 added, 0 removed, 0 older bugs found.
- **`work-review`:** Combined fast-path review (`edge-case-claims`, `verification-gap`, `intent-simplicity`, mutation-guard digest matched) caught 1 wording precision issue — `worklens-sync.cmd` puts `git` and `uv` on `PATH` while Python 3.12 is provisioned via `uv` rather than guaranteed on `PATH`; patched `rules/agents-rules.md`, updated `README.md` LF bytes, and re-synced `AGENTS.md` (0 dropped noise, 0 `decision_needed`).
- **Post-patch verification commands (with `PYTHONDONTWRITEBYTECODE=1`):**
  - `uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .` → synced `v0.2.5` cleanly
  - `uv run --no-project --python 3.12 installer\maintain.py check` → PASSED (`v0.2.5`, 4 managed skills, migration helper `work-migrate-bmad`)
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v` → 8/8 OK
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` → 12/12 OK
