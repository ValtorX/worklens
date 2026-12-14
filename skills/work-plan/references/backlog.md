# Worklens Backlog (`docs/work/_backlog/`)

Loaded by `work-plan` or `work-build` only when saving, listing, starting, or dropping backlog items.

## Layout & Format

Store one file per item at `docs/work/_backlog/<slug>.md` (48-char cap on `<slug>` at `-` boundaries, no numeric prefix, no index file):

```markdown
---
type: feature        # feature | bug | chore
status: open         # open | waiting
created: YYYY-MM-DD
priority: normal     # optional: high | normal | low
---

# <Short Title>

## Request
- **Asked:** <what is wanted, and why>
- **Known:** <facts, files and links that save the next person time; omit if none>
- **Waiting on:** <who or what, and what to do after; only with `status: waiting`>

## Definition of Done
- [ ] <rough is fine; `work-plan` or `work-build` settles it>
```

Preserve optional tracker metadata (`ado_work_item_id`, `ado_url`, `ado_parent_id`) in frontmatter when present.

## Ownership & Scope Rules

- **Who may add:** Only the user, or an agent explicitly asked or approved by the user. Never defer verified bugs or review findings into `_backlog/` — verified bugs are fixed in the same work.
- **No external tracker required:** `docs/work/_backlog/` works offline with git alone; external trackers (Azure DevOps, GitHub Issues) are optional.
- **Owning repository (`docs/work/`):** First check whether `docs/work/` (when present) is its own Git work tree (`git -C docs/work rev-parse --show-toplevel` differs from the outer repo root, independently of `git check-ignore`). Otherwise check whether `docs/work/` is git-ignored (`git check-ignore -q docs/work`):
  - **Nested `docs/work/` Git checkout:** Run `git mv`, staging/commits (by explicit path inside `docs/work/` on its current branch — never create/switch branches in `docs/work/`; HALT if `docs/work/` is on a detached HEAD; never `git add -f` in the outer repo), branch-collision checks, and public-repo warnings against the nested `docs/work/` repo, and suppress local-only / no-git-history warnings.
  - **Tracked in outer repo (not nested and not git-ignored):** Outer repo owns `docs/work/`.
  - **Untracked local-only (not nested and git-ignored):** Never `git add -f`; apply local-only / no-git-history warnings below.

## Operations

1. **Save an item (`open` or `waiting`):**
   - Needs no new branch and no full elicitation round; capture what the user gave, inspect only what is needed for `Known:`, and write `docs/work/_backlog/<slug>.md`.
   - For finished work that still depends on someone else, keep its branch work record `status: done` and create a `status: waiting` item in `_backlog/` describing what it waits on and what to do afterwards.
   - **Commit vs. local-only:** When `docs/work/` is owned by a Git repo (outer repo or nested `docs/work/` checkout), stage only `_backlog/<slug>.md` by explicit path in that owning repo and commit cleanly (e.g., `docs: add backlog item <slug>`, deferring to project commit conventions in `AGENTS.md` when specified — allowed directly on `main` in the outer repo as a doc update unless project rules or remote branch protection forbid it, or on `docs/work/`'s current branch if nested; HALT if `docs/work/` is detached). When `docs/work/` is git-ignored and not its own Git repo, leave the file unstaged (never `git add -f`) and report a local-only save.
   - **First-save warnings:**
     - If `docs/work/` is git-ignored and **not** its own Git repo, tell the user the first time an item is saved that the backlog exists only on this machine unless stored elsewhere (never `git add -f`).
     - If the repo that owns `docs/work/` is public (skip this check when offline / no remote exists), tell the user the first time an item is saved that backlog notes will be public (omit secrets and private data).
2. **List items:** Read `docs/work/_backlog/*.md` and report slug, status (`open` / `waiting`), priority (if set), title, and `Waiting on:` (for `waiting` items).
3. **Start an item (move, never copy):**
   - **Clean-tree & branch-collision check first (before moving):** Verify **both** the outer repo (excluding the nested `docs/work/` checkout entry itself when nested) **and** nested `docs/work/` (via its own `git -C docs/work status`, also verifying it is not on a detached HEAD) have no unrelated dirty files, allowing only the selected `docs/work/_backlog/<slug>.md` if freshly saved. From the root of the repo that owns `docs/work/` (or using `--full-tree`), check live local and remote branch tips (`git for-each-ref --format='%(refname:short)' refs/heads refs/remotes` + `git ls-tree --full-tree -r --name-only <ref> -- <work-rel-prefix>`, where `<work-rel-prefix>` is `docs/work` in the outer repo, `.` when the nested repo root is `docs/work/`, or `docs/work/`'s relative path inside the nested repo). Strip `<work-rel-prefix>/` when not `.` (or include it in the pattern) and check for any path outside `_backlog/` matching `YYYY-MM-DD-<folder-branch-slug>/[0-9][0-9]-<slug>.md` — if another branch in the owning repo already holds `<slug>`, or (on a shared nested `docs/work/` branch) a matching folder belongs to another outer branch or its flattened `<folder-branch-slug>` cannot be unambiguously attributed to the target outer branch, **HALT** and name that branch/folder.
   - **Branch selection & safe move:** Create or use the feature branch (`feat/<slug>`, `fix/<slug>`, or `chore/<slug>`) in the outer repo (never switching branches inside a nested `docs/work/` repo). When `docs/work/` is owned by a nested Git repo or the item already exists on the protected/current outer branch, **move** (`git mv` in the owning repo when tracked, never copy) `docs/work/_backlog/<slug>.md` to `docs/work/YYYY-MM-DD-<branch-slug>/NN-<slug>.md`. If `docs/work/` is owned by the outer repo and the item exists *only* on another feature branch (not on the protected branch), do **not** switch away and drop the file — ask whether to build on that feature branch or transfer it to a fresh branch off the protected branch (reading the item first, creating the new branch and committing the new work file there, and if approved deleting `docs/work/_backlog/<slug>.md` in a commit on the original feature branch).
   - Update frontmatter with `id: "NN"` and `status: planned` (keep or drop optional `priority:`, fold `Known:` and any resolved `Waiting on:` detail into `Clarified:`), and append empty `## What Was Done & Why` and `## Verification & Review` sections.
   - When committing in the owning repo (outer repo when source existed on the cut-from branch, or nested `docs/work/` repo on its current branch), always stage **both** the moved-from `_backlog/<slug>.md` deletion and the new `YYYY-MM-DD-<branch-slug>/` folder in the same commit so the item never exists in two places (for a cross-branch outer-repo transfer, commit the new work file on the new branch and the approved source deletion on the original branch).
4. **Drop an item:**
   - Ask the user for confirmation first. If `docs/work/` is git-ignored and **not** its own Git repo, warn them before deleting that there is no git history and the file will be gone permanently.
   - Once approved, delete `docs/work/_backlog/<slug>.md` and, when owned by a Git repo (outer repo or nested `docs/work/` repo on its current branch; HALT if detached), commit the deletion by explicit path with the drop reason (deferring to project commit conventions in `AGENTS.md` when specified).
