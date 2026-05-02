---
type: component
name: agents-content
path: app/agents/content
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/core, components/schemas, components/db, components/validators, components/knowledge, components/tools, components/prompts]
depended_by: [components/api, components/jobs, components/web]
owners: []
tags: [agents, llm, agno, content-generation, audit-trail]
---

## Purpose

Single user-facing pipeline of the system: takes a client's Brand Vault + OKRs + commercial dates + weekly trends and produces the biweekly content grid (15–30 `ContentPiece` rows). Implemented as a procedural orchestrator instead of an Agno `Team` to keep tight control over the per-piece retry-with-feedback loop.

The flow has three steps: Strategy Coordinator (procedural) → Grid Planner (LLM, plans the skeleton) → Copy Generator (LLM, fills copy per piece). Each Copy Generator output is validated by Brand Compliance + Format validators; on violations the Copy Generator is retried with feedback, up to `MAX_RETRIES_PER_PIECE = 2`. Pieces that still violate after retries are routed to `requiere_revision_manual` (Spanish, matches the rest of the schema).

Each `Agent.arun()` invocation is persisted as an `AgentMessage` row (system + user + response + tokens + cost) for the timeline UI. Each `ContentPiece` is persisted in its own commit (commit-per-piece) so a mid-run crash leaves the already-generated pieces in DB and the cycle stays in `status="draft"` for inspection. At run close the coordinator aggregates `agent_messages.tokens_in/out/cost_usd` to populate `agent_runs.tokens_used` / `cost_usd`.

## Public API

