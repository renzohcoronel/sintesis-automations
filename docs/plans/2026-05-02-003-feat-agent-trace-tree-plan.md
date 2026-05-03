---
title: Step Tracer + Trace Tree para observabilidad de agentes
type: feat
status: active
date: 2026-05-02
origin: docs/brainstorms/2026-05-02-agent-trace-tree-requirements.md
---

# Step Tracer + Trace Tree para observabilidad de agentes

## Overview

Construimos una vista de trace tree estructuralmente equivalente a AgnoOS para observar el `strategy_coordinator` (y futuros workflows) en vivo, con jerarquía workflow → agente → loop_iter → retry → validator. La pieza central es un **Step Tracer** (`RunContext`) imperativo que el coordinator usa para abrir/cerrar steps con un context manager; cada step persiste como fila en una nueva tabla `run_steps`. La UI consume esos steps y renderiza un árbol colapsable que se auto-refresca cada 1s vía HTMX. Subsume la columna `current_step` que el companion plan `002-ui-clarity-and-settings` planeaba — esa pieza queda obsoleta y se ejecuta acá.

**Sequencing entre plans:** este plan (003) ejecuta antes que `002` Track A y Track B. Los tres son independientes pero el operador es uno solo; la decisión es shippear visibilidad del coordinator primero porque destraba R16b del companion.

## Problem Frame

Hoy el polling "adivina" la fase del run por elapsed seconds (`_polling.html` líneas 34-42), el timeline plano no muestra retries ni jerarquía, y cada futuro workflow del Roadmap (reporting, anomaly detection, creative orders) duplicará telemetría sin estructura común. Querés (a) saber en vivo en qué pieza va el coordinator y por qué hace retries, (b) post-mortem rápido de qué falló y dónde, y (c) que el segundo workflow no tenga que reinventar telemetría.

(see origin: `docs/brainstorms/2026-05-02-agent-trace-tree-requirements.md`)

## Requirements Trace

### Schema & Infrastructure
- **R1, R2, R3** — schema: tabla `run_steps` + FK `agent_messages.run_step_id` + índices + backfill (Unit 2).
- **R3.1** — PRAGMAs SQLite (`journal_mode=WAL` una vez al engine init; `foreign_keys=ON`, `busy_timeout=5000` per-connect) en `app/db/session.py`. Bloqueante (Unit 1).

### Runtime API (Step Tracer)
- **R4-R7** — `RunContext` imperativo con `step()` context manager, `attach_message`, `metrics`. `create_agent_run_for_strategy` retorna `(AgentRun, RunContext)` — única vía pública de obtener `RunContext` (Unit 3).

### Coordinator Instrumentation
- **R8, R9** — instrumentación del strategy_coordinator: workflow → grid_planner → loop_iter → agent + validators + retries; payload_json por kind; `pieces_planned` en `grid_planner.payload_json` (Unit 4).
- **R10** — reconciliación de orphan steps al startup + cascada en `mark_failed` (Unit 5).

### UI & Observability
- **R11-R16** — UI trace tree: ruta `/runs/{id}/timeline` con toggle `?view=flat`, endpoint `/runs/{id}/tree-fragment` para polling, render `<details>` recursivo, glyphs + label visible adyacente (a11y), heurística open-by-default (R14.1), polling 1s con auto-stop, header panel con counts (Unit 6).
- **R17** — partial de polling pasa a leer último `loop_iter` running con regla concreta (Unit 7).
- **R18** — link directo desde `/clients/{slug}/cycles/{id}` al trace tree del run (absorbido en Unit 6).

### Design Principles
- **R19** — API agnóstica de workflow. **No validable hoy** sin un segundo workflow concreto; el sketch fictício en HLD ilustra la dirección pero no certifica nada.

## Scope Boundaries

- **No** SSE/WebSockets. Polling HTMX 1s.
- **No** instrumentación de tool calls (`get_brand_vault_context`) ni LLM raw como nodos del tree.
- **No** dashboard global multi-cliente.
- **No** `htmx-ext-morph` ni JS custom para preservar `<details>` open. La heurística R14.1 server-side resuelve.
- **No** reescritura de `agent_messages` (solo se le suma FK opcional).
- **No** persistencia de estado expandido del operador (no localStorage, no cookies).

### Deferred to Separate Tasks

- **Track A del plan `002-ui-clarity-and-settings`** (estilo, badges, breadcrumbs, navbar) — independiente, se ejecuta después o en paralelo.
- **Track B del plan `002-ui-clarity-and-settings`** (settings page con API key + modelo) — independiente, se ejecuta en paralelo.
- **Anomaly detection / reporting / creative orders workflows** — Roadmap. Cuando lleguen, validan R19 contra `RunContext` real.

## Context & Research

### Relevant Code and Patterns

- `app/agents/content/strategy_coordinator.py` — pipeline procedural a refactorizar; estructura confirmada por feasibility-review (líneas 99-118 retries, 184-220 loop, 64-69 validators, 230 aggregate, 121 firma).
- `app/agents/content/grid_planner.py:build_trace` — patrón existente de `AgentTrace` que `attach_message` consumirá sin cambios.
- `app/db/models/agent_run.py:37-39` — patrón `MutableDict.as_mutable(JSON)` para `payload_json`.
- `app/db/repositories/agent_message_repo.py:13-41` — `append()` actual; aceptará `run_step_id` opcional.
- `app/api/services/strategy_runner.py:22-49` — helper a ampliar a `(AgentRun, RunContext)`.
- `app/jobs/cycle_generation_job.py:18`, `app/api/routes/triggers.py:24`, `app/api/routes/ui/triggers.py:159` — los 3 call-sites de `create_agent_run_for_strategy` que reciben el cambio de tuple.
- `app/api/routes/ui/runs.py:39-56` — handler actual de `/runs/{id}/timeline` que se reemplaza.
- `app/templates/runs/timeline.html:31-54` — render del `AgentMessage` a extraer como `_agent_message.html`.
- `app/templates/runs/_polling.html:34-42` — guess-by-elapsed actual a sustituir.
- `app/db/models/__init__.py` — load-bearing import; el nuevo modelo `RunStep` se registra acá o `alembic --autogenerate` produce migración vacía.
- `app/main.py` lifespan — donde se dispara la reconciliación al startup (R10).

### Institutional Learnings

- `docs/solutions/best-practices/sqlalchemy-mutabledict-json-columns-2026-05-02.md` — confirma `MutableDict.as_mutable(JSON)` con `default=dict` para `run_steps.payload_json`.

### External References

- SQLAlchemy `event.listens_for(Engine, "connect")` para PRAGMAs SQLite por conexión. Pattern bien documentado, usado en producción.
- HTMX 1.9.12 `hx-trigger="every 1s"` y `hx-swap="outerHTML"` con auto-stop por omisión del trigger en respuesta.

