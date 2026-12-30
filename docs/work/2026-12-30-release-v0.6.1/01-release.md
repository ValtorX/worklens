---
id: "01"
type: chore
status: done
created: 2026-12-30
---

# Prepare v0.6.1

## Request
- **Asked:** Merge the parallel batch feature and release v0.6.1.
- **Out of scope:** Toolchain or release workflow changes.

## Definition of Done
- [x] PR #24 is merged and the manifest, synced rules marker and README footprint heading agree on v0.6.1.
- [x] Maintenance and both local test suites pass before tagging.

## What Was Done & Why
- Prepared the requested patch release from merge commit `8fa1297`. Ran local self-sync and confirmed the core kit totals of 15 files, 554 lines and 92,690 LF-normalized bytes.

## Verification & Review
- `uv run --no-project --python 3.12 installer/maintain.py check` passed.
- `uv run --no-project --python 3.12 python -B -m unittest discover -s installer/tests -v` passed 9/9.
- `uv run --no-project --python 3.12 python -B -m unittest discover -s skills/azure-devops-sync/scripts/tests -v` passed 12/12.
- Inspected the version-only diff and ran `git diff --check`.
