# Lens: Runtime, Concurrency & Data Integrity

Conditional lens for diffs touching async/threading/locks, DI or shared mutable state, DB/ORM/SQL/transactions/migrations, or resource/handle/I/O lifetimes. Inspect `{diff_file}` and **verify against actual repo setup and configurations** (e.g., DI registrations/`Program.cs`, ORM/`DbContext`/`OnModelCreating`/schema definitions, lifecycle hooks, callers) via read-only file reads/search before reporting. Do **not** read `docs/work/`, edit files, run builds/tests, or spawn subagents.

## Focus Areas

1. **Concurrency, locks & async/cancellation:** Data races on shared mutable state, lock ordering or blocking I/O held under a lock, dropped `CancellationToken`/timeout propagation, `async void` or sync-over-async deadlocks (`.Result`/`.Wait()`), unawaited fire-and-forget tasks swallowing exceptions, or background threads/loops that leak when subscribers drop to zero or on shutdown.
2. **Transactions & data integrity:** Post-commit side effects or wakeups firing before commit (or on rollback), multi-step writes lacking an atomic transaction, check-then-act races lacking DB unique constraints or optimistic concurrency tokens, N+1 queries inside loops, client-side evaluation, or unbounded queries without pagination/limits.
3. **Resource & handle lifetimes:** Un-disposed or leaked resources (`Stream`, DB connections, HTTP clients/pools, locks, thread-local handles without cleanup on thread exit), socket/pool exhaustion (e.g., ad-hoc `new HttpClient()` or unpooled clients in hot loops), or closing/disposing a resource still used by an active worker/task.
4. **.NET specifics (when `.cs` files are touched):** Captive DI dependencies (singleton or hosted service capturing scoped `DbContext`/services), missing `AsNoTracking()` where tracking causes side effects, and missing `IAsyncDisposable` disposal.

Verify surrounding configuration before emitting any finding — never cry wolf on constraints, filters, or lifetimes already enforced elsewhere in the repo.

## Output Format

Return a concise Markdown list (or `No findings.`). For each finding include:
- **Location:** `file:line`
- **Hazard:** exact runtime, concurrency, or data-integrity failure mode
- **Checked context:** DI/ORM/lifecycle config or caller file verified
- **Suggested fix:** minimal concrete correction
