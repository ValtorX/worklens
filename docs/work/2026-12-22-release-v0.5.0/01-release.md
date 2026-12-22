---
id: "01"
type: chore
status: done
created: 2026-12-22
---

# Prepare v0.5.0

## Request
- **Asked:** Release the new version after merging batch decision handling in PR #20.
- **Out of scope:** Toolchain or release workflow changes.

## Definition of Done
- [x] Manifest, synced rules marker and README footprint heading agree on v0.5.0.
- [x] Maintenance and both local test suites pass before tagging.

## What Was Done & Why
- Selected a minor release because batches now resolve reversible choices by default and support scoped upfront permissions.
- Updated the manifest, ran local self-sync and checked the footprint table against LF-normalized instruction files.

## Verification & Review
- `uv run --no-project --python 3.12 installer\maintain.py check` passed.
- `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` passed 9/9.
- `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passed 12/12.
