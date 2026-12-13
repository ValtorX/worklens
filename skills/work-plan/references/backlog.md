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

## Operations

1. **Save an item (`open` or `waiting`):**
   - Needs no new branch and no full elicitation round; capture what the user gave, inspect only what is needed for `Known:`, and write `docs/work/_backlog/<slug>.md`.
   - For finished work that still depends on someone else, keep its branch work record `status: done` and create a `status: waiting` item in `_backlog/` describing what it waits on and what to do afterwards.
   - **Protected branch:** Adding a backlog item is a documentation update (allowed directly on `main` unless the project or remote branch protection forbids it, in which case use a feature branch). Stage only the new `_backlog/` file by explicit path.
   - **First-save warnings:**
     - If `docs/work/` is git-ignored (`git check-ignore -q docs/work`), tell the user the first time an item is saved that the backlog exists only on this machine unless stored elsewhere (never `git add -f`).
     - If `docs/work/` is committed to a public repository, tell the user the first time an item is saved that backlog notes will be public (omit secrets and private data).
2. **List items:** Read `docs/work/_backlog/*.md` and report slug, status (`open` / `waiting`), priority (if set), title, and `Waiting on:` (for `waiting` items).
3. **Start an item (move, never copy):**
   - **Branch-collision check first:** Before moving, check whether any other local or remote branch already holds a work record for `<slug>` (e.g., `git log --all --name-only -- 'docs/work/*/*-<slug>.md'` or inspecting branch trees via `git for-each-ref` + `git ls-tree`). If another branch already took `<slug>`, **HALT** and name that branch.
   - Cut or switch to the feature branch (`feat/<slug>` or `fix/<slug>`), **move** `docs/work/_backlog/<slug>.md` to `docs/work/YYYY-MM-DD-<branch-slug>/NN-<slug>.md`, add `id: "NN"`, set `status: planned` (folding any resolved `Waiting on:` detail into `Clarified:` or removing it), and append empty `## What Was Done & Why` and `## Verification & Review` sections. Nothing is copied, so an item never has two statuses.
4. **Drop an item:**
   - Ask the user for confirmation first. If `docs/work/` is git-ignored, warn them before deleting that there is no git history and the file will be gone permanently.
   - Once approved, delete `docs/work/_backlog/<slug>.md` and include the drop reason in the commit message (when tracked).
