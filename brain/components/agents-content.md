---
type: component
name: agents-content
path: app/agents/content
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/core, components/schemas, components/db, components/validators, components/knowledge, components/tools, components/prompts]
depended_by: [components/api, components/jobs]
owners: []
tags: [agents, llm, agno, content-generation]
---

## Purpose

Single user-facing pipeline of the system: takes a client's Brand Vault + OKRs + commercial dates + weekly trends and produces the biweekly content grid (15–30 `ContentPiece` rows). Implemented as a procedural orchestrator instead of an Agno `Team` to keep tight control over the per-piece retry-with-feedback loop.

The flow has three steps: Strategy Coordinator (procedural) → Grid Planner (LLM, plans the skeleton) → Copy Generator (LLM, fills copy per piece). Each Copy Generator output is validated by Brand Compliance + Format validators; on violations the Copy Generator is retried with feedback, up to `MAX_RETRIES_PER_PIECE = 2` (`app/agents/content/strategy_coordinator.py:30`). Pieces that still violate after retries are routed to `requires_manual_review`. Every run is persisted in `agent_runs` with `input_hash`/`output_hash`.

## Public API

- `run_strategy_coordinator(db, client_id, cycle_start=None, cycle_end=None, weekly_trends=None, commercial_dates=None) -> CycleOutput` — `app/agents/content/strategy_coordinator.py:94`. Default cycle window is `[today, today+14d]`.
- `run_grid_planner(client_slug, cycle_start, cycle_end, active_platforms, pillar_distribution, okrs, commercial_dates, weekly_trends) -> tuple[list[ContentPiece], list[str]]` — `app/agents/content/grid_planner.py:78`. Returns the skeleton plus a list of soft issues (pillar distribution / active platform / date range checks).
- `run_copy_generator(piece, client_slug, feedback_from_validators=None) -> ContentPiece` — `app/agents/content/copy_generator.py:31`. The output is forced to keep the original `date`, `platform`, `pillar`, `format`, `theme` (planning fields can't be overwritten by the LLM).
- `build_grid_planner() -> Agent`, `build_copy_generator() -> Agent` — Agno agent factories.
- `app/agents/base.py`: `model_for(agent_name)`, `session_id_for(...)`, `base_agent_kwargs(...)`. `model_for` honors per-agent overrides via `AGENT_MODEL_{AGENT_NAME}` env var, defaulting to `DEFAULT_MODEL` (`claude-opus-4-7`).

## Dependencies

- **Internal**: `app.core.{logging, prompts, constants}`, `app.schemas.content_piece`, `app.db.{models.ContentCycle, repositories.{agent_run_repo, client_repo}}`, `app.knowledge.brand_vault_parser` (loads `BrandRules` from `brand_vaults/{slug}.md`), `app.validators.{brand_compliance, format_validator, naming_parser}`, `app.tools.brand_vault_tools` (Copy Generator's only LLM tool: `get_brand_vault_context`).
- **External**: `agno.agent.Agent`, `agno.models.anthropic.Claude`, `pydantic`, `sqlalchemy.orm.Session`.
- **Infra**: SQLite via SQLAlchemy (writes a `ContentCycle` row + an `AgentRun` row); reads `brand_vaults/{slug}.md` from the filesystem.

## Quirks

_(none documented yet)_

## Sources

- `app/agents/content/strategy_coordinator.py:30` — `MAX_RETRIES_PER_PIECE = 2`
- `app/agents/content/strategy_coordinator.py:38-45` — `_load_brand_rules` falls back to empty `BrandRules()` if `brand_vaults/{slug}.md` missing
- `app/agents/content/strategy_coordinator.py:62-91` — retry-with-feedback loop
- `app/agents/content/grid_planner.py:21-23` — `GridPlannerOutput.pieces` constrained to `min_length=10, max_length=40`
- `app/agents/content/grid_planner.py:36-75` — soft-validators: pillar distribution (±10% tolerance), active platforms, dates in range
- `app/agents/content/copy_generator.py:53-61` — planning fields (`date`, `platform`, `pillar`, `format`, `theme`) overwritten back from input piece after LLM call
- `app/agents/base.py:14-22` — `AGENT_MODEL_{NAME}` env override hook
