---
type: session
date: 2026-05-02
area: api
slug: ui-admin-fase1
title: "UI administrativa custom — Fase 1: HITL sobre piezas + timeline de runs"
tags: [ui, htmx, jinja2, hitl, agno, alembic, background-tasks]
status: done
related:
  - components/web
  - components/api
  - components/agents-content
  - components/db
  - components/jobs
commits:
  - f811efe
  - 4e35d16
  - 8ebf472
  - e97458
  - 8ed83ae
  - 4e57267
  - 4fe9e25
sources:
  - repo:docs/plans/2026-05-02-001-feat-ui-admin-fase1-plan.md
  - repo:docs/brainstorms/2026-05-02-ui-admin-custom-requirements.md
  - repo:docs/solutions/best-practices/fastapi-background-tasks-own-db-session-2026-05-02.md
superseded_by: null
---

## Context

Antes de esta sesión el cron biweekly generaba 15-30 piezas por cliente y dejaba en memoria una lista `requiere_revision_manual` que no se persistía: si una pieza fallaba dos retries, se descartaba. Tampoco había forma de auditar lo que cada agente recibía vs devolvía — los `tokens_used` y `cost_usd` de `agent_runs` quedaban siempre `NULL`.

El plan en `docs/plans/2026-05-02-001-feat-ui-admin-fase1-plan.md` definió Fase 1 como "MVP de UI custom Jinja2 + HTMX, mismo proceso uvicorn, sin auth (bind hard a 127.0.0.1), que cubra el bloqueante operativo: aprobar/editar piezas en `requiere_revision_manual` desde el browser y ver mensajes input/output entre agentes con tokens/costo".

## Decisions

