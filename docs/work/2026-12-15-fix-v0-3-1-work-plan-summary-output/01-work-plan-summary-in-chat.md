---
id: "01"
type: chore
status: planned
created: 2026-12-15
---

# `v0.3.1` Output `work-plan` Confirmation Summary in Chat, Not Question Widgets

## Request
- **Asked:** When the `work-plan` skill finishes asking questions, the summary it produces should not be put inside a "question box" — it should be output in the session so it is easy to read, and if the model wishes to use a question box to ask for approval, it can do so after.
- **Clarified:**
  - Scope the rule solely to the **Confirm before writing** bullet in `skills/work-plan/SKILL.md` (which `skills/work-plan/references/backlog.md` Start already delegates to), keeping `rules/agents-rules.md` lean.
  - Use tool-neutral phrasing (never naming host-specific tools): require presenting the plan summary in normal conversation prose/Markdown — never inside an interactive question/prompt widget or confirmation box. If an agent/harness also uses an interactive prompt widget to ask for approval, it must output the full summary in the conversation first and place only a brief approval question and options inside the widget (never the summary body itself).
  - Ship as patch release `v0.3.1`: bump `manifest.toml` to `0.3.1`, update the `v0.3.1` LF-normalized measured instruction footprint table in `README.md`, and run local dogfood self-sync (`--mode local --local-rules agents`) so `.agents/` and `AGENTS.md` stay in sync.
- **Out of scope:**
  - Adding global UI/widget rules to `rules/agents-rules.md` or modifying other skills (`work-migrate-bmad`, `azure-devops-sync`, `work-build`).
  - Changing the one-question-at-a-time clarification phase or quick backlog save/drop flows in `skills/work-plan/references/backlog.md`.
  - Referencing host-specific tool names.

## Definition of Done
- [ ] `skills/work-plan/SKILL.md` **Confirm before writing** rule explicitly requires presenting the plan summary in normal conversation prose/Markdown (never inside an interactive question/prompt widget), while allowing an optional brief interactive approval prompt afterward containing only the confirmation question and options, using tool-neutral phrasing.
- [ ] `manifest.toml` is bumped to `0.3.1`, `README.md` measured instruction footprint table is updated for `v0.3.1` (LF-normalized UTF-8 bytes), and local dogfood self-sync updates `.agents/` and `AGENTS.md` cleanly.
- [ ] All three verification commands pass with zero errors:
  - `uv run --no-project --python 3.12 installer\maintain.py check`
  - `uv run --no-project --python 3.12 -m unittest discover -s installer\tests -v`
  - `uv run --no-project --python 3.12 -m unittest discover -s skills\azure-devops-sync\scripts\tests -v`

## What Was Done & Why

## Verification & Review
