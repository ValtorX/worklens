# Repository Instructions — `worklens`

Operational rules for AI agents maintaining `ValtorX/worklens` (lean Definition-of-Done skills, context-free review lenses, and shared rules).

## Repository structure & source of truth

- Canonical skills live under `skills/` (`work-plan`, `work-build`, `work-review`, `azure-devops-sync`), conditional BMad migration helper lives under `migration/work-migrate-bmad/`, shared rules live in `rules/agents-rules.md`, and toolchain/payload pins live in `manifest.toml`.
- **Local dogfooded skills:** `.agents/` is excluded locally via `.git/info/exclude` so the public repo stays strictly canonical with zero duplicate skill copies. Never edit `.agents/skills/` directly — edit `skills/` and re-run local self-sync (`uv run --no-project --python 3.12 installer\install.py --template-root . --mode local --local-rules agents --non-interactive --no-shim .`).
- **Dogfooded work records:** `docs/work/` is committed directly in this repository, providing authentic examples of `worklens` records alongside real code/doc changes.
- Keep all skills and rules **100% project-agnostic** (no hardcoded organization names, project names, credentials, or personal emails) and **tool-neutral** (never reference host-specific tool names like `runSubagent`; rely only on `.agents/skills/` + `AGENTS.md`).
- Keep prompts concise and progressively disclosed — do not let `skills/work-build/SKILL.md` grow into a mega-skill; push conditional mechanics into focused `references/` files loaded only when needed.
- Never create, manage, or git-ignore `.claude/` or `CLAUDE.md`.

## Git safety & hygiene

- Never run destructive git commands (`git clean`, `git reset --hard`, `git checkout .`) or force-push; use `git stash` instead.
- Never commit or push code, script, test, build, or CI changes directly to protected branches (`main`, `master`, `develop`). Strictly non-code documentation/Markdown updates (`docs/`, `README.md`, `AGENTS.md`) may be committed and pushed directly on `main` (fall back to a feature branch if remote branch protection blocks it).
- Pushing feature branches is allowed. Always ask the user before opening a pull request to merge into a protected branch — and permission to open a PR is not permission to merge it. Separate explicit batch approvals may cover planned PRs and merges within their stated scope.
- Commit messages and pull request titles/descriptions must carry no AI attribution (no `Co-Authored-By` trailer for a model or agent, no model/harness name, no "Generated with ..." line).
- When addressing CodeRabbit (or other reviewer) findings on a pull request, reply directly to each addressed review thread citing the fix commit hash (no AI attribution) and resolve the thread once pushed.
- Never commit a secret (PAT, password, token, client secret, or connection string with credentials).

## Verification commands

Run all three after any change to skills, rules, bootstrapper, installer, or `manifest.toml`:

```powershell
uv run --no-project --python 3.12 installer\maintain.py check
uv run --no-project --python 3.12 python -B -m unittest discover -s installer\tests -v
uv run --no-project --python 3.12 python -B -m unittest discover -s skills\azure-devops-sync\scripts\tests -v
```

<!-- worklens:start v0.4.1 -->
## Shared Worklens & Engineering Standards

- **Worklens updates:** Re-run `worklens-sync` to update shared skills and rules; never hand-edit inside `<!-- worklens:start ... -->` / `<!-- worklens:end -->`.
- **Rule precedence:** Project-specific rules in `AGENTS.md` outside this managed block win whenever they are stricter or more specific (e.g., commit conventions, branch/push restrictions, test policies), without weakening core safety invariants (secrets, destructive git, no AI attribution).
- **Work records:** Track planned, active, and completed branch work in `docs/work/YYYY-MM-DD-<branch-slug>/01-<slug>.md` (normalized `/` to `-`, optional `00-overview.md`) and work with no branch yet or waiting items in `docs/work/_backlog/<slug>.md`. External trackers (Azure DevOps / GitHub Issues) are optional.
- **Verification & review:** Run real verification checks before claiming done. Fix every verified bug encountered during work (including pre-existing ones), never deferring it to an issue or backlog; stop and ask only when the fix requires a contract, API, schema, auth, or policy-restricted decision. In `work-build` batches, resolve reversible in-scope choices under the batch rules. Explicit gates and restrictions still apply.
- **Testing:** Prefer few high-level tests that assert observable outcomes through the real entry point and wiring, faking only external boundaries. Extend an existing test before adding one; use unit tests only for logic a high-level test cannot reasonably reach. In code you touch, move a small test's unique assertions up into a high-level test, then delete it, following `work-build`'s `references/test-removal.md`. Never delete, skip, or weaken a failing test to get a pass. Name tests for behavior, not tickets.
- **Git safety & hygiene:**
  - Never run destructive git commands (`git clean`, `git reset --hard`, `git checkout .`) or force-push; use `git stash` instead.
  - Never commit or push code, test, build, or CI changes directly to protected branches (`main`, `master`, `develop`). Strictly non-code updates (`docs/`, `README.md`, `AGENTS.md`, synced `.agents/`) may be committed and pushed directly on `main` (fall back to a feature branch if remote branch protection blocks it).
  - Pushing feature branches is allowed. Always ask the user before opening a pull request to merge into a protected branch — and permission to open a PR is not permission to merge it. Separate explicit batch approvals may cover planned PRs and merges within their stated scope.
  - Commit messages and PR titles/descriptions must carry no AI attribution (no `Co-Authored-By` trailer for a model or agent, no model/harness name, no "Generated with ..." line).
- **Secrets:** Never commit a secret (PAT, password, token, client secret, or connection string with credentials).
- **Toolchain:** Repos synced with `worklens-sync` have `git` and `uv` on `PATH`, with Python 3.12 available via `uv`; use `uv run --no-project --python 3.12 python -B ...` for ad-hoc Python tasks instead of assuming a system `python` binary (and avoid leaving `__pycache__`).
- **Git worktrees:** On Windows, pass `git -c core.longpaths=true worktree add <path> <rev>` and set `git config core.longpaths true` inside the worktree. Run `worklens-sync` in new worktrees (except a nested `docs/work/`) when `worklens` is not tracked there.
<!-- worklens:end -->
