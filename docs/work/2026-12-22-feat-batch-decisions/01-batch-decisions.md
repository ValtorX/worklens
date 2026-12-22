---
id: "01"
type: feature
status: done
created: 2026-12-22
---

# Batch autonomy and upfront authorization

## Request
- **Asked:** Let batch mode choose and implement its recommendations without waiting for human input on ordinary decisions. Surface foreseeable human gates before starting so the human can approve operations such as all merges for the batch. At completion, clearly explain every decision and ask which choices to change, then implement the requested revisions in code.
- **Clarified:** Favor uninterrupted progress even at the cost of later rework. Include locally reversible API, wire contract, schema and authentication changes within scope. Honor deliberate gates. Batch-wide approvals survive resumes, cover only the authorized work and expire at completion. If permission is withheld, continue independent work.
- **Out of scope:** Changing single-item execution or work-plan confirmation, bypassing repository protections or mandatory external approvals, adding a configuration system or permanent authorization.

## Definition of Done
- [x] Before execution, inspect all planned slices and present one consolidated request for foreseeable gates, including restricted or irreversible operations, required credentials through secure channels, and separate PR creation and merge permissions. Ask only for applicable permissions. Approval alone does not schedule an operation.
- [x] Explicit approval can cover all applicable operations of a specified kind in this batch, including every planned merge subject to required checks and protections. Preserve the scope and responses across resumes without recording credentials. Never infer merge permission from PR approval, extend approval to unrelated work, or reuse it after completion.
- [x] Withheld merge permission leaves merges pending while independent implementation, verification, review and commits continue. Report outstanding actions. Stop before any uncovered mandatory operation, including newly discovered gates, and wait for human input when further progress depends on it.
- [x] During batch builds, patching, slice review and whole-branch integration review, resolve ordinary ambiguity by implementing the recommended in-scope, locally reversible option, including contract, schema and auth decisions. Workers and the orchestrator follow consistent rules. Explicit checkpoints, missing prerequisites, unresolved verification failures and review limits remain effective.
- [x] Record each autonomous decision, affected slices, rationale, consequences and alternatives so interrupted batches retain earlier choices. Distinguish recommendations from human authorization.
- [x] At completion present a prominent numbered list of all autonomous decisions with those details and explicitly ask which to change. Clearly indicate when no decisions were needed.
- [x] For requested revisions, update affected code and tests, re-verify, review, update records and make follow-up commits. For merged work use corrective PRs with applicable fresh authorization. Preserve prior history.
- [x] Check scenarios covering a resumed batch, declined and unexpected gates, reversible contract changes, post-merge revisions and unchanged single-item behavior. Align canonical skills, shared rules and documentation, then run local self-sync.
- [x] `uv run --no-project --python 3.12 installer\maintain.py check` passes.
- [x] `uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v` passes.
- [x] `uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v` passes.

## What Was Done & Why
- Centralized batch choices and gate handling in the batch reference. Workers report recommendations to the coordinator and standalone review keeps its existing stop rules.
- Kept grants and the numbered log in checkout-local Git metadata to avoid publishing authorization details through synced work records. Verify authority on resume and expire it at completion.
- Isolate paused code before independent work. Revisions follow normal build and review with fresh permissions for corrective PRs.

## Verification & Review
- Ran `uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .`. The three exact commands above passed after review fixes (maintenance check, 9 installer tests and 12 sync tests). `git diff HEAD --check` passed.
- Two review passes covered correctness, intent, verification and risk. Fixed blocked-path isolation, resume routing and metadata retention, decision-only patch dispatch, local grant storage, PR guidance and footprint measurements. The general gate rule already covers all gate-related halts. Repeating it for every review failure could conflate a failed check with an approval gate.
- Walked through installed instructions for a reversible auth choice, unexpected gate with dirty edits and an independent slice, PR approval with merge declined, one/zero pending resumes and post-merge revisions versus standalone work. No live external actions. No prompt execution harness, test changes or older bug fixes.
- PR review follow-up covered decision-only lens selection, mixed clarification and approval replies, interrupted worker decisions and report-only recovery after expiry. Traced these paths in the instructions, refreshed footprint counts and repeated local sync, maintenance and both suites (9 + 12 passed).