## Key Technical Decisions

- **`StepKind` como `Literal[...]` + columna `String(20)`, sin SQL constraint.** Convención del repo: `AgentRun.status` y `ContentPiece.status` son `String` sin constraint. mypy + Literal cubren correctitud.
- **Statuses de `run_step`:** `running`, `success`, `failed`, `flagged`, `skipped`. **`flagged`** se introduce para validators que ejecutaron OK pero detectaron `len(violations) > 0` — evita la trampa UX de un `✓` verde sobre un finding. R14.1 abre por default `running`/`failed`/`flagged`.
- **Transición de `_persist_trace`:** `agent_message_repo.append` recibe nuevo kwarg `run_step_id: int | None = None`. El coordinator viejo deja de existir; todos los runs nuevos pasan por `RunContext.attach_message`. Schema agrega la columna nullable; mensajes previos no se backfillean.
- **Construcción de `RunContext`:** **única vía pública** es `create_agent_run_for_strategy` que retorna `(AgentRun, RunContext)`. No hay factory público `create_run_context`; cualquier helper interno es privado.
- **Workflow root es UN solo step (`kind="workflow"`, name=`strategy_coordinator`).** Las fases internas son código del coordinator, no steps.
- **Aggregation source canónico:** `agent_run.tokens_used` y `cost_usd` se siguen calculando desde `agent_messages` al cierre. Steps containers (`workflow`, `loop_iter`, `retry`) **NO muestran tokens/cost agregados** en el árbol — solo los `agent` steps los muestran (atomic, por message). Esto evita divergencia entre roll-up de árbol y header del run.
- **Render Jinja recursivo con `<details>` (decisión inicial, plan B documentado y gated).** Si bench con 100 nodos da P95 > 500ms, switch a render flat con CSS indent es **bloqueante para cerrar Unit 6**, no opcional.
- **Carga del subárbol vía `selectinload`.** Una query a `run_steps` por `run_id`, una segunda a `agent_messages` filtrada por step IDs. Reconstrucción en Python por `parent_step_id`.
- **Heurística open-by-default (R14.1):** server re-renderiza con `<details open>` los nodos cuyo status es `running`/`failed`/`flagged`, **más** el `agent` step más recientemente completado bajo cada `loop_iter` aún running (preserva la lectura del último response durante una transición running → success). NO usa morphdom ni localStorage.
- **HTMX swap modifiers:** `hx-swap="outerHTML scroll:no-change focus-scroll:false"` en el `<article id="trace-root">`. `aria-live="off"` en el contenedor para evitar que screen readers anuncien cada tick.
- **PRAGMAs SQLite:** `journal_mode=WAL` se setea **una vez al engine init** (es estado del DB-file, persistente); `foreign_keys=ON` y `busy_timeout=5000` se setean **per-connect** (estado de conexión).
- **Endpoints separados:** trigger-polling sigue en `/api/runs/{run_id}/status`; trace-tree en nuevo `/runs/{run_id}/tree-fragment`.
- **Naming:** módulo es `app/workflows/run_context.py`. Step Tracer, no Workflow Runner.

## Open Questions

### Resolved During Planning

- *URL `/runs/{id}/timeline` reemplazada o duplicada?* → Reemplazada; `?view=flat` toggle preserva render plano. (Unit 6.)
- *Granularidad del workflow root?* → Uno solo (`name="strategy_coordinator"`). (Unit 4.)
- *`StepKind` enum?* → `Literal` + `String(20)` sin SQL constraint. Pattern del repo. (Unit 2.)
- *Estrategia de carga del árbol?* → `selectinload`. CTE recursivo solo si bench fuerza. (Unit 6.)
- *Cron caller enumerado?* → 3 call sites: `app/jobs/cycle_generation_job.py:18`, `app/api/routes/triggers.py:24`, `app/api/routes/ui/triggers.py:159`. (Unit 4.)
- *Construcción de `RunContext`?* → Única vía pública: `create_agent_run_for_strategy` returns tuple. (Unit 3.)
- *Lookup cycle → run en Unit 8?* → No usar `LIKE`. Filtrar `recent_runs` (ya cargado en `cycles.py`) por `run.metadata_json.get("cycle_id") == cycle.id`. Si no se encuentra ahí, `func.json_extract(AgentRun.metadata_json, "$.cycle_id") == cycle_id`. (Absorbido en Unit 6.)
- *Validator status con violations?* → Nuevo status `flagged` (no `success`). (Unit 4 + R14.1.)

### Deferred to Implementation

- *Bench real de render Jinja recursivo con 100 nodos:* lo medimos en Unit 6 con un seed sintético; si P95 > 500ms, switch a render flat (no es bloqueante para landing del feature en dev).
- *Default open de los `<details>` en el caso "run apenas iniciado, 1 nodo":* probablemente `open` si está running. Confirmar al primer smoke run.
- *Formato exacto del header panel (counts en línea o como pills):* decisión visual fina, se ve cuando esté el primer pase.
- *Qué hacer si el `_persist_trace` viejo deja un `AgentMessage` sin `run_step_id` durante el cutover (último run pre-deploy):* aceptamos `run_step_id=NULL` para esos messages; el render del trace tree los ignora (no aparecen en el árbol pero sí en `?view=flat`).

## Output Structure

Solo dos archivos genuinamente nuevos están en directorios nuevos; el resto son agregados a directorios existentes.

```
app/workflows/
├── __init__.py                  # nuevo
└── run_context.py               # nuevo: clase RunContext (Step Tracer)

app/db/models/run_step.py        # nuevo modelo
app/db/repositories/run_step_repo.py   # nuevo repositorio

migrations/versions/<hash>_add_run_steps_table.py   # nueva migración

app/templates/runs/
├── tree.html                    # nueva vista (reemplaza render de timeline.html)
├── _tree_node.html              # nuevo partial recursivo
├── _agent_message.html          # extracto de timeline.html:31-54 para reuso
├── _polling.html                # modificado (R17)
└── timeline.html                # modificado: render flat detrás de ?view=flat
```

## High-Level Technical Design

> *Esto ilustra el approach intentado y es guía direccional para review, no especificación de implementación. El agente que implemente lo tratará como contexto, no como código a copiar.*

### API del Step Tracer (RunContext)

Pseudo-código directo del shape esperado. Todas las firmas son aproximadas; mypy y la lectura del coordinator existente determinan los detalles finales.

