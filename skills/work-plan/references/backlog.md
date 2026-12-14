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
- **Nested `docs/work/` checkout:** If `docs/work/` exists and `git -C docs/work rev-parse --show-toplevel` differs from the outer repo root (checked independently of `git check-ignore`), read [nested-work-repo.md](nested-work-repo.md) and follow it for all operations below (including unpushed-commit / missing-upstream reporting).

## Operations

1. **Save an item (`open` or `waiting`):**
   - Needs no new branch and no full elicitation round; capture what the user gave, inspect only what is needed for `Known:`, and write `docs/work/_backlog/<slug>.md`.
   - For finished work that still depends on someone else, keep its branch work record `status: done` and create a `status: waiting` item in `_backlog/` describing what it waits on and what to do afterwards.
   - **Commit vs. local-only:** When `docs/work/` is tracked (not git-ignored) or nested, stage only `_backlog/<slug>.md` by explicit path in the owning repo and commit cleanly (e.g., `docs: add backlog item <slug>`, deferring to project commit conventions in `AGENTS.md` when specified — allowed directly on `main` in the outer repo as a doc update unless project rules or remote branch protection forbid it). When `docs/work/` is git-ignored (and not nested), leave the file unstaged (never `git add -f`) and report a local-only save.
   - **First-save warnings:**
     - If `docs/work/` is git-ignored (and not nested), tell the user the first time an item is saved that the backlog exists only on this machine unless stored elsewhere (never `git add -f`).
     - If the repo that owns `docs/work/` is public (skip this check when offline / no remote exists), tell the user the first time an item is saved that backlog notes will be public (omit secrets and private data).
2. **List items:** Read `docs/work/_backlog/*.md` and report slug, status (`open` / `waiting`), priority (if set), title, and `Waiting on:` (for `waiting` items).
3. **Start an item (move, never copy):**
   - **Work-plan confirmation gate:** When `work-plan` starts planning from a backlog item, finish clarifying and complete the confirmation gate in `SKILL.md` Rules before creating a branch or moving the item (`work-build` runs the steps below without that pause).
   - **Clean-tree & branch-collision check first (before moving):** Verify no unrelated dirty files exist (allowing only the selected `docs/work/_backlog/<slug>.md` if freshly saved). Check live local and remote branch tips (`git for-each-ref --format='%(refname:short)' refs/heads refs/remotes` + `git ls-tree --full-tree -r --name-only <ref> -- docs/work`) for any path outside `docs/work/_backlog/` matching `docs/work/YYYY-MM-DD-*/[0-9][0-9]-<slug>.md`. If another branch already holds `<slug>`, **HALT** and name that branch.
   - **Branch selection & safe move:** When the item already exists on the protected or current branch, create or use the feature branch (`feat/<slug>`, `fix/<slug>`, or `chore/<slug>`) and **move** (`git mv` when tracked, never copy) `docs/work/_backlog/<slug>.md` to `docs/work/YYYY-MM-DD-<branch-slug>/NN-<slug>.md`. If the item exists *only* on another feature branch (not on the protected branch), do **not** switch away and drop the file — ask whether to build on that feature branch or transfer it to a fresh branch off the protected branch (reading the item first, creating the new branch and committing the new work file there, and if approved deleting `docs/work/_backlog/<slug>.md` in a commit on the original feature branch).
   - Update frontmatter with `id: "NN"` and `status: planned` (keep or drop optional `priority:`, fold `Known:` and any resolved `Waiting on:` detail into `Clarified:`), and append empty `## What Was Done & Why` and `## Verification & Review` sections.
   - When committing on a tracked or nested `docs/work/` repo and the source existed on the branch you cut from (or in the nested repo), always stage **both** the moved-from deletion (`_backlog/<slug>.md`, when tracked) and `YYYY-MM-DD-<branch-slug>/` in the same commit so the item never exists in two places (for a cross-branch outer-repo transfer, commit the new work file on the new branch and the approved source deletion on the original branch).
4. **Drop an item:**
   - Ask the user for confirmation first. If `docs/work/` is git-ignored (and not nested), warn them before deleting that there is no git history and the file will be gone permanently.
   - Once approved, delete `docs/work/_backlog/<slug>.md` and, when tracked or nested, commit the deletion by explicit path in the owning repo with the drop reason (deferring to project commit conventions in `AGENTS.md` when specified).
