---
id: "01"
type: chore
status: done
created: 2026-12-18
---

# Prepare v0.4.0

## Request
- **Asked:** Prepare the next release once the branch cleanup after PR #16 is done.
- **Out of scope:** Toolchain updates and changes to the release workflow.

## Definition of Done
- [x] The manifest, the locally synced managed rules marker, and the README footprint label agree on v0.4.0.
- [x] Maintenance and both test suites pass before tagging.

## What Was Done & Why
- Chose a minor version because the shared testing rules from PR #16 change agent behavior in every synced repo: agents may now delete more existing tests in code they touch, after moving their coverage up.
- Bumped the manifest, ran local self-sync to regenerate the managed marker, and labelled the README footprint table `v0.4.0`. Re-measuring left its numbers unchanged.

## Verification & Review
- `uv run --no-project --python 3.12 installer\maintain.py check` passed (v0.4.0).
- `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` passed 9/9.
- `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passed 12/12.