```python
class RunContext:
    def __init__(self, db: Session, agent_run_id: int): ...

    @asynccontextmanager
    async def step(
        self,
        name: str,
        kind: StepKind,
        payload: dict | None = None,
    ) -> AsyncIterator["StepHandle"]:
        # 1. INSERT run_steps (status=running, parent_step_id=current)
        # 2. db.flush()  -> step.id disponible
        # 3. push step.id en stack interno
        # 4. yield handle
        # 5. UPDATE finished_at + status (success o failed con str(exc))
        # 6. pop stack
        ...

    def attach_message(self, trace: AgentTrace) -> AgentMessage:
        # call agent_message_repo.append(..., run_step_id=current_step_id)
        # raise si current step no es kind="agent"
        ...

    def metrics(self, *, tokens_in=None, tokens_out=None, cost=None): ...
```

### Refactor del coordinator (sketch directional)

```python
async def run_strategy_coordinator(db, client_id, *, agent_run_id, ...):
    ctx = RunContext(db, agent_run_id)
    async with ctx.step("strategy_coordinator", kind="workflow"):
        # ... load brand vault, okrs, etc. (no abre step propio: es código del workflow root)
        async with ctx.step("grid_planner", kind="agent"):
            pieces, issues, trace = await run_grid_planner(...)
            ctx.attach_message(trace)
        for piece in pieces:
            async with ctx.step(
                f"piece-{piece.date}-{piece.platform}",
                kind="loop_iter",
                payload={"platform": piece.platform, "theme": piece.theme, ...},
            ) as loop_step:
                await _generate_with_retries_traced(ctx, piece, ...)
```

### R19 (no validación)

R19 declara que `RunContext` debe ser reusable por workflows futuros. **No se valida en este plan** — sin un segundo workflow concreto el principio es por construcción, no falsificable. Cualquier sketch que reuse los kinds existentes y la topología serial sólo demuestra que un near-twin del strategy_coordinator encaja, lo cual no es una prueba útil.

Riesgos no cubiertos por la API actual (a revisitar cuando aterrice el segundo workflow real): streaming/incremental output, cross-run state (creative_orders marcadas `applied` desde otro run), scheduling async (anomaly alerts), fan-out (N findings → N steps en paralelo). Cuando alguno de éstos sea concreto, la firma de `RunContext` se revisitará — no antes.

### Diagrama del trace tree esperado

```
▾ strategy_coordinator (running 2:14)
  ✓ grid_planner (4.1s · 3.2k tok · $0.04)
  ▾ piece-2026-05-15-instagram (running)            [loop_iter]
    ✓ copy_generator (1.1s · 950 tok · $0.01)
    ✓ validate_brand_compliance (12ms · 28 reglas · 0 violaciones)
    ✗ validate_format (8ms · 5 reglas · 1 violación)
    ▾ retry-1 (running)                              [retry, payload.feedback="hashtags > 30"]
      ◐ copy_generator (running)
  ⋯ pending: 12 pieces
```

## Implementation Units

- [ ] **Unit 1: SQLite PRAGMAs (WAL + foreign_keys + busy_timeout)**

**Goal:** Habilitar `journal_mode=WAL`, `foreign_keys=ON`, `busy_timeout=5000` por conexión SQLite, prerequisito de la concurrencia writer-coordinator + reader-polling y de FK enforcement.

**Requirements:** R3.1.

**Dependencies:** ninguna.

**Files:**
- Modify: `app/db/session.py`

**Approach:**
- **WAL una sola vez al engine init** (es estado del DB-file, persistente): abrir una conexión one-shot tras `create_engine`, ejecutar `PRAGMA journal_mode=WAL`, cerrar.
- **`foreign_keys=ON` y `busy_timeout=5000` per-connect** (estado de conexión, no persisten): `event.listens_for(Engine, "connect")`.
- Guard ambos paths por dialecto SQLite (`if settings.DATABASE_URL.startswith("sqlite")`) para no romper futuros backends.
- Smoke: `sqlite3 data/app.db "PRAGMA journal_mode;"` → `wal`; en proceso vivo, en una sesión `db.execute("PRAGMA foreign_keys;")` → `1`.

**Patterns to follow:**
- Cualquier ejemplo canónico de SQLAlchemy event listener para `connect`. No hay precedente en este repo.

**Test scenarios:**
- *Happy path:* arranca el server, abre conexión paralela, `PRAGMA journal_mode` retorna `wal`, `PRAGMA foreign_keys` retorna `1`, `PRAGMA busy_timeout` retorna `5000`.
- *Edge case:* si `DATABASE_URL` no es SQLite (futuro), el listener no se dispara — `mypy` y comportamiento sin cambios.
- *Integration:* tras Unit 2, intentar `INSERT` en `agent_messages` con `run_step_id` apuntando a un step inexistente → SQLite rechaza por FK violation. (Hoy con FKs off no falla.)

**Verification:**
- `mypy app/` y `ruff check app/` pasan.
- Server arranca sin warnings nuevos en logs.
- `sqlite3 data/app.db "PRAGMA journal_mode;"` retorna `wal` (después de un `get_db()`).

---

- [ ] **Unit 2: Modelo `RunStep` + migración Alembic + FK en `agent_messages`**

**Goal:** Schema persistente del trace tree.

**Requirements:** R1, R2, R3.

**Dependencies:** Unit 1 debe completarse y verificarse (`PRAGMA foreign_keys=1`) **antes** de los integration tests de Unit 2. Sin Unit 1 los tests de FK violation pasan en silencio sin enforcement real.

**Files:**
- Create: `app/db/models/run_step.py`
- Modify: `app/db/models/__init__.py` (registrar `RunStep`; load-bearing)
- Modify: `app/db/models/agent_message.py` (sumar `run_step_id: Mapped[int | None]` con FK a `run_steps.id`, indexed; relationship inverse)
- Modify: `app/db/models/agent_run.py` (relationship `steps: list[RunStep]`)
- Create: `migrations/versions/<hash>_add_run_steps_table.py` (descendente de `3fc0b6d7eb50`)
- Create: `app/db/repositories/run_step_repo.py` (helpers básicos: `create`, `mark_finished`, `mark_failed`, `list_tree_for_run`, `find_running_under_run`)

**Approach:**
- Tabla `run_steps`: `id` PK, `run_id` FK→`agent_runs.id` indexed, `parent_step_id` FK→`run_steps.id` nullable indexed, `kind` String(20), `name` String(200), `status` String(20) default `running`, `started_at` DateTime server_default `now()`, `finished_at` DateTime nullable, `tokens_in/out` Int nullable, `cost_usd` Float nullable, `error_message` Text nullable, `payload_json` `MutableDict.as_mutable(JSON)` default `dict`.
- Índices: compuesto `(run_id, parent_step_id)`, compuesto `(run_id, status)`.
- `agent_messages.run_step_id`: FK nullable a `run_steps.id`, indexed. Backfill: `NULL` (no se sintetizan steps retroactivos).
- `run_step_repo.list_tree_for_run(run_id)` carga vía `selectinload` y reconstruye en Python.