- **Sin SPA**: Jinja2 server-rendered + HTMX 1.9.12 + Pico.css 2.0.6, ambos vendoreados en `app/static/vendor/`. No hay Node, no hay build de frontend.
- **`Jinja2Templates` con `Environment(autoescape=True)` explícito** (singleton en `app/api/deps.py:templates`). Starlette por default sólo autoescapa `.html|.htm|.xml|.xhtml`; el `env=` custom fuerza autoescape global. Ningún template usa `| safe`.
- **Bind a `127.0.0.1` hardcoded** en `app/main.py:__main__`. Escape hatch documentado: `ALLOW_NON_LOOPBACK=1` (footgun hasta Fase 2 con auth).
- **Refactor del coordinator**: nueva firma `run_strategy_coordinator(db, client_id, *, agent_run_id, ...)`. El caller (cron, trigger HTTP, trigger UI) crea el `agent_run` row antes vía `create_agent_run_for_strategy` (`app/api/services/strategy_runner.py`).
- **Commit-per-piece**: cada `ContentPiece` se persiste en su propia transacción. Si el coordinator crashea mid-run, las piezas ya generadas quedan en DB y el cycle queda en `status="draft"` para inspección.
- **`AgentMessage` rows por cada `Agent.arun()`**: el shape `{"system", "user", "response", "model", "finish_reason"?}` se persiste con `tokens_in`, `tokens_out`, `cost_usd`. Al cerrar el run se agregan vía `agent_message_repo.aggregate_metrics_by_run` y se escriben en `agent_runs.tokens_used` / `cost_usd`.
- **`AgentTrace` envelope** (`app/schemas/agent_trace.py`): `run_grid_planner` y `run_copy_generator` ahora devuelven `(parsed, AgentTrace)`. Centraliza la lectura defensiva de `RunOutput.metrics` (issues Agno #3161, #2310: el campo puede venir `None` o parcial).
- **BackgroundTask con `SessionLocal()` propio** (`_run_strategy_in_background` en `app/api/routes/ui/triggers.py`): la session de `Depends(get_db)` ya está cerrada cuando arranca el task. El `agent_run` row se crea SINCRÓNICAMENTE en el handler antes de `add_task` para que el primer poll (a 2s) no race-condicione contra un row inexistente.
- **Concurrencia con cutoff**: el check 409 sólo mira runs `running` con `started_at > NOW() - 30min`. Previene locks permanentes por crashes silenciosos sin necesidad de un cleanup process.
- **HITL invariants**: sólo piezas en `requiere_revision_manual` se editan o aprueban con override (409 sobre status terminal). `OverrideRequest.reason` 20-500 chars (Pydantic). Edit re-corre `validate_brand_compliance` + `validate_format` y transiciona a `borrador_ia` si limpia.
- **IDOR defense-in-depth** en `GET /api/runs/{run_id}/status?slug=...`: valida `run.client.slug == slug` y devuelve 404 si no matchea (preparación para Fase 2 auth).
- **`PieceStatus` ampliado** con `aprobado_con_override` (7 valores totales). `validators_rules_hash` columna persistida pero NO populada en MVP — la lógica de drift se difiere a Fase 2 sin requerir migración futura.

## Output

- 7 commits sobre `main` baseline en branch `feat/ui-admin-fase1`:
  - `f811efe` — Unit 1: scaffolding Jinja2 + HTMX + StaticFiles + bind 127.0.0.1.
  - `4e35d16` — Unit 2: modelos `ContentPiece` + `AgentMessage`, repos, refactor coordinator, migración `724f6c025ce0`.
  - `8ebf472` — Unit 3: vistas read-only (dashboard, cycles, piece detail, timeline).
  - `e974581` — Unit 4: HITL approve-override + edit/revalidate.
  - `8ed83ae` — Unit 5: trigger manual con BackgroundTask + polling.
  - `4e57267` — Unit 6: docs (CLAUDE.md, brain/components/web.md, README.md).
  - `4fe9e25` — `/ce:compound`: learning doc en `docs/solutions/best-practices/`.
- Archivos clave creados:
  - `app/api/routes/ui/{dashboard,clients,cycles,pieces,runs,triggers}.py`
  - `app/templates/{base,dashboard,clients/detail,cycles/detail,pieces/detail,runs/timeline}.html` + partials `_components/{navbar,status_badge}` y `pieces/_{edit,override}_form` y `runs/_polling`.
  - `app/db/models/{content_piece,agent_message}.py`
  - `app/db/repositories/{content_piece_repo,agent_message_repo}.py`
  - `app/api/services/strategy_runner.py`
  - `app/schemas/{agent_trace,piece_actions,weekly_trend}.py`
  - `migrations/versions/724f6c025ce0_add_content_pieces_and_agent_messages.py`
  - `app/static/vendor/{pico.min.css,htmx.min.js}` (vendoreados)
- Modelos SQLAlchemy: `ContentPiece` (cycle_id FK, fields LLM editables, status + violations + override fields, `validators_rules_hash` reservada). `AgentMessage` (agent_run_id FK, sequence_number, role, agent_name, content JSON, tokens_in/out, cost_usd).
- Endpoints UI nuevos: 8 en total (5 GET read-only + 2 POST HITL + 1 POST trigger + 1 GET polling).
- Verificación: `mypy --strict app/` 71 archivos verde, `ruff check app/ scripts/` verde, `alembic upgrade head` aplica la nueva migración (head=`724f6c025ce0`), smoke curl sobre todos los endpoints (200/404/409/422 según corresponde), XSS escapado verificado con payload `<script>alert(1)</script>` en `manual_override_reason`.
- Learning compound capturado: `docs/solutions/best-practices/fastapi-background-tasks-own-db-session-2026-05-02.md`.

## Pending

- Wire `NotionDatabases.create_content_piece` en el coordinator (sync a Notion DB Grilla queda diferido). Cuando se haga, decidir si dispara desde el coordinator o desde un job separado al aprobar la pieza.
- `validators_rules_hash` cómputo + warning de drift (Fase 2 — la columna ya existe, falta la lógica).
- Auth single-user (Fase 2). Hasta entonces el bind a loopback es la única defensa.
- CRUD de clientes vía UI, editor de prompts, brand-vault editor (Fase 2).
- Capturar runner-up del compound (B): doc separada sobre el patrón de persistir `AgentMessage` rows para timeline + auditoría.
- Verificación de tokens reales: el agregado se calculó pero no hubo run real con LLM (smoke con datos inyectados por SQL). El primer run real debería verificar `agent_runs.tokens_used > 0`.

## Cross-refs

- [[components/web]] — componente nuevo creado en Unit 6 con quirks específicos del subsystem UI.
- [[components/api]] — recibe nuevas rutas; el quirk de BackgroundTasks aplica acá.
- [[components/agents-content]] — firmas de los agentes y del coordinator cambiaron en Unit 2.
- [[components/db]] — 6 tablas ahora; nuevos repos; quirk de `models/__init__.py` load-bearing para alembic.
- [[components/jobs]] — `run_cycle_generation_job` ahora crea el `agent_run` via helper antes de invocar el coordinator.

## Sources

- `docs/plans/2026-05-02-001-feat-ui-admin-fase1-plan.md` — plan detallado con 6 implementation units, decisiones load-bearing y test scenarios.
- `docs/brainstorms/2026-05-02-ui-admin-custom-requirements.md` — origen del scope.
- `docs/solutions/best-practices/fastapi-background-tasks-own-db-session-2026-05-02.md` — learning compound.
- Commits citados arriba.
- `migrations/versions/724f6c025ce0_add_content_pieces_and_agent_messages.py` — schema diff.
- Agno SDK paths verificados: `agno/run/agent.py:610` (`RunOutput`), `agno/metrics.py:279` (`RunMetrics`).
