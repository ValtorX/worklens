---
id: "01"
type: chore
status: done
created: 2026-12-23
---

# Prepare v0.6.0

## Request
- **Asked:** Release the new version after merging review depths, merge approval and the installer fixes in PR #22.
- **Out of scope:** Toolchain or release workflow changes.

## Definition of Done
- [x] Manifest, synced rules marker and README footprint heading agree on v0.6.0.
- [x] Maintenance and both local test suites pass before tagging.

## What Was Done & Why
- Selected a minor release because reviews gain a second depth and one approval now covers the whole merge.
- Updated the manifest, ran local self-sync and checked the footprint table against LF-normalized instruction files.

## Verification & Review
- `installer\maintain.py check` passed.
- Installer tests passed 9/9.
- Azure DevOps sync tests passed 12/12.
- No `work-review` run: the change only updates version strings.