**Patterns to follow:**
- `app/db/models/agent_run.py` (`MutableDict.as_mutable(JSON)`, `Mapped[T]`, `relationship` con `back_populates`).
- `app/db/repositories/content_piece_repo.py` para shape de un repo.

**Test scenarios:**
- *Happy path:* `alembic upgrade head` crea la tabla y la columna sin errores; `mypy` pasa con los nuevos `Mapped[T]`; insertar un `RunStep` y un `AgentMessage` apuntando al step funciona.
- *Edge case:* insertar `AgentMessage` con `run_step_id=999999` (no existe) → falla con FK violation (gracias a Unit 1).
- *Edge case:* `parent_step_id` self-referential a un id válido del mismo `run_id` funciona; FK a otro run no se enforce semánticamente (acepted, validamos en repo).
- *Integration:* downgrade de la migración revierte sin perder datos en tablas previas.

**Verification:**
- `uv run alembic upgrade head` corre limpio.
- `uv run mypy app/` pasa.
- En `sqlite3` inspector: `.schema run_steps` muestra la estructura esperada con índices.

---

- [ ] **Unit 3: `RunContext` (Step Tracer) + extensión de `create_agent_run_for_strategy` y `agent_message_repo.append`**

**Goal:** API imperativa que el coordinator usa para abrir/cerrar steps.

**Requirements:** R4, R5, R6, R7.

**Dependencies:** Unit 2.

**Files:**
- Create: `app/workflows/__init__.py`
- Create: `app/workflows/run_context.py`
- Modify: `app/api/services/strategy_runner.py` — `create_agent_run_for_strategy` retorna `tuple[AgentRun, RunContext]`.
- Modify: `app/db/repositories/agent_message_repo.py` — `append()` acepta `run_step_id: int | None = None`.

**Approach:**
- `RunContext` mantiene `db: Session`, `agent_run_id: int`, `_stack: list[tuple[int, StepKind]]` (current_step_id + kind, para validar `attach_message` sin DB query).
- `step(name, kind, payload=None)` es `@asynccontextmanager`. Al entrar: `INSERT` con `parent_step_id = self._stack[-1][0] if self._stack else None`, `db.flush()` (id disponible), push tuple. Al salir: `UPDATE finished_at, status` (`success` si limpio, `failed` si excepción con `str(exc)`, `flagged` si el caller seteo violations en payload con `len > 0`), commit, pop. La excepción se relanza (no se suprime).
- `attach_message(trace)` llama `agent_message_repo.append(..., run_step_id=self._stack[-1][0])`. Raise `RuntimeError` si `self._stack[-1][1] != "agent"`.
- `metrics(...)` setea cols del current step sin cerrarlo.
- `create_agent_run_for_strategy` cambia firma: retorna `(AgentRun, RunContext)`. **Única vía pública.** Los 3 call-sites se actualizan en Unit 4. No hay factory público adicional.

**Patterns to follow:**
- `app/agents/content/strategy_coordinator.py:_persist_trace` (líneas ~230) — qué reemplazamos.
- `agno.agent.Agent.arun()` — ya usado, no se cambia.
- Async context manager: `contextlib.asynccontextmanager`.

**Test scenarios:**
- *Happy path:* abrir un step `kind="workflow"`, dentro un `kind="agent"`, `attach_message(trace)` persiste el message con `run_step_id` correcto, cerrar ambos → DB tiene 2 filas `run_steps` con `status=success` y `finished_at` poblado.
- *Edge case:* `step` con `payload=None` → `payload_json = {}` (no NULL).
- *Error path:* dentro de un step lanzar `ValueError` → al salir el step queda `status=failed`, `error_message="ValueError: ..."`, `finished_at` poblado, la excepción se propaga al caller.
- *Error path:* `attach_message` llamado en step `kind="loop_iter"` → `RuntimeError("attach_message solo dentro de kind=agent")`.
- *Edge case:* anidamiento profundo (5 niveles) — stack se mantiene consistente, sin leak entre runs concurrentes (un `RunContext` por run).
- *Integration:* `create_agent_run_for_strategy` returns tuple, los 3 callers desempaquetan; `mypy` valida la firma nueva.

**Verification:**
- `mypy --strict app/` y `ruff` pasan.
- Smoke vía Unit 4 (no se introduce script ad-hoc en `scripts/`): un trigger real ejerce `RunContext` end-to-end.

---

- [ ] **Unit 4: Refactor del `strategy_coordinator` para usar `RunContext`**

**Goal:** Toda la pipeline emite steps automáticamente.

**Requirements:** R8, R9 (+ consume R4-R7).

**Dependencies:** Unit 3.

**Files:**
- Modify: `app/agents/content/strategy_coordinator.py` (refactor sustancial: ~150 LOC tocadas).
- Modify: `app/jobs/cycle_generation_job.py:18-22` (call site)
- Modify: `app/api/routes/triggers.py:24-27` (call site)
- Modify: `app/api/routes/ui/triggers.py:116-159` (call site)
- Borrar: `_persist_trace` privado del coordinator.

**Approach:**
- `run_strategy_coordinator` recibe `ctx: RunContext` como kwarg requerido. Los 3 call-sites desempaquetan el tuple del helper: `run, ctx = create_agent_run_for_strategy(...)` → `await run_strategy_coordinator(db, client.id, agent_run_id=run.id, ctx=ctx)`.
- Step root: `async with ctx.step("strategy_coordinator", kind="workflow")`. Carga de brand vault, OKRs, commercial dates, weekly trends queda como código del workflow root, sin step propio.
- `async with ctx.step("grid_planner", kind="agent")` envuelve `run_grid_planner` + `attach_message(trace)`. **Tras el call**, el coordinator escribe `ctx._update_payload({"pieces_planned": len(pieces)})` (o equivalente vía `metrics`/payload setter) en el step `grid_planner` antes de salir. Unit 6 lo usa para mostrar `pending: N` mientras el loop avanza.
- Loop por pieza: `async with ctx.step(f"piece-{date}-{platform}", kind="loop_iter", payload={platform, pillar, format, theme, date})`.
- **Nesting consistente entre attempt-0 y retries** (resuelve la asimetría del diagrama original): cada attempt — incluido el primero — se ejecuta dentro de un step `kind="retry"` con `payload.retry_index` (0 para attempt inicial, 1-2 para retries). Cada `retry` contiene como children: `kind="agent"` (copy_generator) + dos `kind="validator"`. Esto produce un árbol simétrico bajo cada `loop_iter` y matchea exactamente la estructura de `_generate_with_retries`.
- Validators: `async with ctx.step(f"validate_{name}", kind="validator", payload={"rule_count": N, "violations": [...]})`. **Status al exit**: `success` si `len(violations) == 0`; `flagged` si `len(violations) > 0`. NO `failed` (el validator corrió bien, encontró findings).
- Aggregate al cierre del run: tras salir del workflow root step, el coordinator llama `metrics = agent_message_repo.aggregate_metrics_by_run(db, run.id)` y `agent_run_repo.update_metrics(run.id, **metrics)` (helper existente). **Source canónico**: `agent_messages`, no `run_steps`. Los containers (workflow/loop_iter/retry) no muestran tokens agregados en UI.
- `_persist_trace` privado se borra. `agent_message_repo.append` recibe `run_step_id` opcional ya extendido en Unit 3.