- `run_strategy_coordinator(db, client_id, *, agent_run_id, cycle_start=None, cycle_end=None, weekly_trends=None, commercial_dates=None) -> CycleOutput` — `app/agents/content/strategy_coordinator.py`. **`agent_run_id` is now keyword-only and required**: the caller (cron, JSON trigger, UI trigger) creates the row first via `create_agent_run_for_strategy` (`app/api/services/strategy_runner.py`). Default cycle window is `[today, today+14d]`.
- `run_grid_planner(client_slug, cycle_start, cycle_end, active_platforms, pillar_distribution, okrs, commercial_dates, weekly_trends) -> tuple[list[ContentPiece], list[str], AgentTrace]` — `app/agents/content/grid_planner.py`. Now returns 3-tuple: the skeleton, a list of soft issues, and an `AgentTrace` envelope the coordinator persists as `AgentMessage`.
- `run_copy_generator(piece, client_slug, feedback_from_validators=None) -> tuple[ContentPiece, AgentTrace]` — `app/agents/content/copy_generator.py`. Now returns 2-tuple. The output is forced to keep the original `date`, `platform`, `pillar`, `format`, `theme` (planning fields can't be overwritten by the LLM).
- `build_grid_planner() -> Agent`, `build_copy_generator() -> Agent` — Agno agent factories.
- `build_trace(*, agent_name, system, user, response, parsed) -> AgentTrace` — defined in `grid_planner.py`, also used by `copy_generator.py`. Defensively reads `RunOutput.metrics.{input_tokens, output_tokens, cost}`; treats missing/None values as `None` (Agno omits metrics on streaming/partial errors — issues #3161 / #2310).
- `app/agents/base.py`: `model_for(agent_name)`, `session_id_for(...)`, `base_agent_kwargs(...)`. `model_for` honors per-agent overrides via `AGENT_MODEL_{AGENT_NAME}` env var, defaulting to `DEFAULT_MODEL` (`claude-opus-4-7`).

## Dependencies

- **Internal**: `app.core.{logging, prompts, constants}`, `app.schemas.{content_piece, agent_trace}`, `app.db.{models.ContentCycle, repositories.{agent_run_repo, agent_message_repo, content_piece_repo, client_repo}}`, `app.knowledge.brand_vault_parser` (loads `BrandRules` from `brand_vaults/{slug}.md`), `app.validators.{brand_compliance, format_validator, naming_parser}`, `app.tools.brand_vault_tools` (Copy Generator's only LLM tool: `get_brand_vault_context`).
- **External**: `agno.agent.Agent`, `agno.models.anthropic.Claude`, `pydantic`, `sqlalchemy.orm.Session`.
- **Infra**: SQLite via SQLAlchemy (writes one `ContentCycle` row + N `ContentPiece` rows + M `AgentMessage` rows; updates the pre-existing `AgentRun` row); reads `brand_vaults/{slug}.md` from the filesystem.

## Quirks

### caller-creates-the-agent-run

**Symptom:** Calling `run_strategy_coordinator(db, client_id)` without `agent_run_id` is a `TypeError`.
**Root cause:** Three callers (cron, JSON trigger, UI trigger) need the `agent_run.id` synchronously — the UI in particular returns it to the client for polling. Creating the row inside the coordinator made the response race the first poll. The refactor inverted the dependency: the caller creates the row, the coordinator updates it.
**Workaround:** Use `create_agent_run_for_strategy(db, client_id=..., client_slug=..., weekly_trends=...)` before the call. It hashes the input and inserts the row with `status="running"`.
**Prevention:** Any new entry point to the coordinator (e.g. a future webhook handler) must use the helper. Don't reintroduce a "convenience" overload that creates the row inline.
**Source:** `app/api/services/strategy_runner.py`, `app/agents/content/strategy_coordinator.py:run_strategy_coordinator`, commit `4e35d16`.

### commit-per-piece-leaves-cycle-in-draft

**Symptom:** A `ContentCycle` row exists but its `status="draft"` and only some pieces are present after a coordinator crash.
**Root cause:** Each `ContentPiece` is persisted in its own commit by `content_piece_repo.create` (called inside `run_strategy_coordinator`'s loop). On exception we `agent_run_repo.mark_failed` but we don't roll back the cycle or the already-written pieces — that's deliberate: partial-write is preferred over losing all pieces, since the human can salvage from the UI.
**Workaround:** When inspecting a "stuck" cycle, look at the latest `agent_runs` row for the same client to see why it failed (`error_message` column) and review the partially-persisted pieces in `/clients/{slug}/cycles/{id}`.
**Prevention:** If the desired semantics ever shift to "all-or-nothing", wrap the loop in a single transaction — but that gives up the audit/HITL benefit.
**Source:** `app/agents/content/strategy_coordinator.py`, commit `4e35d16`.

### agent-trace-as-canonical-envelope

**Symptom:** Adding a new agent step would otherwise need ad-hoc logging code to surface in the timeline UI.
**Root cause:** `AgentTrace` (`app/schemas/agent_trace.py`) is the single source of truth for "what did the agent receive and emit". Every agent function returns one; `_persist_trace` in the coordinator turns it into an `AgentMessage` row.
**Workaround:** N/A — this is the pattern, not a bug. New agent functions should follow the `(parsed_output, AgentTrace)` return shape.
**Prevention:** Avoid copying the metrics-extraction code. Reuse `build_trace(...)` from `app/agents/content/grid_planner.py` for consistent defensive handling of `RunOutput.metrics`.
**Source:** `app/schemas/agent_trace.py`, `app/agents/content/grid_planner.py:build_trace`, `app/agents/content/strategy_coordinator.py:_persist_trace`.

## Sources

- `app/agents/content/strategy_coordinator.py` — `MAX_RETRIES_PER_PIECE = 2`, kw-only `agent_run_id` parameter, retry-with-feedback loop, commit-per-piece, `_persist_trace`, aggregation at run close
- `app/agents/content/grid_planner.py` — `GridPlannerOutput.pieces` constrained to `min_length=10, max_length=40`; soft-validators (pillar distribution ±10% tolerance, active platforms, dates in range); `build_trace` helper
- `app/agents/content/copy_generator.py` — planning fields (`date`, `platform`, `pillar`, `format`, `theme`) overwritten back from input piece after LLM call; returns `(piece, AgentTrace)`
- `app/agents/base.py` — `AGENT_MODEL_{NAME}` env override hook
- `app/schemas/agent_trace.py` — `AgentTrace` Pydantic envelope with `to_message_content()` serializer
- Commit `4e35d16` — refactor introducing all of the above
