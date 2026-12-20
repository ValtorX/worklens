---
id: "01"
type: chore
status: done
created: 2026-12-19
---

# Prepare v0.4.1

## Request
- **Asked:** Prepare the `v0.4.1` patch release after merging PR #18 (`feat: add subagent model-tier guidance and scoped pass-2 review`).
- **Out of scope:** Toolchain updates and changes to the release workflow.

## Definition of Done
- [x] `manifest.toml`, the locally synced `AGENTS.md` managed rules marker, and the `README.md` footprint table agree on `v0.4.1`.
- [x] Maintenance and both test suites pass before tagging.

## What Was Done & Why
- Chose a patch version (`v0.4.1`) because PR #18 refines subagent model-tier hints, pass-2 review scoping, diff-reading hygiene, and blocked-resume scope persistence without changing shared repo rules or skill contracts.
- Bumped `manifest.toml`, ran local self-sync to update the managed marker in `AGENTS.md`, and re-measured the `README.md` footprint table for `v0.4.1`.

## Verification & Review
- `uv run --no-project --python 3.12 installer\maintain.py check` passed (`v0.4.1`).
- `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` passed 9/9.
- `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passed 12/12.