**Patterns to follow:**
- Estructura procedural existente del coordinator (no se rearquitecta el control de flujo).
- `app/agents/content/grid_planner.py:build_trace` (no se toca; `attach_message` lo consume).
- `MAX_RETRIES_PER_PIECE = 2` se preserva (líneas ~99-118 del coordinator).

**Test scenarios:**
- *Happy path:* trigger con seed Nike; al final hay 1 fila `kind=workflow`, 1 `kind=agent` para `grid_planner` con `payload.pieces_planned=N`, N `kind=loop_iter`, N `kind=retry` con `retry_index=0`, N `kind=agent` para `copy_generator`, ~2N `kind=validator` con `success` o `flagged`. `agent_messages` tienen `run_step_id` populado.
- *Happy path:* validator que detecta 1 violation → step exit con `status=flagged`, `payload.violations` con el detalle.
- *Edge case:* run con 0 pieces → workflow + grid_planner cierran `success`; `pieces_planned=0`; UI no muestra `pending`.
- *Error path:* fallo del SDK en `copy_generator` de pieza 5 → step `agent` queda `failed`; `retry` parent queda `failed`; `loop_iter` parent queda `failed`; workflow root queda `failed`; `agent_run.status=failed`. Pieces 1-4 ya commiteadas siguen en DB.
- *Error path:* pieza con 2 retries fallidos (todas las attempts encontraron violations) → 3 `retry` siblings (`retry_index` 0, 1, 2), cada uno con sus `agent` + validators. `loop_iter` cierra `success` (la pieza pasó a `requiere_revision_manual`, no rompió el run). Validators visibles con `flagged`.
- *Integration:* `agent_run.tokens_used` y `cost_usd` finales coinciden exactamente con `aggregate_metrics_by_run(db, run.id)`. Los step containers no exhiben tokens en UI, solo los `agent` steps.

**Verification:**
- `mypy --strict app/` pasa.
- Smoke con `curl -X POST localhost:8000/api/triggers/generate-cycle/nike` → DB inspector muestra árbol coherente; `agent_run.tokens_used` y `cost_usd` suman desde `agent_messages` sin doble conteo.
- Smoke vía UI: trigger desde `/clients/nike` → agent_run row creado → polling sigue funcionando aunque el partial todavía sea el viejo (R17 viene en Unit 7).

---

- [ ] **Unit 5: Reconciliación de orphan steps al startup + cascada en `mark_failed`**

**Goal:** Tras un crash silencioso del proceso, los `run_steps` no quedan colgados como `running` para siempre.

**Requirements:** R10.

**Dependencies:** Unit 2 (necesita la tabla).

**Files:**
- Modify: `app/main.py` (lifespan startup)
- Modify: `app/db/repositories/agent_run_repo.py` (`mark_failed` cascadea a `run_steps`)
- Modify: `app/db/repositories/run_step_repo.py` (helper `reconcile_orphans_on_startup`)

**Approach:**
- Al startup, antes de `scheduler.start()`: query `SELECT id FROM agent_runs WHERE status IN ('success','failed')`; para cada uno, `UPDATE run_steps SET status='failed', error_message='orphaned: parent run terminated without closing this step', finished_at=COALESCE(finished_at, agent_runs.finished_at) WHERE run_id=? AND status='running'`. Idempotente.
- `agent_run_repo.mark_failed(db, run_id, error)`: además del UPDATE actual a `agent_runs`, hace `UPDATE run_steps SET status='failed', finished_at=NOW(), error_message='cascaded from agent_run failure' WHERE run_id=? AND status='running'`.
- Loggear cantidad de filas reconciliadas con `structlog` (`event="run_steps_reconciled", count=N`).

**Patterns to follow:**
- `app/main.py` lifespan ya tiene scheduler start/stop; sumar el reconcile ANTES del start.
- `app/db/repositories/agent_run_repo.py:mark_failed` actual.

**Test scenarios:**
- *Happy path:* simular crash con `kill -9` durante un run → reiniciar server → al startup, los `run_steps` `running` del `agent_run` (que el cutoff antiguo eventually marcaría failed) quedan reconciliados; el header panel del trace tree NO miente.
- *Edge case:* startup con DB recién migrada y 0 runs históricos → reconcile retorna 0 filas, log informativo, no crashea.
- *Integration:* `mark_failed` invocado desde `_run_strategy_in_background`'s except (en `app/api/routes/ui/triggers.py:115-130`) cascadea — verifica que después de un fail, el árbol del run no tenga ◐ (running) en ningún lado.
- *Edge case:* si un run está `running` actualmente (proceso vivo) y se llama reconcile (ej. en hot-reload de dev), NO toca sus steps (filtra por `agent_runs.status IN ('success','failed')`).
- *Edge case:* `kill -9` durante el reconcile mismo → restart → reconcile re-corre desde cero; idempotente. APScheduler `misfire_grace_time` debe estar configurado para no disparar el cron dos veces si el primer startup nunca alcanzó `scheduler.start()` — verificar setting actual en `app/main.py` lifespan.

**Verification:**
- `kill -9 $PID` durante un run, restart, ir a `/runs/{id}/timeline`: el árbol muestra todos los steps `running` ahora marcados `failed` con el mensaje de orphan.
- Provocar un fail (ej. `ANTHROPIC_API_KEY` inválida) → el árbol post-fail no tiene ◐ activos.

---

- [ ] **Unit 6: Vista trace tree + endpoint `/runs/{run_id}/tree-fragment` + link desde cycle (absorbe Unit 8)**

**Goal:** UI principal con el árbol, polling, header, glyphs, drilldown, link bidireccional cycle ↔ tree.

**Requirements:** R11, R12, R12.1, R13, R14, R14.1, R15, R15.1, R16, R18.

**Dependencies:** Unit 4 (los steps deben existir en DB para haber qué renderizar).

