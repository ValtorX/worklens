## Shared Worklens & Engineering Standards

- **Worklens updates:** Re-run `worklens-sync` to update shared skills and rules; never hand-edit inside `<!-- worklens:start ... -->` / `<!-- worklens:end -->`.
- **Rule precedence:** Project-specific rules in `AGENTS.md` outside this managed block win whenever they are stricter or more specific (e.g., commit conventions, branch/push restrictions, test policies), without weakening core safety invariants (secrets, destructive git, no AI attribution).
- **Work records:** Track planned, active, and completed branch work in `docs/work/YYYY-MM-DD-<branch-slug>/01-<slug>.md` (normalized `/` to `-`, optional `00-overview.md`) and work with no branch yet or waiting items in `docs/work/_backlog/<slug>.md`. External trackers (Azure DevOps / GitHub Issues) are optional.
- **Verification & review:** Run real verification checks before claiming done. Fix every verified bug encountered during work (including pre-existing ones), never deferring it to an issue or backlog; stop and ask only when the fix requires a contract, API, schema, auth, or policy-restricted decision.
- **Git safety & hygiene:**
  - Never run destructive git commands (`git clean`, `git reset --hard`, `git checkout .`) or force-push; use `git stash` instead.
  - Never commit or push code, test, build, or CI changes directly to protected branches (`main`, `master`, `develop`). Strictly non-code updates (`docs/`, `README.md`, `AGENTS.md`, synced `.agents/`) may be committed and pushed directly on `main` (fall back to a feature branch if remote branch protection blocks it).
  - Pushing feature branches is allowed. Always ask the user before opening a pull request to merge into a protected branch — and permission to open a PR is not permission to merge it.
  - Commit messages and PR titles/descriptions must carry no AI attribution (no `Co-Authored-By` trailer for a model or agent, no model/harness name, no "Generated with ..." line).
- **Secrets:** Never commit a secret (PAT, password, token, client secret, or connection string with credentials).
- **Toolchain:** Repos synced with `worklens-sync` have `git` and `uv` on `PATH`, with Python 3.12 available via `uv`; use `uv run --no-project --python 3.12 python -B ...` for ad-hoc Python tasks instead of assuming a system `python` binary (and avoid leaving `__pycache__`).
- **Git worktrees:** On Windows, pass `git -c core.longpaths=true worktree add <path> <rev>` and set `git config core.longpaths true` inside the worktree. Run `worklens-sync` in new worktrees (except a nested `docs/work/`) when `worklens` is not tracked there.
