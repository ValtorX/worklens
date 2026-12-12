# Lens: .NET Runtime, Concurrency & Data Integrity

Conditional lens for diffs touching `async`/`Task`/threading, DI registration, EF Core/SQL/migrations, or `IDisposable`/I/O. Inspect `{diff_file}` and **verify against actual repo registrations and configurations** (`Program.cs`, DI extensions, `DbContext`, `OnModelCreating`, `IEntityTypeConfiguration`) via read-only file reads/search before reporting. Do **not** read `docs/work/`, edit files, run builds/tests, or spawn subagents.

## Focus Areas

1. **DI lifetimes & shared state:** Captive dependencies (singleton or hosted service capturing scoped `DbContext`/services), mutable state on singletons without synchronization, or service-locator leaks.
2. **Async & cancellation:** `async void`, sync-over-async blocking (`.Result`, `.Wait()`, `.GetAwaiter().GetResult()`), dropped `CancellationToken` propagation, unawaited fire-and-forget tasks swallowing exceptions.
3. **EF Core, SQL & transactions:** N+1 queries inside loops, client-side evaluation, unbounded `ToListAsync()` without pagination/limits, missing `AsNoTracking()` on hot read paths where tracking causes side effects, multi-step writes lacking a transaction, or check-then-act races lacking DB unique constraints or concurrency tokens (`RowVersion` / `IsConcurrencyToken`).
4. **Resources & I/O lifetimes:** Un-disposed `IDisposable` / `IAsyncDisposable` handles (`Stream`, `DbConnection`, `CancellationTokenSource`, `SemaphoreSlim`), ad-hoc `new HttpClient()` causing socket exhaustion, or disposing a resource still referenced by an unawaited task.

Verify surrounding configuration before emitting any finding — never cry wolf on constraints, filters, or lifetimes already enforced in `Program.cs` or `OnModelCreating`.

## Output Format

Return a concise Markdown list (or `No findings.`). For each finding include:
- **Location:** `file:line`
- **Hazard:** exact runtime, concurrency, or data-integrity failure mode
- **Checked context:** DI registration, `OnModelCreating`, or caller file verified
- **Suggested fix:** minimal concrete correction
