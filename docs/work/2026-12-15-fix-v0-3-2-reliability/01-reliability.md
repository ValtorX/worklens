---
id: "01"
status: done
type: bug
---
# Reliability fixes for v0.3.2

## Request
Fix all six review findings and make local verification repeatable.

## Definition of Done
- [x] Prevent ambiguous create retries and conflicting discovery operations.
- [x] Protect registry data, tracked rules and migration recovery. Diagnose missing required rules.
- [x] Verify v0.3.2 twice without bytecode pollution.

## Out of scope
Publishing the release and broader refactoring.

## What Was Done & Why

- Retain rate-limit retries but stop ambiguous creates and direct users to check the parent. Reject conflicting discovery and offline modes before opening a client.
- Validate the registry before changes. Declining a tracked block update cancels installation so future updates cannot silently remove it.
- Keep the migration inventory available for rollback through skill cleanup. Check required and malformed rules in doctor.
- Use Python's -B flag for local tests and sync the v0.3.2 payload.

## Verification & Review

All six original regressions failed before their fixes and passed afterward. Extended the existing REST boundary and discovery tests for create failures and conflicting modes, local installation for decline, migration for locked skills, and doctor/update-all/uninstall for invalid registries and missing rules. All fixes share this commit. No tests removed.

Two review passes added coverage for malformed paths and modes, uninstall and shim preflight, malformed marker pairs, and truncated success and error responses. Azure calls were mocked.

Ran twice with 8 installer and 12 sync tests passing each time. Maintenance passed before and after both runs.

~~~powershell
uv run --no-project --python 3.12 installer\maintain.py check
uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v
uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v
uv run --no-project --python 3.12 installer\maintain.py check
~~~

Local self-sync and `uv run --no-project --python 3.12 installer/install.py doctor .` passed.

### PR #13 verification follow-up

Reproduced the migration test failure with a Windows 8.3 temporary path. Comparing directory identity now triggers the simulated lock even when the installer expands the alias. The test also checks the error message and restored inventory. The short-path reproduction, maintenance check and both suites (8 installer and 12 sync tests) passed locally.