**Files:**
- Modify: `app/api/routes/ui/runs.py` — handler `/runs/{run_id}/timeline` carga `run_steps` y arma árbol; nuevo handler `/runs/{run_id}/tree-fragment` para HTMX swap; soporta `?view=flat`. Acepta query param opcional `origin_cycle_id` para breadcrumb context-aware.
- Modify: `app/api/routes/ui/cycles.py` — `cycles_detail` filtra los `recent_runs` ya cargados por `run.metadata_json.get("cycle_id") == cycle.id` y pasa el match al template.
- Create: `app/templates/runs/tree.html` — vista completa con header panel + breadcrumb + toggle.
- Create: `app/templates/runs/_tree_node.html` — partial recursivo.
- Create: `app/templates/runs/_agent_message.html` — extracto del bloque `agent_messages` reusable.
- Modify: `app/templates/runs/timeline.html` — render plano queda detrás de `?view=flat`; default es el árbol.
- Modify: `app/templates/cycles/detail.html` — link "Ver trace tree del run" en el header del cycle si hay match; breadcrumb desde tree con `?origin_cycle_id=...` retorna al cycle.
- Modify: `app/templates/clients/detail.html` (si necesario) — verificar que los links a runs apunten a la URL nueva (no rompe; URL preservada).

**Approach:**
- **Endpoint completo (`/runs/{run_id}/timeline`):** carga `run_step_repo.list_tree_for_run(run_id)` (selectinload + reconstrucción Python por `parent_step_id`); carga `agent_messages` con `run_step_id IS NOT NULL` y los mapea a `step.message`. Pasa a `tree.html`.
- **Endpoint fragment (`/runs/{run_id}/tree-fragment`):** misma carga pero retorna `<article id="trace-root">`. Si `agent_run.status == "running"`, el `<article>` lleva `hx-trigger="every 1s" hx-get=".../tree-fragment" hx-target="this" hx-swap="outerHTML scroll:no-change focus-scroll:false" aria-live="off"`. Si `status` es terminal, omite los `hx-*`, deteniendo polling.
- **`_tree_node.html` recursivo:** computa `is_open` por heurística R14.1 extendida:
  - Open si `step.status in ("running", "failed", "flagged")`.
  - Open adicionalmente si `step.kind == "agent"` y es el `agent` step más recientemente completado bajo un `loop_iter` aún `running` (preserva la lectura del último response durante la transición).
  - Closed para el resto (`success`, `skipped`).
- **Header del `<summary>`:** `<span aria-hidden="true">{glyph}</span> <span class="step-status">{status_word}</span> {name} <small>...</small> {snippet}`. El status word es **visible**, no `visually-hidden`. Glyphs: `◐` running, `✓` success, `✗` failed, `⚠` flagged, `⊘` skipped.
- **Snippet por kind (R12.1):**
  - `workflow`: vacío.
  - `agent`: vacío en summary.
  - `loop_iter`: `{platform} · {theme[:60]}…`.
  - `validator`: `{payload.rule_count} reglas · {len(payload.violations)} violaciones`.
  - `retry`: `attempt {payload.retry_index}/2 · feedback: {payload.feedback[:60]}…` (retry_index 0 = primer intento).
- **Header panel:** counts vía `Counter` sobre `run_step.status`; tokens/cost desde `agent_run.tokens_used` y `agent_run.cost_usd`. **Pending**: si el `grid_planner` step tiene `payload.pieces_planned`, mostrar `pending: {pieces_planned - count(loop_iter)}` mientras el run está running o failed (este último cubre el caso donde el coordinator murió mid-loop). Si Track A del plan 002 ya shippeo `status_badge.html` con statuses de run, reusar el partial; si no, render inline.
- **Toggle placement:** en `tree.html`, dentro del `<header>` del page después del header panel (acción secundaria al lado de breadcrumb): `<a href="?view=flat">Ver plano</a>`. En `timeline.html` (flat), `<p><a href="/runs/{id}/timeline">Ver árbol (trace tree)</a></p>` inmediatamente después del run header, antes de la lista de mensajes. **Posicionamiento explícito**, no a discreción del implementador.
- **Post-success workflow del operador:** el árbol es la **vista de live observation**. Para post-mortem detallado tras `success`, el flujo es: (a) abrir manualmente los nodos relevantes, o (b) usar `?view=flat` que muestra todos los messages por sequence. La redirección automática `running → success` en el polling lleva al cycle detail (Unit 7), no al árbol — el árbol se accede a demanda.
- **Failed parent + un-executed children:** si grid_planner falla antes del loop, el árbol tiene 2 nodos (`workflow` + `grid_planner`, ambos `failed`) y el header `pending: ?` (sin info). Si falla mid-loop, los `loop_iter` ya commiteados se ven; pending = `pieces_planned - count(loop_iter ya creados)`. Sin nodos sintéticos para "no atendidas" más allá del count del header.
- **Empty state (run pre-Unit-4 sin steps):** si `count(run_steps WHERE run_id=?) == 0`, el árbol renderiza un mensaje `Este run es anterior al trace tracer. <a href="?view=flat">Ver render plano</a>`.
- **Cycle ↔ tree (de Unit 8):** `cycles.py` filtra `recent_runs` ya cargado por `run.metadata_json.get("cycle_id") == cycle.id`. Si match: link en `detail.html` apunta a `/runs/{run.id}/timeline?origin_cycle_id={cycle.id}`. El breadcrumb de `tree.html` lee `origin_cycle_id` y agrega el cycle al breadcrumb (`Dashboard > Cliente > Cycle X > Run Y trace`). Si no hay `origin_cycle_id`, breadcrumb termina en cliente.
- **Bench (gating):** seed sintético con 100 nodos; medir P95 de `tree-fragment`. **Si P95 > 500ms, Unit 6 NO cierra hasta** que se implemente Plan B (render flat + CSS indent en `_tree_node.html`) y P95 vuelva a < 500ms.

**Patterns to follow:**
- `app/templates/runs/timeline.html` para la estructura general.
- `app/templates/runs/_polling.html` para el patrón de auto-stop por omisión de atributos.

**Test scenarios:**
- *Happy path:* run con 24 piezas + retries en pieza 7. Árbol muestra `workflow` abierto, `grid_planner` cerrado (success), 24 `loop_iter` cerrados excepto pieza 7 (open por status `failed`/`flagged` o por contener un agent recién completado). Pending count refleja avance.
- *Happy path:* polling 1s mientras running; árbol crece sin reload; al terminar, polling se detiene.
- *Happy path:* validator con violations → glyph `⚠`, status `flagged`, abierto por default.
- *Edge case:* run apenas iniciado (1 nodo workflow running): root abierto, header `0 success · 1 running · 0 failed · pending: ?`.
- *Edge case:* run terminado con `success`: árbol cerrado salvo workflow root, link `?view=flat` visible en header.
- *Edge case:* run pre-Unit-4 (0 run_steps): renderiza empty state con link a flat.
- *Error path:* run que falló en grid_planner (sin loop_iter): 2 nodos failed abiertos con error_message inline.
- *Integration:* `?view=flat` retorna el render plano viejo; toggle navega bidireccionalmente.
- *Integration:* desde `/clients/nike/cycles/{id}` el link al árbol pasa `origin_cycle_id`; breadcrumb del árbol incluye el cycle.
- *Integration a11y:* status word visible adyacente al glyph en cada `<summary>`.
- *Performance gate:* P95 de `/runs/{run_id}/tree-fragment` con 100 nodos < 500ms; si excede, Plan B implementado antes de cerrar Unit.

