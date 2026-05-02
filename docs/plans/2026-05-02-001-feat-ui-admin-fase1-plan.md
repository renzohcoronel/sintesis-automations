---
title: "feat: UI administrativa custom — Fase 1 (HITL sobre pieces + timeline de runs)"
type: feat
status: active
date: 2026-05-02
origin: docs/brainstorms/2026-05-02-ui-admin-custom-requirements.md
---

# feat: UI administrativa custom — Fase 1 (HITL sobre pieces + timeline de runs)

## Overview

Construir el MVP de la UI custom (Jinja2 + HTMX, mismo proceso `uvicorn`) que cubre el bloqueante operativo del cron biweekly: poder aprobar/editar piezas que cayeron en `requiere_revision_manual` desde el navegador, y ver los mensajes input/output entre los agentes con tokens/costo de cada run. Sustituye la promesa original de "AgentOS UI embebida" con una vista controlada por nosotros, alimentada por dos tablas nuevas (`content_pieces`, `agent_messages`) y un refactor mínimo del coordinator procedural para persistir cada pieza al cerrar su loop y capturar las métricas (`RunOutput.metrics`) de cada `Agent.arun()`.

Sin auth (bind hard a `127.0.0.1` enforced en código), sin sync a Notion, sin CRUD de clientes ni editor de prompts/brand vault. Esos quedan para Fase 2.

## Problem Frame

Hoy el cron biweekly genera 15-30 piezas por cliente y deja en memoria una lista `requiere_revision_manual` que no se persiste. Si una pieza falla validación 2 veces, se descarta — la única forma de recuperarla o aprobarla pese a violaciones es SQL directo + edición manual del cycle. Adicionalmente, los mensajes entre Strategy Coordinator → Grid Planner → Copy Generator solo viven en logs `structlog` en stdout; tokens y costo no se persisten (`agent_runs.tokens_used` / `cost_usd` están nullable y nunca se popular). El equipo no tiene un loop de feedback humano sobre el output del LLM y no puede auditar el costo por cliente/cycle.

(Ver origen: `docs/brainstorms/2026-05-02-ui-admin-custom-requirements.md`)

## Requirements Trace

