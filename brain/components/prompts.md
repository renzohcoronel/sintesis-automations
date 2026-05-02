---
type: component
name: prompts
path: prompts/content
confidence: inferred
last_verified: 2026-05-02
depends_on: []
depended_by: [components/agents-content]
owners: []
tags: [prompts, llm, markdown, data]
---

## Purpose

Markdown prompts treated as **data**, not Python strings. Loaded via `app.core.prompts.load_prompt(relative_path)`. Per CLAUDE.md: "When changing agent behavior, edit the Markdown, not the Python."

Three files, one per LLM-driven step in the content pipeline:

- `prompts/content/strategy_coordinator.md` — high-level role description for the orchestrator (the actual Python orchestrator is procedural; this prompt is currently loaded for documentation/AgentOS visibility but the procedural code is what drives execution).
- `prompts/content/grid_planner.md` — instructs the Grid Planner to produce 15–30 piece skeletons that respect `pillar_distribution`, OKRs, commercial dates, weekly trends, and `active_platforms` (subset of instagram/facebook/linkedin/tiktok/youtube/x).
- `prompts/content/copy_generator.md` — instructs the Copy Generator: per-platform character/hashtag limits, allowed-only hashtag list (consult Brand Vault via tool), Brand Vault prohibited-word list. The hard rules are duplicated here as guidance — but the deterministic enforcement happens in `app/validators/`, not the prompt.

The prompts intentionally reference all six platforms even though the project's runtime client validator restricts to Meta only. Don't strip the non-Meta platforms thinking they're leftover — that's by design (CLAUDE.md `Architecture › Cross-platform prompts vs Meta-only validator`).

## Public API

- File paths consumed by `load_prompt(...)`:
  - `content/strategy_coordinator.md`
  - `content/grid_planner.md`
  - `content/copy_generator.md`
- `app.core.prompts.load_prompt(relative_path, **vars)` — `**vars` keys, when present, are formatted into the markdown via `str.format(**vars)`. Today none of the three files use template variables.

## Dependencies

- **Internal**: none directly (consumed by `app.agents.content.*` via `load_prompt`).
- **External**: none.

## Quirks

_(none documented yet)_

## Sources

- `prompts/content/strategy_coordinator.md` — 21 lines
- `prompts/content/grid_planner.md` — 26 lines
- `prompts/content/copy_generator.md` — 18 lines
- `app/core/prompts.py:7` — `PROMPTS_DIR = <repo_root>/prompts`
- `app/agents/content/grid_planner.py:30` — `instructions=load_prompt("content/grid_planner.md")`
- `app/agents/content/copy_generator.py:24` — `instructions=load_prompt("content/copy_generator.md")`