**Verification:**
- Smoke navegando `/runs/{id}/timeline` durante y después de un run real.
- DevTools network: cada 1s una request mientras running; cero después.
- `mypy` y `ruff` pasan.
- Bench performance ejecutado y registrado.

---

- [ ] **Unit 7: Polling partial usa último `loop_iter` running con regla concreta**

**Goal:** El partial de la pantalla de trigger deja de adivinar; muestra el paso real.

**Requirements:** R17.

**Dependencies:** Unit 4 (necesita steps), Unit 5 (orphans saneados).

**Files:**
- Modify: `app/api/routes/ui/triggers.py` — endpoint `/api/runs/{run_id}/status` consulta `run_steps` para derivar texto principal/secundario; pasa al template.
- Modify: `app/templates/runs/_polling.html` — reemplaza guess-by-elapsed (líneas 34-42) por las dos líneas derivadas del estado real.

**Approach:**
- Query: `SELECT * FROM run_steps WHERE run_id=? AND status='running' ORDER BY started_at`.
- **Texto principal:** del último `loop_iter` running (si existe). Cuenta `loop_iter` con `status='success'` bajo el workflow root → `N`; total = count `loop_iter` total bajo el workflow root → `total`. Formato: `"Generando pieza {N} de {total}"`. Si todavía no hay loop_iters (fase planning): `"Planificando grid (Grid Planner)"`.
- **Texto secundario:** dentro del `loop_iter` running, encontrar el deepest `kind != loop_iter` running. Por kind:
  - `agent` con `name="copy_generator"`: `"Generando copy"`
  - `validator`: `"Validando {name}"`
  - `retry`: `"Reintentando ({payload.retry_index}/2)"`
- Cuando `status` global del run pasa a `success`: el partial mantiene la lógica de redirect actual al cycle (no se toca).
- Cuando pasa a `failed`: muestra `error_message` con link al trace tree (link nuevo que no existía).
- `state.cycle_id` existe en el endpoint actual y se usa para el redirect; preservarlo.

**Patterns to follow:**
- `app/templates/runs/_polling.html` actual.
- `app/api/routes/ui/triggers.py:run_status` (endpoint actual).

**Test scenarios:**
- *Happy path:* durante el run, el partial muestra `"Generando pieza 7 de 24 · Generando copy"`, luego `"Generando pieza 7 de 24 · Validando brand_compliance"`, luego `"Generando pieza 8 de 24 · Generando copy"`.
- *Happy path:* fase inicial (antes del primer loop_iter): `"Planificando grid (Grid Planner)"`.
- *Edge case:* run en retry: `"Generando pieza 7 de 24 · Reintentando (1/2)"`.
- *Edge case:* run sin steps todavía (delay de race condition entre INSERT y poll): partial cae a un fallback `"Iniciando run..."`.
- *Error path:* run failed: muestra `error_message` + link `Ver árbol`.
- *Integration:* el redirect a cycle en `success` sigue funcionando idéntico a hoy.

**Verification:**
- Smoke: trigger desde `/clients/nike`, observar el polling — sin recargas se actualiza con el progreso real.
- Comparación visual: hoy decía `"Esto está tomando más de lo esperado…"` después de 5 min; ahora dice algo concreto.

---

## System-Wide Impact

- **Interaction graph:** el `RunContext` se inyecta vía `create_agent_run_for_strategy` y se propaga a `run_strategy_coordinator`. Cualquier nuevo entry point al coordinator debe usar el helper. La cron, JSON API, y UI HTMX trigger se actualizan en Unit 4. La regla de "caller-creates-the-agent-run" del brain se preserva y se extiende a "caller-creates-the-RunContext".
- **Error propagation:** las excepciones siguen propagándose como antes. `RunContext.step` NO suprime — re-raise tras marcar el step como `failed`. El coordinator viejo `try/except mark_failed` sigue funcionando; ahora `mark_failed` cascadea a `run_steps` (Unit 5). Para crashes silenciosos (kill -9), Unit 5 reconcilia al startup.
- **State lifecycle risks:**
  - **Doble conteo** evitado: `agent_run.tokens_used`/`cost_usd` se siguen agregando desde `agent_messages` (NO desde `run_steps`).
  - **Commit-per-piece preservado**: Unit 4 NO fusiona la persistencia de la pieza con el lifecycle del step. La pieza commitea cuando termina, el step commitea cuando sale del context manager. Pueden quedar levemente desfasados; aceptable.
  - **`db.flush()` en step entry** asegura que `step.id` esté disponible para anidamiento sin commit prematuro. El commit final es al exit.
  - **Orphan run_steps**: Unit 5 garantiza idempotencia al startup.
- **API surface parity:** el JSON API trigger (`app/api/routes/triggers.py`) y la UI HTMX trigger (`app/api/routes/ui/triggers.py`) y la cron (`app/jobs/cycle_generation_job.py`) reciben todas el cambio de tuple. Si hay algún consumer externo del JSON trigger response (no debería: response es un schema fijo), mantener compatible. **Verificado:** los 3 call-sites del helper son los únicos.
- **Integration coverage:** smoke run end-to-end con seed_dev_data prueba: writer-coordinator + reader-polling concurrentes (R3.1 WAL es esencial), `<details>` open-by-default heuristic, redirect on success, error path en retry, cascada en mark_failed.
- **Unchanged invariants:**
  - `agent_messages` schema actual (excepto FK opcional sumada).
  - `agent_run_repo.aggregate_metrics_by_run` y su contrato de tokens/cost finales.
  - URL `/runs/{id}/timeline` (preservada con render distinto).
  - Polling endpoint `/api/runs/{run_id}/status` (preservado, lógica cambia internamente).
  - Bind `127.0.0.1` y `ALLOW_NON_LOOPBACK=1` footgun (no se introduce auth).
  - Concurrencia de runs por cliente (cutoff 30 min) y mark_failed semantics existentes (extendidas, no rotas).

## Risks & Dependencies

