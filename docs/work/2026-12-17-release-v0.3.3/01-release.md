---
id: "01"
type: chore
status: done
created: 2026-12-17
---

# Prepare v0.3.3

## Request
- **Asked:** Release v0.3.3 with the post-pull BMad cleanup changes from PR #14.
- **Out of scope:** Toolchain updates and changes to the release workflow.

## Definition of Done
- [x] The manifest and locally synced managed rules marker agree on v0.3.3.
- [x] Maintenance and both test suites pass before tagging.

## What Was Done & Why
- Bumped the manifest and ran local self-sync to regenerate the managed marker. The release workflow checks the tag against this version before publishing the bootstrapper and checksum.

## Verification & Review
- `uv run --no-project --python 3.12 installer\maintain.py check` passed.
- `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` passed 9/9.
- `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passed 12/12.
