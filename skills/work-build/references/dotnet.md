# .NET Build & Definition-of-Done Conventions

Loaded only in repositories containing `*.sln` or `*.csproj`.

- **Minimal high-level tests (no test sprawl):** Follow `work-build`'s 4-step order: find the existing high-level behavioral test (`WebApplicationFactory`, integration/API test, or Reqnroll `.feature` scenario) that runs the path, add nothing if it already fails without the change, otherwise extend it (`[Theory]` / `[InlineData]` row, step, or assertion), and add one new high-level test only if none can reasonably be extended. Reserve unit tests strictly for pure, complex algorithms/calculations. When changing code with a passing lower-level unit test whose exact outcomes and edge cases are already asserted by a named high-level test (after reading both), remove the redundant test unless `AGENTS.md` opts out. Keep internal architecture free to refactor.
- **Fast inner loop, full final gate:** Filter tests during iteration (`dotnet test --filter ...`) and run the full relevant test project/solution before finishing and after review patches.
- **Runtime hygiene:**
  - Propagate `CancellationToken` through async call chains; never block async code with `.Result` or `.Wait()`, and avoid `async void`.
  - Respect DI lifetimes (never inject scoped services like `DbContext` into singletons) and dispose `IDisposable` / `IAsyncDisposable` resources cleanly (use `IHttpClientFactory`, not ad-hoc `new HttpClient()`).
  - Avoid N+1 queries, unbounded `ToListAsync()` on user-facing lists, and partial multi-write updates without a transaction or concurrency check.
  - Honor nullable annotations — fix nullability honestly instead of suppressing with `!`.
