# .NET Build & Definition-of-Done Conventions

Loaded only in repositories containing `*.sln` or `*.csproj`.

- **Boundary tests as DoD (no test sprawl):** Write the minimum high-level behavioral tests (`WebApplicationFactory`, integration/API tests, or Reqnroll `.feature` scenarios if the repo already uses Reqnroll) needed to prove the contract. Do not add mock-heavy unit tests for internal services/handlers already exercised at the boundary; reserve unit tests strictly for pure, complex algorithms/calculations, and extend `[Theory]` / `[InlineData]` cases before adding new test methods or files. Keep internal architecture free to refactor.
- **Fast inner loop, full final gate:** Filter tests during iteration (`dotnet test --filter ...`) and run the full relevant test project/solution before finishing and after review patches.
- **Runtime hygiene:**
  - Propagate `CancellationToken` through async call chains; never block async code with `.Result` or `.Wait()`, and avoid `async void`.
  - Respect DI lifetimes (never inject scoped services like `DbContext` into singletons) and dispose `IDisposable` / `IAsyncDisposable` resources cleanly (use `IHttpClientFactory`, not ad-hoc `new HttpClient()`).
  - Avoid N+1 queries, unbounded `ToListAsync()` on user-facing lists, and partial multi-write updates without a transaction or concurrency check.
  - Honor nullable annotations — fix nullability honestly instead of suppressing with `!`.
