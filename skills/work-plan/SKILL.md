---
name: work-plan
description: Clarify requirements and write a concise work record under docs/work/ before coding, or save, list, drop, and start items in docs/work/_backlog/. Use when the user wants upfront scoping, adversarial edge-case questioning, backlog management, or to split a feature into numbered slices before running work-build. Never edits production code.
---

# Work Plan

Clarify a request into one or more crisp, falsifiable work files under `docs/work/YYYY-MM-DD-<branch-slug>/` before any production code is written, or manage branchless or waiting items in `docs/work/_backlog/`.

## Backlog Mode

When asked to **save an item for later**, **list the backlog**, **drop a backlog item**, or **start planning from a backlog item**, read [references/backlog.md](references/backlog.md) and follow it. Saving a backlog item requires no new branch and no full round of questions.

## Rules

- Read `AGENTS.md` (when present) and inspect the codebase first. Never ask questions the repository already answers.
- Ask **one question at a time** in dependency order, offering your recommended answer with each question so the user can accept, reject, or adjust quickly.
- Challenge fuzzy terms, edge cases, failure modes, and non-goals directly — no filler praise or sycophancy. Keep probing until every material decision and failure mode is settled (or the user says to write the plan — or decides not to build it).
- **Confirm before writing:** Once you have no more questions, say so and present a concise summary of what you plan to create (target branch, single file vs. numbered slices, key clarified decisions, out-of-scope items, and Definition of Done) in normal conversation prose/Markdown — **never** inside an interactive question/prompt widget or confirmation box. Then **wait for explicit agreement** before creating a branch, moving a backlog item, writing any work file, or committing (if you use an interactive question/prompt widget to ask for approval, output the full summary in the conversation first and place only a brief approval question and options inside the widget) — so the user can read the summary clearly, add context, adjust scope, or ask for more adversarial probing. (Quick backlog saves and confirmed backlog drops in `references/backlog.md` follow their own rules; skip this pause only if the user explicitly tells you to write the plan now.)
- Never write or edit production code or tests in this skill.
- For performance or optimization requests, include a concrete before/after measurement (latency, payload bytes, query count, memory, or startup time) in `Definition of Done`.
- Default to **one work file** (`01-<slug>.md`). Split into `00-overview.md` + `01-..NN-` only when separate reviewable commits/PRs or human checkpoints are genuinely needed.

## Branch & Folder Resolution

1. Check `git branch --show-current`:
   - **Detached HEAD (empty):** HALT and ask the user to check out a branch or pass an explicit `docs/work/<folder>` path.
   - **Protected branch (`main`, `master`, `develop`):** Verify the working tree has no unexpected dirty files (HALT if dirty). Derive a short branch name (`feat/<slug>` or `fix/<slug>`). Disambiguate (`-2`) only if the local or remote Git branch still exists (`refs/heads/<branch>` or `refs/remotes/origin/<branch>`) or today's exact folder `docs/work/YYYY-MM-DD-<branch-slug>/` already exists. Run `git checkout -b <branch>` and create `docs/work/YYYY-MM-DD-<branch-slug>/`.
   - **Existing feature branch:** Flatten the branch name by replacing `/` and Windows-unsafe characters with `-` (capped at 48 characters on `-` boundaries). Reuse the newest `docs/work/YYYY-MM-DD-<branch-slug>/` folder matching that exact suffix (ask the user if ambiguous, or create today's folder if none exists).
2. Cap every item `<slug>` at 48 characters on `-` boundaries and allocate the next two-digit prefix (`01`, `02`, ...).

## Work File Format

Write each item using this exact structure:

```markdown
---
id: "01"
type: feature        # feature | bug | chore
status: planned      # planned | blocked | done
created: YYYY-MM-DD
---

# <Short Title>

## Request
- **Asked:** <verbatim or tightly preserved human request>
- **Clarified:** <decisions settled before coding; omit if none>
- **Out of scope:** <explicit non-goals>

## Definition of Done
- [ ] <observable behavior, boundary test, or runnable verification command>

## What Was Done & Why

## Verification & Review
```

For multi-item features, also write `00-overview.md` with the overall Request ("Why"), shared non-goals, and ordered slice list.

## Commit the Plan

If `docs/work/` exists and `git -C docs/work rev-parse --show-toplevel` differs from the outer repo root (checked independently of `git check-ignore`), read [references/nested-work-repo.md](references/nested-work-repo.md) and follow it.

Otherwise, if `docs/work/` is not git-ignored (`git check-ignore -q docs/work`), stage **only** `docs/work/YYYY-MM-DD-<branch-slug>/` (plus the moved-from `docs/work/_backlog/<slug>.md` deletion when starting a tracked backlog item) by explicit path — never sweeping in unrelated edits — and create one attribution-free local commit: `docs: plan <branch-slug>` (or follow project commit conventions in `AGENTS.md` when specified). When `docs/work/` is git-ignored, leave it unstaged and never `git add -f`.

Report the branch, created file(s), commit hash (if committed), any unpushed nested `docs/work/` status, and that `work-build` is ready to run.