| Riesgo | Mitigación |
|---|---|
| **SQLite contention** entre writer (coordinator escribiendo ~80-100 steps + commits) y reader (polling 1s). | Unit 1 habilita WAL + busy_timeout=5000. Smoke verifica zero `database is locked` en logs. Si aparece, agregar retry decorator al reader (no esperado). |
| **Render P95 > 500ms** con 100 nodos en Jinja recursivo. | Bench en Unit 6 con seed sintético antes de cerrar. Plan B: render flat con CSS indent (cambio aislado a `_tree_node.html`). |
| **Refactor del coordinator** rompe el flujo procedural sutilmente (ej. orden de `db.commit()` cambia). | Unit 4 preserva commit-per-piece y aggregate semantics. Smoke compara DB pre/post para que `agent_run.tokens_used` sea idéntico al run anterior con misma input. |
| **Cutover** deja `agent_messages` viejos sin `run_step_id`. | Aceptado: no se renderizan en el árbol; sí en `?view=flat`. Documentado en Open Questions deferred. |
| **`<details>` colapsando post-success** frustra al operador en post-mortem. | Toggle `?view=flat` siempre disponible. Si en uso real fricciona, evaluar default `?view=flat` post-completion automáticamente (deferred). |
| **`StepKind` enum drift** cuando el segundo workflow agregue un kind. | `Literal` + render genérico para kinds desconocidos (ícono neutro + name) ya cubierto por R19 design principle; el bug si aparece es un `TypeError` de mypy, no runtime. |
| **`db.flush()` en cada step entry** agrega round-trips a SQLite. ~80 flushes + ~80 commits por run. | WAL + sync mode default acepta este volumen sin problema. Si bench muestra problema, evaluar batchear updates de `metrics` (deferred). |
| **Orphan reconciliation al startup** corre antes del scheduler — si la query es lenta con miles de runs históricos, demora el boot. | Index `(run_id, status)` cubre la query. Idempotente: pasos posteriores marcados ya `failed` se ignoran. Filtros por `agent_runs.status terminal` acotan el scope. |

## Documentation / Operational Notes

- **Brain update post-merge:** correr `/brain ingest` para que `brain/components/agents-content.md`, `brain/components/db.md`, `brain/components/web.md` reflejen el `RunContext` y la nueva tabla. El quirk `caller-creates-the-agent-run` se extiende a `caller-creates-the-RunContext`.
- **CLAUDE.md update:** sección "Implemented today" suma la línea sobre trace tree + Step Tracer. Sección "Persistencia" suma `run_steps` a las 7 tablas.
- **No nuevos `.env` vars** ni nuevas dependencias en `pyproject.toml`. Cero impacto operacional.
- **Migración:** `alembic upgrade head` corre limpio en deploy. Para rollback, `alembic downgrade -1` revierte la creación de `run_steps` y la columna `agent_messages.run_step_id`. Datos de `run_steps` se pierden (esperado en rollback).
- **Smoke checklist post-deploy:**
  1. `curl http://localhost:8000/health/detailed` retorna ok.
  2. `sqlite3 data/app.db "PRAGMA journal_mode;"` retorna `wal`.
  3. Trigger manual de Nike vía UI → trace tree visible en vivo, polling cada 1s.
  4. Provocar fail (clave inválida) → árbol muestra root failed, error inline, link funciona.
  5. `kill -9` mid-run → restart → reconcile log con `count > 0`.
  6. Con seed sintético de 100 nodos, hit `/runs/{id}/tree-fragment` 100 veces; P95 < 500ms (registrar el número).
  7. Durante el smoke run, `grep 'database is locked' logs/` retorna cero matches.
  8. Durante un run de 5 min, network panel muestra ≥285/300 polls exitosos (>95%).

## Inversion — How This Ships and Still Fails

Antes de empezar, nombramos los modos en que el plan puede merguear limpio y aún así no entregar valor, con la señal más barata que lo detectaría dentro de 2-4 semanas:

1. **Operador no mira runs en vivo.** Trigger biweekly, operador dispara y se va. La live observation del árbol queda sin uso; solo el flat post-mortem importa, y Unit 6 está sobreingenierada. *Señal:* loggear acceso a `/runs/{id}/timeline`. Si en 4 semanas hay <5 hits durante runs `running`, recortar Unit 6 a render minimalista.
2. **Refactor de Unit 4 introduce bug de commit ordering.** Smoke con seed Nike pasa (deterministic happy path), pero un retry-con-validator-failed en producción produce partial state corruption. *Señal:* después del primer biweekly real, comparar `agent_run.tokens_used` agregado contra suma directa de `agent_messages` por una semana; cualquier discrepancia = bug de instrumentación.
3. **R14.1 heurística post-success frustra al operador.** Si post-mortem termina siendo el use case dominante, el árbol con todo cerrado es peor que la lista plana. *Señal:* contar uso de `?view=flat` post-completion. Si >70% de visitas a runs terminados van a flat, default-flag default a flat post-completion.

## Sources & References

- **Origin document:** [docs/brainstorms/2026-05-02-agent-trace-tree-requirements.md](../brainstorms/2026-05-02-agent-trace-tree-requirements.md)
- **Companion:** [docs/plans/2026-05-02-002-feat-ui-clarity-and-settings-plan.md](2026-05-02-002-feat-ui-clarity-and-settings-plan.md) — R16b subsumido por R17 acá (ya borrado del companion brainstorm). Sequencing: este plan ejecuta primero.
- **Institutional learning:** [docs/solutions/best-practices/sqlalchemy-mutabledict-json-columns-2026-05-02.md](../solutions/best-practices/sqlalchemy-mutabledict-json-columns-2026-05-02.md)
- **Brain quirk relevante:** `brain/components/agents-content.md` — quirks `caller-creates-the-agent-run`, `commit-per-piece-leaves-cycle-in-draft`, `agent-trace-as-canonical-envelope` (los tres se preservan, el primero se extiende a `caller-creates-the-RunContext`).
- **Related code:**
  - `app/agents/content/strategy_coordinator.py` (refactor en Unit 4)
  - `app/db/models/agent_run.py:37-39` (patrón MutableDict)
  - `app/db/repositories/agent_message_repo.py:13-41` (firma a ampliar)
  - `app/jobs/cycle_generation_job.py:18`, `app/api/routes/triggers.py:24`, `app/api/routes/ui/triggers.py:159` (call-sites)
  - `app/api/routes/ui/runs.py:39-56` (handler reemplazado en Unit 6)
  - `app/api/routes/ui/cycles.py` (link al árbol absorbido en Unit 6)
  - `app/templates/runs/{timeline,_polling}.html`, `app/templates/cycles/detail.html` (templates tocados)
  - `migrations/versions/3fc0b6d7eb50_add_notion_sync_columns_to_content_.py` (head; nueva migración desciende)
