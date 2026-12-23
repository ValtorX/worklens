# Moving Coverage Up & Removing Tests

Loaded before deleting any existing test. Applies only to tests of code changed in this work, unless the project opts out in `AGENTS.md`. Except for retired behavior, only passing tests may be deleted. Never delete, skip, or weaken a failing test to get a pass.

## Which path applies

- **The small test checks real behavior:** follow `Move, prove, delete`, even when a high-level test seems to cover it already.
- **The test proves nothing** (only exercises the compiler/framework, only copies DTOs, or only asserts a mock call count or that nothing threw): work out what behavior it was meant to protect. If there is real behavior behind it, follow `Move, prove, delete` for that behavior. Delete it with just a 1-line reason only when there is none.
- **`Request` retires the behavior:** delete its tests with a 1-line reason naming what was retired; no move or break check applies. When the behavior only changed, update the assertions instead.
- **Keep the test** when no high-level test can reasonably reach what it checks (e.g., complex pure logic, or a second check masked by an earlier one), or when a call check is itself the outcome (e.g., exactly one payment request to an external service).

## Move, prove, delete

1. **Read both tests:** the small test and the high-level test that runs the same path. Merely running the same code is not coverage. Move every outcome and edge case only the small test asserts into the high-level test, following `work-build`'s minimal high-level test order.
2. **Run the high-level test** and see it pass.
3. **Break check** — required when the small test covers authorization, secrets, concurrency/rollback, or destructive operations:
   1. Confirm the broken code can reach only disposable test resources. If not, keep the small test.
   2. Copy each file you will edit to a unique path in OS temp, outside the repo. Then break the guarded code with a small edit marked by a temporary `WORKLENS-BREAK-CHECK: <copy path>` comment.
   3. Run the high-level test on its own (the small test's failure proves nothing) and note whether it fails on the matching assertion.
   4. Reverse that exact edit by hand — never with `git checkout`, `git restore`, or `git stash`, which would also drop uncommitted work. Confirm each file matches its copy byte for byte and the high-level test passes again, then delete the copies.
   5. If the high-level test did not fail on the matching assertion, strengthen it and repeat, or keep the small test.
4. **Delete the small test.**

Never halt, hand off, review, or commit with a break in place.

## Leftover break

If changed code still carries a `WORKLENS-BREAK-CHECK: <copy path>` comment (not prose about the marker), an earlier break check was interrupted. Reverse that edit using the copy named in the marker, confirm the file matches the copy, and run the high-level test. If the copy is missing, HALT and report the file and line; never reconstruct the guard by guesswork.

## Record

For each removed test, report the covering high-level test plus the break-check result when one was required (what was broken, which assertion failed), or the 1-line reason: it protected nothing, or `Request` retired the behavior.
