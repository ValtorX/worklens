# Nested `docs/work/` Git Checkout

Loaded only when `docs/work/` exists and `git -C docs/work rev-parse --show-toplevel` succeeds and differs from the outer repository root (checked independently of `git check-ignore`, since a nested repo or linked records worktree is typically ignored by the outer repo).

## Branch, Staging & Commit Rules

- **Stay on `docs/work/`'s current branch:** Never create or switch branches inside `docs/work/`. **HALT** immediately (for both `blocked` and non-`blocked` items) if `docs/work/` is on a detached HEAD so work records are never stranded or left uncommitted.
- **Clean-tree checks (`work-build`, `batch-mode.md`, `backlog.md` Start):** Verify **both** the outer repo (excluding the nested `docs/work/` checkout entry itself) **and** nested `docs/work/` (`git -C docs/work status`, including already-staged files) have no unrelated dirty files, allowing only this work folder / freshly saved `_backlog/<slug>.md` as applicable.
- **Explicit-path commits inside `docs/work/`:** Stage only this item's paths by explicit path inside `docs/work/` (`git -C docs/work add -- <rel-path>`) and commit on `docs/work/`'s current branch — including preflight `docs: plan <branch-slug>` commits for pre-existing planned files or a moved backlog item (deferring commit message format to project conventions in `AGENTS.md` when specified). Never run `git add -f` in the outer repo for `docs/work/` paths.
- **Two-commit ordering & failure recovery (`work-build` & `batch-mode.md`):** Commit code changes in the outer repo first, then commit the finalized work record (and any uncommitted moved-from `_backlog/<slug>.md` deletion) separately inside `docs/work/`. If the outer commit succeeds but the nested commit fails (e.g., hook rejection), **HALT** (in batch mode, do **not** advance to the next slice) and recover by retrying only the nested commit for the finalized `status: done` record inside `docs/work/` without repeating the outer commit.
- **`azure-devops-sync`:** Never commits automatically; report modified frontmatter paths so they are committed inside `docs/work/` using these rules.

## Backlog Operations (`docs/work/_backlog/`)

- Run `git mv`, explicit-path staging/commits, branch-collision checks, and public-repo warnings against the nested `docs/work/` repo, and suppress local-only / no-git-history warnings.
- **Branch-collision check before moving:** From the nested repo root (or using `--full-tree`), check `git -C docs/work for-each-ref --format='%(refname:short)' refs/heads refs/remotes` + `git -C docs/work ls-tree --full-tree -r --name-only <ref> -- <work-rel-prefix>` (where `<work-rel-prefix>` is `.` when `docs/work/` is the nested repo root, or its relative path inside the nested repo). Strip `<work-rel-prefix>/` when not `.` and check for any path outside `_backlog/` matching `YYYY-MM-DD-<folder-branch-slug>/[0-9][0-9]-<slug>.md` — if another branch in the nested repo holds `<slug>`, or on a shared nested branch a matching folder belongs to another outer branch (or its flattened `<folder-branch-slug>` cannot be unambiguously attributed to the target outer branch), **HALT** and name that branch/folder.
- **Start move:** Cut or select the feature branch in the **outer** repo only (never switch branches in `docs/work/`), move `_backlog/<slug>.md` to `YYYY-MM-DD-<branch-slug>/NN-<slug>.md` using `git -C docs/work mv` when tracked (or a filesystem move when untracked, never copy), and stage both the new folder and (when it was tracked) the moved-from deletion in the same commit inside `docs/work/`.

## Unpushed Commits & Pushing

- After committing inside nested `docs/work/`, check upstream tracking status (double-quote `@{...}` so PowerShell does not parse it as a hashtable):
  - `git -C docs/work rev-parse --abbrev-ref --symbolic-full-name "@{upstream}"`
  - When an upstream is configured, check `git -C docs/work rev-list --count "@{upstream}..HEAD"`.
- In the closing message of `work-plan`, `work-build` (single and batch), and backlog operations (`save`, `start`, `drop`), explicitly report when nested `docs/work/` has unpushed commits (include the count ahead of upstream) or has **no configured upstream**.
- **Push only when permitted and never guess a remote:** Push nested `docs/work/` **only** when the user or the project's `AGENTS.md` explicitly says to, and **only** to that checkout's configured upstream using an explicit remote and refspec (`git -C docs/work push <remote> HEAD:<merge-ref>`, resolved from `branch.<name>.remote` and `branch.<name>.merge`). Never guess a remote (e.g., never default to `origin`) and never run a bare `git -C docs/work push`: a linked worktree shares remotes, `remote.pushDefault`, and `remote.<name>.push` refspecs with the outer code repository, which may be **public** or push unrelated branches.