- **R1.** Una pieza en `requiere_revision_manual` se aprueba con override (razón obligatoria 20–500 chars) desde el browser y queda como `aprobado_con_override` en SQLite. (Origen: F1.R3b, success criterion 1)
- **R2.** Una pieza se edita manualmente (campos LLM: `copy`, `cta`, `hashtags`, `design_notes`); los validators se re-ejecutan; si pasa queda `borrador_ia`, si falla muestra violaciones nuevas sin perder el contenido editado. (Origen: F1.R3b, success criterion 2)
- **R3.** La vista timeline muestra los mensajes input/output (system + user prompts + response) de cada agente del run con tokens y costo. (Origen: F1.R2, success criterion 3)
- **R4.** El trigger manual devuelve `run_id` y el polling detecta `success`/`failed`/timeout (10 min) correctamente. Acepta `weekly_trends_json` validado contra schema Pydantic. Devuelve 409 si hay run activo (`running` + `started_at > now - 30min`) para el cliente. (Origen: F1.R4, success criterion 4)
- **R5.** El servidor escucha solo en `127.0.0.1` enforced en código. Cambiar el bind requiere implementar Fase 2 auth primero. (Origen: decisión load-bearing #11, success criterion 5)
- **R6.** `mypy --strict app/` y `ruff check app/` siguen verdes. (Origen: success criterion 6)

## Scope Boundaries

- **No** se usa AgentOS UI / agent-ui, ni embebida ni linkeada externamente (decisión #5).
- **No** HITL real entre agentes: sin pausa/resume entre Grid Planner y Copy Generator.
- **No** se migra el orquestador a Agno `Team` / `Workflow` (decisión #1).
- **No** se permite editar campos estructurales de pieza (`date`, `platform`, `pillar`, `format`, `theme`) desde la UI; errores estructurales requieren regenerar el cycle (decisión #12).
- **No** se publica a Notion, Metricool ni Later. El sync a Notion DB Grilla queda fuera del MVP.
- **No** auth, **no** RBAC, **no** rate limiting, **no** CSRF token (la mitigación es el bind a loopback, enforced en código).
- **No** cancelación de runs en curso.
- **No** editor visual de prompts con preview LLM ni A/B testing.
- **No** SPA. Sin Node, sin build de frontend.
- **No** `validators_rules_hash` warning en MVP (diferido a Fase 2; ver Deferred).
- **No** botón disabled preventivo por concurrencia (server-side 409 es suficiente para single-user MVP).

### Deferred to Separate Tasks

- **CRUD de clientes vía UI**: Fase 2 (R5 del origen).
- **Brand Vault editor + reindex**: Fase 2 (R6 del origen).
- **Editor de prompts con SQLite source-of-truth**: Fase 2 (R7 del origen).
- **Trigger UI completa**: Fase 2 (R8 del origen). El `F1.R4` actual es minimal y será reemplazado.
- **Auth single-user**: Fase 2 (R9 del origen).
- **Sync a Notion DB Grilla**: Fase 2 (R10 del origen).
- **`validators_rules_hash` warning**: detección de drift de reglas tras override. Útil cuando hay flujo HITL en uso real; en MVP single-user con un cliente, agrega complejidad sin caso ejercitado. Se persistirá la columna nullable en MVP para no requerir migración futura, pero la lógica de cómputo y warning es Fase 2.
- **Actualización de `CLAUDE.md`**: incluida en este plan como Unit 6 (housekeeping del propio plan).

## Context & Research

### Relevant Code and Patterns

- `app/db/models/{client.py,okr.py,content_cycle.py,agent_run.py}` — convención SQLAlchemy 2.0: `Mapped[T] + mapped_column(...)`, FK con `index=True`, `JSON` para listas/dicts, `String(N)` para enums (no `sa.Enum`), `created_at` con `server_default=func.now()`, **no `updated_at`** en ningún modelo del repo.
- `app/db/repositories/{client_repo.py,agent_run_repo.py}` — funciones módulo-level (no clases), primer arg `db: Session`, **los repos hacen commit y refresh ellos mismos**.
- `app/agents/content/strategy_coordinator.py` — orquestador procedural **`async def`** (no sync). Líneas 110-118: cycle row creado y commiteado antes del agent_run. `_load_brand_rules(client_slug)` línea 38 (privado, lee `brand_vaults/{slug}.md`). `_validate_piece` línea 54 invoca `validate_brand_compliance(piece, brand_rules)` y `validate_format(piece, client_slug=...)`. `_generate_with_retries` líneas 62-91 con `MAX_RETRIES_PER_PIECE = 2`. `mark_finished(db, run.id, output_hash=...)` línea 187 — **no pasa tokens/cost hoy**.
- `app/jobs/cycle_generation_job.py:18` — el cron biweekly invoca `await run_strategy_coordinator(db, client.id)` sin run_id externo. Si la firma cambia, el cron también debe actualizarse.
- `app/validators/{brand_compliance.py,format_validator.py}` — funciones puras `(piece, brand_rules) -> ValidationResult` y `(piece, client_slug=None) -> ValidationResult` desde `app/schemas/validation.py`.
- `app/api/routes/{health.py,clients.py,triggers.py}` — `APIRouter()` module-level, `prefix` y `tags` en `app/main.py:42-44`, `db: Session = Depends(get_db)` desde `app/api/deps.py`. **No hay global exception handlers**.
- `app/api/deps.py` — `get_db()` usa `try/finally` con `SessionLocal().close()`. La sesión se cierra al salir del handler. **Background tasks deben crear su propia sesión** vía `SessionLocal()`.
- `app/schemas/client.py` — Pydantic v2: `model_config = ConfigDict(from_attributes=True)`, `Field(min_length, max_length)`, `@field_validator(...) @classmethod`.
- `migrations/env.py:12` — hace `from app.db import models  # noqa: F401`. **El `app/db/models/__init__.py` es load-bearing**: cualquier modelo no importado allí queda invisible para `alembic revision --autogenerate`.
- `app/core/types.py` — todos los enums son `Literal[...]`. `PieceStatus` ya existe con 6 valores. `RunStatus = Literal["running", "success", "failed"]`.
- `app/main.py` — **no monta `Jinja2Templates` ni `StaticFiles` hoy**. `pyproject.toml` no lista `jinja2` ni `python-multipart`.
- Agno SDK (`agno[os]>=2.0`, instalado v2.6.4): la dataclass se llama **`RunOutput`** (no `RunResponse`), su atributo `metrics` es de tipo `RunMetrics` con campos `input_tokens`, `output_tokens` y **`cost`** (no `cost_usd`). Verificado en `.venv/lib/python3.11/site-packages/agno/run/agent.py:610` y `agno/metrics.py:279`.
- Starlette `Jinja2Templates(directory=...)` ya configura `jinja2.Environment(loader=loader, autoescape=jinja2.select_autoescape())` por default. Aplica autoescape a `.html`/`.htm`/`.xml`/`.xhtml`. **No acepta `autoescape` como kwarg directo** — para forzar autoescape sobre todos los templates, pasar un `env` custom: `Jinja2Templates(env=Environment(loader=..., autoescape=True))`.

### Institutional Learnings

- `docs/solutions/` no existe. La fuente análoga es `brain/`. Ningún componente relevante tiene quirks documentadas.

### External References

External research no disparada — los patrones de SQLAlchemy 2.0, FastAPI/Pydantic v2 son sólidos en el repo. Jinja2/HTMX son net-new pero standard.

## Key Technical Decisions

- **Bind a `127.0.0.1` hardcoded en `app/main.py`**: el bloque `if __name__ == "__main__": uvicorn.run(app, host="127.0.0.1", port=8000)` y, además, un middleware de startup que aborta si `os.getenv("ALLOW_NON_LOOPBACK")` no es `"1"`. Sin auth, esto es la única protección y debe ser código, no documentación.
- **`Jinja2Templates` con `Environment(autoescape=True)` explícito**. Se construye en `app/api/deps.py` como singleton vía `Environment(loader=FileSystemLoader("app/templates"), autoescape=True)` y se pasa a `Jinja2Templates(env=...)`. Todos los templates HTML quedan autoescaped sin depender del filtro de extensión por default. Ningún template usa `| safe`.
- **`PieceStatus` ampliado** con un valor nuevo: `aprobado_con_override` (total 7 valores). El brainstorm asumía `requires_manual_review` (inglés) pero el repo usa `requiere_revision_manual` (español) — el plan respeta lo existente. Nota: `Mapped[str] = mapped_column(String(30))` es libre; el Literal sirve solo como type-hint en repos y handlers, no como constraint SQL. Aceptado por simplicidad SQLite (no `CheckConstraint`).
- **Commit per pieza** en el coordinator: cada pieza se persiste en su propia transacción al cerrar su loop. Si el run crashea, las pieces ya generadas quedan persistidas y el cycle queda con `status="draft"`.
- **`agent_runs.tokens_used` y `cost_usd` se popular** sumando los `agent_messages.tokens_in/out/cost_usd` del run en `mark_finished`. Fuente: `RunOutput.metrics.input_tokens` / `.output_tokens` / `.cost` de cada `Agent.arun()`. La firma de `mark_finished` ya acepta `tokens_used: int | None` y `cost_usd: float | None` — solo hay que pasarlos.
- **`agent_messages.content` shape**: `{"system": str, "user": str, "response": str, "model": str, "finish_reason"?: str}`. El `system` es el contenido de `load_prompt(...)`; el `user` es el mensaje pasado a `agent.arun(...)` (el payload con piece JSON, feedback, etc.); el `response` es `result.content`. Captura suficiente para evals y debugging futuros sin guardar el request HTTP completo.
- **Lifecycle del session en BackgroundTasks**: el handler crea el `agent_run` row con la sesión del request (`db: Session = Depends(get_db)`) y devuelve `run_id`. El BackgroundTask **abre su propia `SessionLocal()`** al arrancar (no reusa la del handler, que ya está cerrada). El coordinator se invoca dentro del task con esa sesión nueva.
- **Refactor del entry point del coordinator**: nueva firma pública `async def run_strategy_coordinator(db: Session, client_id: int, agent_run_id: int, weekly_trends: list[dict] | None = None) -> CycleOutput`. El handler crea el `agent_run` antes; el cron `app/jobs/cycle_generation_job.py` se actualiza para hacer lo mismo (`run = agent_run_repo.create(...)` antes de invocar el coordinator). Una helper privada `_create_agent_run_for_strategy(db, client_id) -> AgentRun` consolida la creación.
- **Polling lee `agent_runs` por `run_id` específico** (devuelto por el trigger). `GET /api/runs/{run_id}/status` además **valida pertenencia al cliente del slug en URL** para no leak runs de otros clientes (defense-in-depth ahead of Fase 2 auth).
- **Concurrencia con cutoff temporal**: el check 409 query es `WHERE client_id = ? AND agent_name = "strategy_coordinator" AND status = "running" AND started_at > now() - interval '30 minutes'`. Esto previene locks permanentes por crashes silenciosos del proceso (el row queda en `running` para siempre, pero el cutoff lo ignora). Si quedan runs huérfanos antes del cutoff, la UI puede mostrarlos pero no bloquean nuevos triggers.
- **`compute_validators_rules_hash` y warning**: **diferido a Fase 2**. La columna `validators_rules_hash CHAR(64) NULL` se persiste en MVP (para no requerir migración futura), pero el cómputo y la lógica de comparación viven en Fase 2. En MVP queda siempre `NULL`.
- **El form de "Editar manualmente"** mantiene el contenido editado entre intentos fallidos: el handler renderiza el mismo template con `edit_values: dict` en el contexto, pre-llenando los `<textarea>`/`<input>` con `{{ edit_values.copy }}` etc. HTMX hace `hx-swap=outerHTML` sobre el form completo (`<form id="edit-form-{piece_id}">`).
- **Vendoring de Pico.css y HTMX**: Pico 2.0.6 y HTMX 1.9.12, archivos en `app/static/vendor/`. Decisión deliberada de no usar CDN: deploy local-only, evita dependencia de egress.
- **Migración Alembic única** que agrega ambas tablas (`content_pieces`, `agent_messages`) — incremental sobre la baseline `f2881dbef2fb`. Mensaje sugerido: `add_content_pieces_and_agent_messages`.

## Open Questions

### Resolved During Planning

- **¿Granularidad de `agent_messages.content`?** → `{system, user, response, model, finish_reason?}` JSON. Resuelto.
- **¿Granularidad transaccional del commit per pieza?** → Una transacción por pieza.
- **¿Polling 409 (run en curso)?** → Server responde 409; sin disable preventivo del botón en MVP. Resuelto.
- **¿Versión de Pico.css y HTMX?** → Pico 2.0.6, HTMX 1.9.12.
- **¿Reconciliar `requires_manual_review` (brainstorm) vs `requiere_revision_manual` (código)?** → Usar el existente en español.
- **¿Lifecycle del session en BackgroundTasks?** → El task abre su propia `SessionLocal()`. Resuelto.
- **¿Cómo se actualiza el cron job?** → Mismo entry point nuevo (`run_strategy_coordinator(..., agent_run_id=run.id)`); `cycle_generation_job.py` se modifica.

### Deferred to Implementation

- **Manejo de errores cuando `RunOutput.metrics` retorna `None` o tokens parciales** (Agno reporta quirks en streaming, ver issues #3161, #2310): persistir lo que venga, dejar nullable los campos que falten. Si el agregado del run da 0 tokens, structlog warning. Test de smoke: tras el primer run real, asertar `tokens_used > 0` manualmente.
- **Layout exacto del template base** (`templates/base.html`): nav global con breadcrumb. Detalle visual al implementar.
- **Mensaje del 422 cuando `weekly_trends_json` falla parsing**: distinguir "JSON inválido" vs "shape incorrecta" en el detail.
- **Mapeo de `PieceStatus` (7 valores) a clases Pico (`default`, `success`, `warning`, `error`)**: tabla concreta a definir en `_components/status_badge.html`. Sugerido: `borrador_ia → success`, `requiere_revision_manual → error`, `aprobado_con_override → warning`, otros → default.

## High-Level Technical Design

> *Este diagrama ilustra el flujo de datos del MVP y es guía direccional para review, no especificación de implementación.*

### Flujo de un cycle con persistencia

```mermaid
sequenceDiagram
    participant H as POST /clients/{slug}/generate
    participant BT as BackgroundTask (SessionLocal nuevo)
    participant C as run_strategy_coordinator
    participant GP as run_grid_planner
    participant CG as run_copy_generator (per piece)
    participant V as validators
    participant DB as SQLite

    H->>DB: INSERT agent_runs (status="running")
    H->>DB: INSERT content_cycles (status="draft")
    H-->>UI: 202 {run_id}
    H->>BT: schedule (run_id)
    BT->>C: arun(db, client_id, agent_run_id=run_id, weekly_trends)
    C->>GP: arun(prompt + brand vault + okrs + trends)
    GP-->>C: RunOutput{content, metrics}
    C->>DB: INSERT agent_messages (system, user, response, metrics)
    GP-->>C: skeletons[]
    loop por cada skeleton
        C->>CG: arun(prompt + skeleton + brand vault)
        CG-->>C: RunOutput{content, metrics}
        C->>DB: INSERT agent_messages (system, user, response, metrics)
        C->>V: validate_brand_compliance + validate_format
        V-->>C: violations[]
        alt violations & retries < 2
            C->>CG: arun con feedback
            CG-->>C: RunOutput{content, metrics}
            C->>DB: INSERT agent_messages (retry input + output + metrics)
        end
        C->>DB: INSERT content_pieces (status, violations) [commit per pieza]
    end
    C->>DB: UPDATE agent_runs SET status="success", tokens_used=SUM, cost_usd=SUM, finished_at=NOW
```

### Máquina de estados de `ContentPiece`

```mermaid
stateDiagram-v2
    [*] --> borrador_ia: validators pass
    [*] --> requiere_revision_manual: validators fail after 2 retries
    requiere_revision_manual --> aprobado_con_override: POST approve-override (reason ≥20 chars)
    requiere_revision_manual --> borrador_ia: POST edit + revalidation passes
    requiere_revision_manual --> requiere_revision_manual: POST edit + revalidation fails (violations updated)
    requiere_revision_manual --> aprobado_con_override: POST edit + override sobre versión editada
    borrador_ia --> [*]: terminal (sin transiciones desde UI en MVP)
    aprobado_con_override --> [*]: terminal (sin transiciones desde UI en MVP)
```

> **Nota**: que los estados terminales no permitan re-edición desde UI es decisión consciente del MVP. Si necesidad operacional emerge, abrir POST adicional `/pieces/{id}/reopen` en Fase 2.

## Implementation Units

- [ ] **Unit 1: Setup base — Jinja2 + HTMX + StaticFiles + bind 127.0.0.1**

**Goal:** Crear el scaffolding HTML/asset/template. Mountar `Jinja2Templates` con `Environment(autoescape=True)` explícito y `StaticFiles`. Vendorear Pico.css 2.0.6 y HTMX 1.9.12. Forzar bind a 127.0.0.1 en código.

**Requirements:** R5, R6.

**Dependencies:** ninguna.

**Files:**
- Modify: `pyproject.toml` — agregar `jinja2 ^3.1` y `python-multipart ^0.0.9`.
- Modify: `uv.lock` — regenerado por `uv sync`.
- Modify: `app/main.py` —
  - `app.mount("/static", StaticFiles(directory="app/static"), name="static")`.
  - Bloque `if __name__ == "__main__":` invoca `uvicorn.run(app, host="127.0.0.1", port=8000)` hardcoded.
  - Startup event que asserta: si `os.getenv("ALLOW_NON_LOOPBACK") != "1"`, el server debe estar en loopback (validación best-effort vía socket inspection o env-only); si no, abort.
- Modify: `Makefile` o `README.md` — documentar `uv run uvicorn app.main:app --reload --host 127.0.0.1`.
- Modify: `app/api/deps.py` — agregar singleton:
  ```python
  _env = Environment(loader=FileSystemLoader("app/templates"), autoescape=True)
  templates = Jinja2Templates(env=_env)
  ```
- Create: `app/static/vendor/pico.min.css` — vendor de Pico 2.0.6.
- Create: `app/static/vendor/htmx.min.js` — vendor de HTMX 1.9.12.
- Create: `app/static/css/app.css` — placeholder vacío.
- Create: `app/templates/base.html` — layout con nav y `{% block content %}`.

**Approach:**
- Vendoring manual: descargar las dos files de unpkg con `wget` y commitearlas.
- `Jinja2Templates(env=...)` es la única forma de forzar `autoescape=True` en todos los templates (no solo `.html`) en Starlette.
- Bind hardcoded en `__main__` es la línea de defensa principal. La env var `ALLOW_NON_LOOPBACK` es un escape hatch documentado para Fase 2.

**Patterns to follow:** [docs.fastapi.tiangolo.com/advanced/templates/](https://fastapi.tiangolo.com/advanced/templates/), Jinja2 `Environment` docs.

**Test scenarios:**
- Happy path: `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` arranca y `curl http://127.0.0.1:8000/static/vendor/pico.min.css` devuelve 200.
- Edge case: arrancar con `--host 0.0.0.0` sin `ALLOW_NON_LOOPBACK=1` → el startup event aborta el server.
- Integration: `mypy --strict app/` y `ruff check app/` verdes.
- Test expectation: smoke manual (consistente con ausencia de pytest en el repo).

**Verification:**
- Assets `/static/vendor/{pico.min.css,htmx.min.js}` servidos.
- `app/templates/base.html` y `app/api/deps.py:templates` exportados.
- Server arranca solo en loopback por default.

---

- [ ] **Unit 2: Persistencia — `ContentPiece` + `AgentMessage` + refactor del coordinator y cron**

**Goal:** Crear los modelos SQLAlchemy y migración. Refactorear `run_strategy_coordinator` y el cron `cycle_generation_job` para (a) crear `agent_run` row antes del invocador, (b) commit per pieza, (c) capturar input/output/metrics de cada `Agent.arun()`, (d) agregar tokens y costo al cerrar el run.

**Requirements:** R1, R2 (modelo), R3 (data layer del timeline), R6.

**Dependencies:** ninguna (independiente del Unit 1).

**Files:**
- Create: `app/db/models/content_piece.py`.
- Create: `app/db/models/agent_message.py`.
- Modify: `app/db/models/__init__.py` — **load-bearing**: importar y exportar `ContentPiece` y `AgentMessage` para que `Base.metadata` los reconozca y `alembic revision --autogenerate` los detecte. Sin esto, la migración sale vacía.
- Create: `app/db/repositories/content_piece_repo.py` — `create`, `get_by_cycle`, `get_by_id`, `approve_with_override`, `update_fields_and_revalidate`.
- Create: `app/db/repositories/agent_message_repo.py` — `append`, `list_by_run_id`, `aggregate_metrics_by_run`.
- Modify: `app/db/repositories/__init__.py` — exportar los dos nuevos repos.
- Modify: `app/agents/content/strategy_coordinator.py` — refactor: nueva firma `async def run_strategy_coordinator(db, client_id, agent_run_id, weekly_trends=None)`. El cuerpo: (a) ya no crea el `agent_run` row, lo recibe; (b) commit per pieza; (c) `agent_message_repo.append(...)` después de cada `Agent.arun()`; (d) al cerrar, `mark_finished(db, agent_run_id, output_hash, tokens_used=AGG, cost_usd=AGG)`. **`_validate_piece` mantiene su firma actual** (`-> list[str]`); el cómputo del rules_hash queda diferido a Fase 2 y `_generate_with_retries` no se altera.
- Modify: `app/jobs/cycle_generation_job.py` — antes de invocar el coordinator, crear el `agent_run` con `agent_run_repo.create(db, agent_name="strategy_coordinator", client_id=client.id, input_hash=...)`, pasar `agent_run_id=run.id`.
- Create: `app/api/services/strategy_runner.py` (o helper en deps) — función `create_agent_run_for_strategy(db, client_id, weekly_trends) -> AgentRun` que centraliza la creación del row para uso compartido entre el cron, el trigger legacy y el handler de Unit 5.
- Modify: `app/core/types.py` — agregar `"aprobado_con_override"` a `PieceStatus`.
- Create: `migrations/versions/{rev_id}_add_content_pieces_and_agent_messages.py` — generado con `uv run alembic revision --autogenerate -m "add_content_pieces_and_agent_messages"`.

**Approach:**
- **`ContentPiece` model**:
  - `id`, `cycle_id` (FK indexed), `date`, `platform/pillar/format` (`String(20)`), `theme` (`String(200)`), `copy/cta/design_notes` (`Text` nullable), `hashtags` (`JSON` default `list`).
  - `status: Mapped[str] = mapped_column(String(30), default="borrador_ia")` — string libre; el type-hint del Literal `PieceStatus` se usa en repos/handlers como hint, no SQL constraint.
  - `violations: Mapped[list[str]] = mapped_column(JSON, default=list)`.
  - `manual_override_reason: Mapped[str | None] = mapped_column(Text)`.
  - `overridden_violations: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)`.
  - `validators_rules_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)` — **persistida pero NO populada en MVP**; el cómputo y warning son Fase 2.
  - `created_at`.
- **`AgentMessage` model**:
  - `id`, `agent_run_id` (FK indexed), `sequence_number` (int), `role` (`String(10)` `"input"` / `"output"`), `agent_name` (`String(64)`).
  - `content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)` — shape `{system, user, response, model, finish_reason?}`.
  - `tokens_in / tokens_out / cost_usd` (todos nullable).
  - `created_at`.
- **Repos** siguen patrón existente: módulo-level, primer arg `db: Session`, hacen commit y refresh ellos mismos.
- **Refactor del coordinator**:
  - Antes de cada `await agent.arun(...)`, capturar el `system` (de `load_prompt`) y el `user` (el string pasado a `arun`).
  - Después: `result.metrics.input_tokens`, `result.metrics.output_tokens`, `result.metrics.cost` (campos correctos de Agno `RunMetrics`).
  - `agent_message_repo.append(db, agent_run_id, role="output", agent_name="grid_planner", content={"system": ..., "user": ..., "response": result.content, "model": ...}, tokens_in=..., tokens_out=..., cost_usd=...)`. Una sola row por step (no input + output separados).
  - Al cerrar el run: `metrics = agent_message_repo.aggregate_metrics_by_run(db, agent_run_id)`; `mark_finished(db, agent_run_id, output_hash, tokens_used=metrics["tokens_used"], cost_usd=metrics["cost_usd"])`.

**Patterns to follow:**
- `app/db/models/agent_run.py` (modelo shape).
- `app/db/repositories/agent_run_repo.py` (repo shape).
- `migrations/versions/f2881dbef2fb_initial_schema.py` (migración shape).

**Test scenarios:**
- Happy path: `uv run python -m scripts.seed_dev_data` + `curl POST /api/triggers/generate-cycle/nike` → al terminar, query SQL muestra rows en `content_cycles`, `content_pieces` (con status y violations poblados), `agent_messages` (system/user/response capturados), y `agent_runs.tokens_used > 0` y `cost_usd > 0`.
- Happy path: piezas que pasan validators tienen `status="borrador_ia"` y `violations=[]`. Piezas que fallan 2 retries tienen `status="requiere_revision_manual"` y `violations` no vacío.
- Edge case: si `result.metrics` viene None, `tokens_in/out/cost_usd` quedan None y el agregado los trata como 0 (warning structlog).
- Error path: simular crash mid-loop (raise manual). Verificar pieces ya commiteadas en DB con su status, cycle queda `status="draft"`, `agent_runs.status="failed"`.
- Integration: el cron job `cycle_generation_job` corre OK (smoke con `uv run python -m app.jobs.cycle_generation_job` o equivalente).
- Integration: `mypy --strict app/` y `ruff check app/` verdes.
- **Smoke check explícito**: tras el primer run real, ejecutar `sqlite3 data/app.db "SELECT tokens_used, cost_usd FROM agent_runs ORDER BY id DESC LIMIT 1"` y verificar manualmente que ambos > 0. Si son 0 o NULL, abrir incidente sobre captura de `RunOutput.metrics`.
- Test expectation: smoke manual via curl + sqlite3.

**Verification:**
- Migración corre con `uv run alembic upgrade head` sin errores y crea ambas tablas.
- Después de un run, `sqlite3 SELECT COUNT(*) FROM content_pieces` ≥ 15 y `agent_messages` proporcional al número de pasos del coordinator.
- `agent_runs.tokens_used` y `cost_usd` poblados.
- Cron job sigue funcional.

---

- [ ] **Unit 3: Vista timeline + dashboards de listas (read-only)**

**Goal:** Construir las rutas y templates HTML read-only: dashboard global, vista de cycles por cliente, vista de cycle con tabla de piezas, detalle de pieza, y timeline de mensajes.

**Requirements:** R3 (timeline), R6.

**Dependencies:** Unit 1 (templates/static), Unit 2 (modelos).

**Files:**
- Create: `app/api/routes/ui/__init__.py`.
- Create: `app/api/routes/ui/dashboard.py` — `GET /` (lista clientes con conteos).
- Create: `app/api/routes/ui/clients.py` — `GET /clients/{slug}` (cycles del cliente).
- Create: `app/api/routes/ui/cycles.py` — `GET /clients/{slug}/cycles/{id}` (tabla de piezas).
- Create: `app/api/routes/ui/pieces.py` — `GET /pieces/{id}` (detalle).
- Create: `app/api/routes/ui/runs.py` — `GET /runs/{run_id}/timeline`. **Valida que `run.client_id` corresponda al cliente accedido en el contexto (defense-in-depth IDOR)** — para esta ruta sin slug, validar que el run existe y opcionalmente cross-check con un slug query param o aceptar lectura libre con nota explícita en el código sobre que en Fase 2 la auth normalizará el acceso.
- Modify: `app/main.py` — incluir los nuevos routers.
- Create: `app/templates/dashboard.html`, `clients/detail.html`, `cycles/detail.html`, `pieces/detail.html`, `runs/timeline.html`.
- Create: `app/templates/_components/{status_badge.html, navbar.html}` — partials reutilizables. **Sin partial de breadcrumb** — se inlinea en los 1-2 templates que lo necesitan (cycle/piece detail).

**Approach:**
- Cada handler retorna `templates.TemplateResponse(request=request, name="...", context={...})`.
- Empty states inline:
  - Dashboard sin clientes: "No hay clientes activos" (en MVP no se crea desde UI; CTA es `curl POST /api/clients/`).
  - Cliente sin cycles: "Aún no se generó ninguna grilla" + CTA al botón de Unit 5.
  - Cycle sin piezas: "Run sin piezas (posible crash mid-run)" — link al timeline.
  - Run sin agent_messages todavía (running fresh): "Capturando mensajes…".
- `runs/timeline.html` itera sobre `messages` ordenadas por `sequence_number`. Cada message: `<article>` con `agent_name`, `role`, sub-blocks `system` / `user` / `response` con `<pre>` (autoescape aplica al `str()` del dict — Jinja escapa HTML chars).
- Status badges en `_components/status_badge.html` con tabla de mapeo (ver Open Questions deferred).
- Navegación global: `_components/navbar.html` con link a `/` y al cliente actual si el contexto lo provee.

**Patterns to follow:**
- `app/api/routes/clients.py` (router shape).
- FastAPI templates docs.

**Test scenarios:**
- Happy path: tras un run, `curl /` devuelve HTML con clientes y conteos.
- Happy path: `curl /clients/nike/cycles/1` muestra ≥ 15 piezas.
- Happy path: `curl /pieces/1` devuelve detalle con `manual_override_reason` escapado si tiene contenido HTML.
- Happy path: `curl /runs/1/timeline` devuelve mensajes ordenados con system/user/response.
- Edge case: `GET /clients/inexistente` → 404. `GET /pieces/99999` → 404.
- Edge case: cliente sin cycles → empty state con CTA.
- Integration (XSS): `manual_override_reason` con `<script>alert(1)</script>` (insertado vía SQL) se renderiza escapado.
- Integration: `mypy --strict app/` y `ruff check app/` verdes.

**Verification:**
- 5 rutas devuelven 200 con HTML válido.
- Timeline muestra mensajes con métricas.

---

- [ ] **Unit 4: HITL — aprobar con override + editar y revalidar**

**Goal:** Implementar las acciones HITL: forms de override y edit con revalidación. Modificar `pieces/detail.html` para incluir los partials cuando aplique.

**Requirements:** R1, R2, R6.

**Dependencies:** Unit 2 (modelos + repo), Unit 3 (template `pieces/detail.html`).

**Files:**
- Modify: `app/api/routes/ui/pieces.py` — agregar handlers POST.
- Create: `app/templates/pieces/_override_form.html` — partial del form override.
- Create: `app/templates/pieces/_edit_form.html` — partial del form edit.
- Modify: `app/templates/pieces/detail.html` — incluir los partials condicionalmente.
- Create: `app/schemas/piece_actions.py` — `OverrideRequest(reason: str = Field(min_length=20, max_length=500))`, `EditRequest(copy: str | None, cta: str | None, hashtags: list[str], design_notes: str | None)` con `model_config = ConfigDict(extra="forbid")` para rechazar campos extra explícitamente.

**Approach:**
- **POST /pieces/{id}/approve-override**:
  - Recibe form `reason`. Valida con `OverrideRequest`.
  - Si `status != "requiere_revision_manual"` → 409.
  - `content_piece_repo.approve_with_override(db, piece_id, reason, current_violations=piece.violations)` cambia status a `"aprobado_con_override"`, persiste reason + overridden_violations. (`validators_rules_hash` queda NULL por la decisión de diferir.)
  - structlog `event="piece_approved_with_override"`, `piece_id`, `cycle_id`, `client_slug`, `reason_length=len(reason)` (sin texto del reason).
  - HTMX `hx-swap=outerHTML` sobre `<article id="piece-{id}">`.
- **POST /pieces/{id}/edit**:
  - Recibe form `copy`, `cta`, `hashtags` (parseado coma), `design_notes`. Valida `EditRequest`.
  - Si `status != "requiere_revision_manual"` → 409.
  - Construye `ContentPiece` Pydantic temporal con campos editados (mantiene los estructurales originales).
  - Re-ejecuta `validate_brand_compliance` + `validate_format`. Combina violations.
  - `is_valid = len(violations) == 0`. `new_status = "borrador_ia"` if valid else `"requiere_revision_manual"`.
  - `content_piece_repo.update_fields_and_revalidate(db, piece_id, copy, cta, hashtags, design_notes, new_violations=violations, new_status=new_status)`.
  - Si pasa: redirect HTMX (`HX-Redirect`) a `/pieces/{id}`.
  - Si sigue fallando: re-renderiza `pieces/detail.html` con `edit_values` en contexto pre-llenando los inputs, violaciones nuevas visibles, botón override sobre la versión editada disponible.
- **Validación 422**: custom exception handler en el router que convierte `RequestValidationError` en re-render del form con `errors` visibles, en lugar del JSON default.
- HTMX swap targets:
  - `<form id="approve-form-{id}" hx-post=".../approve-override" hx-swap="outerHTML" hx-target="closest article">` → server devuelve el `<article>` re-rendereado (con success banner).
  - `<form id="edit-form-{id}" hx-post=".../edit" hx-swap="outerHTML" hx-target="closest article">` → idem.
  - 409 / 422: server devuelve el `<article>` con error inline. HTMX 1.9 hace swap en non-2xx solo si el server lo permite via `HX-Reswap` header — para esto, el handler retorna 422 con header `HX-Reswap: outerHTML` o usa 200 + flag de error en el contexto. **Decisión**: handlers usan 200 con flag de error en el contexto del template (más simple que negociar HX-Reswap), y la fila de validación de Pydantic devuelve 422 con HX-Reswap explicit.

**Patterns to follow:**
- `app/schemas/client.py` (Pydantic v2).
- `app/agents/content/strategy_coordinator.py:_validate_piece` (cómo combinar violations).

**Test scenarios:**
- Happy path (override): pieza en `requiere_revision_manual`, POST con `reason="razón_de_al_menos_20_chars"` → status `aprobado_con_override`, reason persistido, overridden_violations snapshot.
- Happy path (edit + pass): edit reemplaza palabra prohibida → status `borrador_ia`, `violations=[]`.
- Edge case: `reason=""` o 19 chars → 422 con message en form.
- Edge case: `reason` 600 chars → 422 max_length.
- Edge case (edit + still fails): copy editado todavía falla → status sigue `requiere_revision_manual`, form pre-llenado, opción override visible.
- Error path: POST sobre pieza con `status="borrador_ia"` o `"aprobado_con_override"` → 409.
- Error path: POST sobre piece_id inexistente → 404.
- Integration (XSS sobre reason): POST `reason=<script>alert(1)</script>...` → persiste tal cual, render escapado.
- Integration: structlog captura `reason_length` no `reason`.
- Integration: `mypy --strict app/` y `ruff check app/` verdes.

**Verification:**
- POSTs funcionan con valid input.
- Validación 422 re-renderiza form sin perder contenido.
- XSS escapado.

---

- [ ] **Unit 5: Trigger manual + polling con WeeklyTrend schema**

**Goal:** Construir `POST /clients/{slug}/generate` con BackgroundTask y `GET /api/runs/{run_id}/status` con validación de pertenencia. UI HTMX que polling-ea cada 2s.

**Requirements:** R4, R6.

**Dependencies:** Unit 2 (coordinator refactorado, helper `create_agent_run_for_strategy`), Unit 3 (templates base).

**Files:**
- Create: `app/api/routes/ui/triggers.py` — `POST /clients/{slug}/generate` (HTML/HTMX) + `GET /api/runs/{run_id}/status` (JSON).
- Create: `app/schemas/weekly_trend.py` — `WeeklyTrend(BaseModel)` con `keyword: str`, `description: str`, `source_url: str | None = None`. `model_config = ConfigDict(extra="ignore")`.
- Modify: `app/templates/clients/detail.html` — incluir el botón "Generar grilla ahora" inline (sin partial separado).
- Create: `app/templates/runs/_polling.html` — partial polling-eable.

**Approach:**
- **POST /clients/{slug}/generate**:
  1. Validar `weekly_trends_json`: si vacío, `[]`. Si tiene contenido, `json.loads()` → si falla, 422 "JSON inválido". Sino, `[WeeklyTrend(**item).model_dump() for item in parsed]` → si schema falla, 422 con detail.
  2. Check de concurrencia con cutoff: `WHERE client_id=? AND agent_name="strategy_coordinator" AND status="running" AND started_at > NOW() - 30min`. Si existe, 409 "Hay un run en curso".
  3. **Sincrónicamente** crear `agent_run` row vía `create_agent_run_for_strategy(db, client_id, weekly_trends)` con `status="running"`. **Esto garantiza que el row existe antes de que la response se envíe**, evitando races con el primer poll.
  4. Schedule BackgroundTask: `background_tasks.add_task(_run_strategy_in_background, run_id=run.id, client_id=client_id, weekly_trends=weekly_trends)`. La función `_run_strategy_in_background`:
     - Abre `db_bg = SessionLocal()` propio.
     - Invoca `await run_strategy_coordinator(db_bg, client_id, agent_run_id=run_id, weekly_trends=weekly_trends)`.
     - `try/except/finally` para asegurar `db_bg.close()`.
  5. Response: HTMX devuelve `runs/_polling.html` con `run_id` interpolado, `hx-trigger="load delay:2s"` y `hx-get="/api/runs/{run_id}/status"`.
- **GET /api/runs/{run_id}/status** (JSON):
  - Carga `run`. Si no existe → 404.
  - **Defense-in-depth IDOR**: si el query param `?slug=...` está presente, validar `run.client.slug == slug` (404 si no matchea). En ausencia de auth, esto bloquea enumeration directa desde la UI custom (que siempre pasa slug).
  - Calcular `elapsed_seconds`. Si `> 600` y `status="running"`, devolver `{status: "stuck", elapsed_seconds, run_id}`.
  - Sino, `{status, elapsed_seconds, tokens_used, cost_usd, cycle_id}` (cycle_id si terminado).
- **Polling UI** (`runs/_polling.html`):
  - Render copy variable según `elapsed_seconds`:
    - `0-30s`: spinner + "Iniciando run…"
    - `30-120s`: spinner + "Generando piezas…"
    - `120-600s`: spinner + "Esto está tomando más de lo esperado…"
    - `>600s` (status `stuck`): sin spinner + "Run posiblemente colgado" + botón "Cancelar polling" (detiene HTMX) + link al timeline.
  - Estados terminales `success` / `failed`: detener polling. Si `success`, agregar header `HX-Redirect: /clients/{slug}/cycles/{cycle_id}`. Si `failed`, mostrar `error_message` + link al timeline.
- **Sin disable preventivo del botón** (decisión: server 409 es suficiente; ver Open Questions).

**Patterns to follow:**
- `app/api/routes/triggers.py` (referencia del trigger existente).
- FastAPI `BackgroundTasks`.

**Test scenarios:**
- Happy path: POST `/clients/nike/generate` con textarea vacío → 200 con `run_id`, partial polling rendereado, run row con `status="running"`.
- Happy path: poll `/api/runs/{run_id}/status?slug=nike` durante el run → `{status: "running"}`. Tras success → `{status: "success", cycle_id: N}`.
- Happy path (race con primer poll): el row se creó SINCRÓNICAMENTE en el handler, por lo que el poll a 2s siempre encuentra el row.
- Happy path: `weekly_trends_json='[{"keyword":"jordan retro","description":"high engagement"}]'` → parsea, valida.
- Edge case: textarea vacío → `weekly_trends=[]`.
- Edge case: `weekly_trends_json="not json"` → 422.
- Edge case: shape inválida `[{"foo":"bar"}]` → 422 mencionando `keyword` field required.
- Edge case (campos extra): `[{"keyword":"x","description":"y","extra":"z"}]` → con `extra="ignore"`, pasa.
- Error path (concurrencia activa): segundo POST mientras el primero corre → 409.
- Error path (run huérfano): `agent_run` con `status="running"` y `started_at > 30min ago` → 409 NO se dispara (cutoff lo ignora); nuevo trigger procede.
- Error path (timeout): si coordinator tarda > 10 min, polling devuelve `{status: "stuck"}`.
- Error path (IDOR): GET `/api/runs/{run_id}/status?slug=otro_cliente` → 404 si run no pertenece a `otro_cliente`.
- Integration: tras success, redirect HTMX al cycle nuevo.
- Integration (race): doble-click rápido en el botón → uno gana, el segundo recibe 409.
- Integration: `mypy --strict app/` y `ruff check app/` verdes.

**Verification:**
- Trigger devuelve `run_id` específico.
- Polling se detiene en estados terminales.
- Concurrencia con cutoff funciona (no bloqueo permanente por crashes).
- IDOR check en place.

---

- [ ] **Unit 6: Documentación + actualización de CLAUDE.md y brain/**

**Goal:** Actualizar AGENTS guidance para reflejar el cambio.

**Requirements:** ninguna funcional.

**Dependencies:** Units 2, 4, 5 (para docs fieles a lo implementado).

**Files:**
- Modify: `CLAUDE.md` — Hard rule de Brand Compliance actualizada, tablas nuevas listadas, rutas nuevas, sección "Implementado today" extendida.
- Modify: `brain/index.md` — agregar nodo `[[components/web]]`.
- Create: `brain/components/web.md` — describiendo `app/api/routes/ui/`, `app/templates/`, `app/static/`.
- Modify: `brain/components/{agents-content,db,validators}.md` — recent changes con provenance.
- Modify: `README.md` — sección "UI administrativa (Fase 1)" con instrucciones de arranque y warning sobre exposición.

**Approach:** edits puntuales, no rewrite. Provenance citando el plan/PR.

**Test scenarios:**
- Test expectation: none — documentación.

**Verification:**
- CLAUDE.md fluye, refleja el estado real.
- brain/ provenance correcta.

---

## System-Wide Impact

- **Interaction graph**: el coordinator cambia de firma (`agent_run_id` ahora es parámetro). El cron biweekly (`app/jobs/cycle_generation_job.py`) debe actualizarse para crear el `agent_run` antes (Unit 2). El trigger HTTP existente (`app/api/routes/triggers.py:POST /api/triggers/generate-cycle/{slug}`) también debe actualizarse para usar el helper compartido `create_agent_run_for_strategy`. La UI nueva (`POST /clients/{slug}/generate`) es la tercera ruta que entra al mismo coordinator.
- **Error propagation**: el coordinator hoy hace `raise` después de `mark_failed`. Con commit per pieza, las pieces ya escritas permanecen. Cycle queda en `status="draft"`. **Runs huérfanos** (`status="running"` permanente por crash silencioso) son mitigados por el cutoff de 30min en el check de concurrencia.
- **State lifecycle risks**:
  - **Partial-write**: aceptado, documentado.
  - **Stuck runs**: cutoff temporal evita lock permanente.
  - **Race en concurrencia de runs**: dos POST simultáneos pueden ambos pasar el check antes de insertar. Aceptado para single-user MVP. Mitigación futura: UNIQUE INDEX condicional.
  - **Race con primer poll**: mitigado al crear el `agent_run` row sincrónicamente en el handler, antes de devolver la response.
- **API surface parity**: los endpoints JSON existentes (`/api/clients/*`, `/api/triggers/generate-cycle/{slug}`, `/health/*`) **se actualizan internamente** para usar `create_agent_run_for_strategy`, pero la firma HTTP no cambia.
- **Integration coverage**: smoke manual + verificación SQL. Sin pytest por convención del repo (deuda conocida).
- **Unchanged invariants**:
  - El formato de `BrandRules`, `ContentPiece` Pydantic schema, `ValidationResult`, y los validators no cambia.
  - El cron biweekly (días 1 y 16, 07:00) sigue corriendo, con la firma actualizada del coordinator.
  - El parser de `brand_vaults/{slug}.md` y la indexación LanceDB no cambian.

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| Agno `RunOutput.metrics` reporta `None` o tokens parciales (issues #3161, #2310). | Persistir lo que venga; campos nullable. Si agregado da 0, structlog warning. **Smoke check explícito**: tras primer run, verificar `tokens_used > 0` manualmente. |
| Performance: commit per pieza agrega N transacciones SQLite. ~5ms por commit, sub-segundo total. | Aceptado. Reevaluar si N > 50 piezas por cliente. |
| BackgroundTasks con función `async`: starlette ejecuta `await func()` en el event loop principal (no threadpool). El coordinator es `async def` (verificado en código). LLM calls son async, validators son sync — los validators bloquean el event loop ~milisegundos. | Aceptado para MVP single-user. Si Fase 2 trae concurrencia, considerar `arq`/`celery` o `asyncio.create_task` con manejo de cancelación. |
| Lifecycle del `db: Session` en BackgroundTask: `get_db()` cierra la sesión al exit del handler. | Resuelto explícitamente: el BackgroundTask abre su propia `SessionLocal()` y la cierra en `finally`. |
| XSS reflejado vía campos editables. | `Jinja2Templates(env=Environment(autoescape=True))` explícito. Test scenario con `<script>` payload en cada input. |
| Trigger endpoint público (`/api/triggers/generate-cycle/{slug}`) sigue sin auth. | Bind 127.0.0.1 hardcoded en código. `ALLOW_NON_LOOPBACK=1` requerido para escapar (escape hatch documentado). |
| Migración Alembic: SQLite no soporta JSON `server_default`, se usa `default=list/dict` Python-side. | Pattern ya usado en `client.active_platforms`. Replicar. |
| `app/db/models/__init__.py` no importa los nuevos modelos → `alembic autogenerate` produce migración vacía. | **Marcado explícitamente como load-bearing en Unit 2**. Smoke check en verification: after `alembic revision --autogenerate`, abrir el archivo y confirmar que `op.create_table("content_pieces", ...)` aparece. |
| IDOR en `GET /api/runs/{run_id}/status`: cualquier run_id leakea status a quien sepa el ID. | `?slug=` query param requerido y validado contra `run.client.slug`. Defense-in-depth ahead de Fase 2 auth. |

## Documentation / Operational Notes

- **Rollout**: deploy local solamente (bind 127.0.0.1 hardcoded). No producción.
- **Backfill**: no aplica.
- **Monitoring**: structlog a stdout con eventos `cycle_generated`, `piece_persisted`, `piece_approved_with_override` (con `reason_length`), `piece_edited_and_revalidated`.
- **Migración rollback**: aditiva (`op.create_table`); rollback es `op.drop_table`.
- **Smoke checklist post-implementación**:
  1. `uv run alembic upgrade head` corre sin errores.
  2. Server arranca solo en loopback por default.
  3. Tras un run, `agent_runs.tokens_used > 0`.
  4. Aprobar una pieza con override desde la UI funciona y persiste reason.
  5. Editar una pieza desde la UI revalidates y transitions correctamente.
  6. Polling se detiene en success y redirige al cycle nuevo.
  7. `mypy --strict app/` y `ruff check app/` verdes.

## Sources & References

- **Origin document**: [docs/brainstorms/2026-05-02-ui-admin-custom-requirements.md](../brainstorms/2026-05-02-ui-admin-custom-requirements.md)
- **Repo patterns**:
  - `app/db/models/agent_run.py`, `app/db/repositories/agent_run_repo.py`
  - `app/agents/content/strategy_coordinator.py`, `app/jobs/cycle_generation_job.py`
  - `app/validators/{brand_compliance,format_validator}.py`
  - `app/api/routes/clients.py`, `app/api/deps.py`
  - `app/schemas/client.py`, `app/core/types.py`
  - `migrations/env.py`, `migrations/versions/f2881dbef2fb_initial_schema.py`
- **Verified Agno SDK paths** (instalado v2.6.4):
  - `agno/run/agent.py:610` (`RunOutput`)
  - `agno/metrics.py:279` (`RunMetrics` con `input_tokens`, `output_tokens`, `cost`)
- **External docs**:
  - [FastAPI Templates](https://fastapi.tiangolo.com/advanced/templates/)
  - [FastAPI BackgroundTasks](https://fastapi.tiangolo.com/tutorial/background-tasks/)
  - [HTMX hx-trigger](https://htmx.org/attributes/hx-trigger/)
  - [Pico.css](https://picocss.com/docs)
- **Brain references**: `brain/components/{agents-content,db,validators,api,schemas}.md`.
