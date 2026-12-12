# Repository Instructions — `worklens`

Operational rules for AI agents maintaining `ValtorX/worklens` (lean Definition-of-Done skills, context-free review lenses, and shared rules).

## Repository structure & source of truth

- Canonical skills live under `skills/` (`work-plan`, `work-build`, `work-review`) and shared rules live in `rules/agents-rules.md`.
- **Local dogfooded skills:** `.agents/` is excluded locally via `.git/info/exclude` so the public repo stays strictly canonical with zero duplicate skill copies. Never edit `.agents/skills/` directly — edit `skills/` and re-copy into `.agents/skills/` (or re-run `worklens-sync` once Stage 3 lands).
- **Dogfooded work records:** `docs/work/` is committed directly in this repository, providing authentic examples of `worklens` records alongside real code/doc changes.
- Keep all skills and rules **100% project-agnostic** (no hardcoded organization names, project names, credentials, or personal emails) and **tool-neutral** (never reference host-specific tool names like `runSubagent`; rely only on `.agents/skills/` + `AGENTS.md`).
- Keep prompts concise and progressively disclosed — do not let `skills/work-build/SKILL.md` grow into a mega-skill; push conditional mechanics into focused `references/` files loaded only when needed.
- Never create, manage, or git-ignore `.claude/` or `CLAUDE.md`.

## Git safety & hygiene

- Never run destructive git commands (`git clean`, `git reset --hard`, `git checkout .`) or force-push; use `git stash` instead.
- Never commit or push code, script, test, build, or CI changes directly to protected branches (`main`, `master`, `develop`). Strictly non-code documentation/Markdown updates (`docs/`, `README.md`, `AGENTS.md`) may be committed and pushed directly on `main` (fall back to a feature branch if remote branch protection blocks it).
- Pushing feature branches is allowed. Always ask the user before opening a pull request to merge into a protected branch — and permission to open a PR is not permission to merge it.
- Commit messages and pull request titles/descriptions must carry no AI attribution (no `Co-Authored-By` trailer for a model or agent, no model/harness name, no "Generated with ..." line).
- Never commit a secret (PAT, password, token, client secret, or connection string with credentials).
