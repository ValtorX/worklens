# Lens: Security & Backwards Compatibility

Conditional lens for diffs touching HTTP endpoints/controllers, auth/policies, query filters, external HTTP calls, DTOs/serialization, config/secrets, or DB migrations. Inspect `{diff_file}` and **verify against actual repo policies and consumers** (`Program.cs` fallback auth policies, base controllers, route groups, EF global query filters, DTO/event consumers) via read-only file reads/search before reporting. Do **not** read `docs/work/`, edit files, run builds/tests, or spawn subagents.

## Focus Areas

1. **AuthN / AuthZ & tenant isolation:** Endpoints missing `[Authorize]` or policy checks (after verifying fallback policies and base controllers), IDOR or missing tenant/owner scoping on reads and mutations (after verifying EF global query filters), privilege escalation via unvalidated role/tenant inputs.
2. **Input, injection & outbound calls:** Mass assignment / over-posting (binding entities directly instead of DTOs), raw SQL or command string interpolation, path traversal, SSRF on user-supplied URLs, open redirects.
3. **Secrets & PII exposure:** Hardcoded credentials/tokens, logging secrets/auth headers/PII, leaking stack traces or sensitive internal details in API error responses.
4. **Wire & schema backwards compatibility:** Breaking REST/JSON DTO changes (renamed/removed fields, changed types/nullability), breaking event/message payloads, or unsafe DB migrations (adding non-nullable columns without defaults/backfill, dropping columns/tables still referenced by running code).

Verify surrounding middleware, global filters, and callers before emitting any finding.

## Output Format

Return a concise Markdown list (or `No findings.`). For each finding include:
- **Kind:** `security` | `compatibility`
- **Location:** `file:line`
- **Risk:** concrete exploit path, data exposure, or breaking contract change
- **Checked context:** auth policy, global filter, or consumer verified
- **Suggested fix:** minimal concrete correction
