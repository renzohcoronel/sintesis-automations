---
type: component
name: agents-content
path: app/agents/content + app/workflows
confidence: inferred
last_verified: 2026-05-03
depends_on: [components/core, components/schemas, components/db, components/validators, components/knowledge, components/tools, components/prompts]
depended_by: [components/api, components/jobs, components/web]
owners: []
tags: [agents, llm, agno, workflow, content-generation, audit-trail]
---

## Purpose

Single user-facing pipeline of the system: takes a client's Brand Vault + OKRs + plan contratado (`ServicePlan`) + commercial dates + weekly trends + foco de la quincena (texto libre) y produce la grilla calendarizada exacta que el plan exige.

**Implementación:** un `agno.workflow.Workflow` declarativo en `app/workflows/content_workflow.py` con **cinco agentes Agno** (`Agent`) + executors Python (`StepInput → StepOutput`) y primitivos nativos `Loop` / `Condition`. Reemplaza al ex orquestador procedural `strategy_coordinator.py` y al `RunContext` hand-rolled (junto con sus tablas `run_steps` + `agent_messages`).

**Premisa de coherencia narrativa**: el copy se produce en un **batch único** (1 LLM call con todas las skeletons + brand vault + brief + cycle_pillars), de modo que la grilla cuenta una historia coherente. Solo las piezas que fallan validación caen al **retry granular per-pieza**, que recibe las siblings ya aprobadas como contexto para preservar la continuidad. Reemplaza al ex Loop per-pieza (que aislaba cada pieza del resto).

**Pipeline:**

```
load_context (executor)
  → context_analyst (Agent)        → StrategicBrief
    → prepare_ideator_input (executor)
      → ideator (Agent)            → ContentIdeas (≥1.5x pieces_per_cycle)
        → gate_after_ideator (executor)
          → prepare_calendarizer_input (executor)
            → calendarizer (Agent) → CalendarizerOutput (skeletons)
              → persist_skeleton (executor)
                → Condition plan.includes_copy:
                    then:
                      prepare_batch_input (executor)
                      copy_batch_generator (Agent) → BatchCopyOutput   # 1 LLM call
                      merge_and_validate_batch (executor)              # → clean_pieces / retry_queue
                      Condition has_pending_retries:
                        then: Loop retry_failed_pieces (max=200, end=retry_queue_empty):
                                pop_next_retry
                                prepare_retry_input (con violaciones + siblings clean)
                                copy_generator (Agent, single retry)
                                merge_and_validate_single             # reencola hasta MAX_RETRY_ATTEMPTS=2
                    else: apply_naming_to_skeletons
                → persist_all (executor, commit-per-piece)
                → finalize (executor)
```

- **Cantidades del plan = mensuales, ciclos = quincenales**: el `load_context` executor llama `monthly_to_biweekly_format_mix(plan.format_mix, cycle_start)` para repartir el mensual en la 1ra mitad (días 1-15, `ceil(monthly/2)`) o la 2da (días 16+, `floor(monthly/2)`). Lo que recibe el calendarizer ya es la matriz quincenal — la `validate_format_distribution` chequea contra esa cantidad reducida. Suma de las dos quincenas = total mensual del plan.

- **Cinco agentes LLM**, uno por prompt, todos `agno.agent.Agent`:
  - `context_analyst` → `StrategicBrief`. Recibe `cycle_pillars` (input opcional por ciclo).
  - `ideator` → `ContentIdeas` (≥1.5x). Si `cycle_pillars` viene, usa esa lista como pool.
  - `calendarizer` → `CalendarizerOutput` (skeletons que respetan format_mix quincenal exacto).
  - `copy_batch_generator` → `BatchCopyOutput` (NUEVO — todas las piezas en 1 call, con coherencia narrativa). Tiene tool `get_brand_vault_context`.
  - `copy_generator` → `CopyContent` (modo retry single, recibe siblings clean + violaciones). Tiene tool `get_brand_vault_context`.

- **Pillars como input por ciclo**: el campo `pillar` en `ContentPiece` es free-text (`Pillar` Literal removido). El operador puede pasar `cycle_pillars: list[str]` en el trigger; si está poblado los agentes usan SOLO esos. Si vacío, los agentes infieren del Brand Vault + OKRs. El `naming_parser.build` sanitiza pillars con espacios/símbolos (`"Thought Leadership"` → `THOUGHT-LEADERSHIP`).

- **Batch + retry granular**: `copy_batch_generator` (1 LLM call, todas las skeletons + brand vault + brief) produce `BatchCopyOutput`. `merge_and_validate_batch` (executor) aplica los copies a las skeletons re-pineando los planning fields, valida cada una, separa `clean_pieces` y `retry_queue`. El `Loop retry_failed_pieces` (max=200, end=`retry_queue_empty`) saca de a una pieza fallida, llama `copy_generator` (modo single retry) con siblings clean como contexto + violaciones, re-valida (`MAX_RETRY_ATTEMPTS=2` antes de caer a `manual_review`). El loop está envuelto en un Condition `has_pending_retries` que evita correr 1 iteración fantasma cuando el batch sale limpio.
- **Persistencia**: Agno usa `SqliteDb` apuntando al mismo `data/app.db` y crea sus tablas `agno_sessions` + `agno_schema_versions` sin colisionar con las nuestras. El detalle del step tree y per-step metrics vive ahí. Nuestro `agent_runs` row sigue como handle público de la UI; lo crea el trigger sincrónicamente y lo cierra `run_workflow_for_run` en `app/api/services/strategy_runner.py` con tokens+cost extraídos de `WorkflowRunOutput.metrics`. El executor `persist_all` hace commit-per-piece de `clean_pieces` + `manual_review`.
- **`telemetry=False`** en el `Workflow` — no se postea a `os-api.agno.com`.

**Snapshot de runtime settings** se resuelve al `build_content_workflow()`: `resolve_runtime_settings(db, agent_name)` por agente con precedencia env-override > SQLite > env-default > constant. Una sola lectura por construcción del Workflow (5 agentes = 5 lecturas); los retries dentro del Loop reusan los mismos agents. El snapshot resumido (`service_plan_slug`, `includes_copy`, `resolved_at`) se persiste en `agent_run.metadata_json["model_snapshot"]` desde el `load_context` executor.

**Brand Vault desde DB**: `load_brand_rules(db, client_id, client_slug)` lee la tabla `brand_vaults` (Fase 2 — source-of-truth). El `load_context` executor lo invoca **una sola vez** y lo deja en `session_state["brand_rules"]` (serializado vía `dataclasses.asdict`). Las ediciones del Brand Vault durante un run en curso afectan al próximo run, no al actual.

**Validators defensivos**: si el `copy_batch_generator` o el `copy_generator` retry devuelven payloads no parseables (p.ej. error 401 devuelto como string), los executors `merge_and_validate_batch` / `merge_and_validate_single` los tratan como violación máxima — no levantan excepción, dejan que el Loop de retry absorba.

## Public API

- `build_content_workflow() -> Workflow` — `app/workflows/content_workflow.py`. Construye el Workflow con un snapshot fresco de settings por agente (5 lecturas a `resolve_runtime_settings`).
- `run_workflow_for_run(*, agent_run_id, client_id, weekly_trends=None, commercial_dates=None, cycle_focus="") -> None` — `app/api/services/strategy_runner.py`. Pensado para BackgroundTask: invoca `await workflow.arun(input=..., session_id=...)`, mapea `WorkflowRunOutput.metrics` al `agent_run` row, marca status `success`/`failed`. Abre su propia `SessionLocal()`.
- `create_agent_run_for_strategy(db, *, client_id, client_slug, weekly_trends=None) -> AgentRun` — crea el row con `status='running'` antes del background task. El `agent_name` se mantiene `strategy_coordinator` para no romper queries de UI que filtran por nombre (renombrarlo es trabajo de UI nueva).
- `build_context_analyst(*, api_key, model_override) -> Agent` — `app/agents/content/context_analyst.py`.
- `build_ideator(*, api_key, model_override) -> Agent` — `app/agents/content/ideator.py`.
- `build_calendarizer(*, api_key, model_override) -> Agent` + helpers `validate_format_distribution`, `validate_dates_in_range` — `app/agents/content/calendarizer.py`.
- `build_copy_batch_generator(*, api_key, model_override) -> Agent` — `app/agents/content/copy_batch_generator.py`. Pass 1: 1 LLM call con todas las skeletons + brand vault + brief. Tool `get_brand_vault_context`.
- `build_copy_generator(*, api_key, model_override) -> Agent` — `app/agents/content/copy_generator.py`. Pass 2: retry single con siblings clean como contexto. Tool `get_brand_vault_context`.
- Executors en `app/workflows/executors.py`: `load_context`, `prepare_ideator_input`, `gate_after_ideator`, `prepare_calendarizer_input`, `persist_skeleton`, `prepare_batch_input`, `merge_and_validate_batch`, `pop_next_retry`, `prepare_retry_input`, `merge_and_validate_single`, `apply_naming_to_skeletons`, `persist_all`, `finalize`. Plus el evaluator `plan_includes_copy` (lee `session_state["includes_copy"]`), `has_pending_retries` (lee `session_state["retry_queue"]`) y el end_condition `retry_queue_empty`.
- `app/agents/base.py`:
  - `resolve_runtime_settings(db, agent_name) -> tuple[str, str]` — `(api_key, model_id)` con precedencia env > SQLite > env-default > constant. Asimetría empty-string entre key y modelo (ver Quirk).
  - `model_for(agent_name, *, api_key, model_override) -> Claude` — kwargs requeridos.
  - `base_agent_kwargs(agent_name, description, instructions, *, api_key, model_override, output_schema=None) -> dict[str, Any]`.

## Dependencies

- **Internal**: `app.config.settings`, `app.core.{logging, prompts, constants}`, `app.schemas.{content_piece, strategic_brief, service_plan}`, `app.db.{models.ContentCycle, repositories.{agent_run_repo, client_repo, content_piece_repo, app_settings_repo}}`, `app.knowledge.{brand_vault_loader, brand_vault_parser}`, `app.validators.{brand_compliance, format_validator, naming_parser, rules_hash}`, `app.tools.brand_vault_tools` (Copy Generator's only LLM tool: `get_brand_vault_context`).
- **External**: `agno.agent.Agent`, `agno.models.anthropic.Claude`, `agno.workflow.{Workflow, Step, Loop, Condition}`, `agno.db.sqlite.SqliteDb`, `agno.run.RunContext`, `agno.workflow.types.{StepInput, StepOutput}`, `pydantic`, `sqlalchemy.orm.Session`.
- **Infra**: SQLite via SQLAlchemy (writes one `ContentCycle` row + N `ContentPiece` rows + 1 `AgentRun` row). Agno también escribe a `agno_sessions`/`agno_schema_versions` en el mismo file. LanceDB via Brand Vault retrieval.

## Quirks

### caller-creates-the-agent-run

**Symptom:** Calling `run_workflow_for_run(...)` without `agent_run_id` is a `TypeError`.
**Root cause:** Tres callers (cron, JSON trigger, UI trigger) necesitan el `agent_run.id` sincrónicamente — la UI en particular lo devuelve al cliente para polling. Crear el row dentro del workflow hacía que el response corriera carrera con el primer poll. La inversion: el caller crea el row, el workflow (en su `load_context` step) lo actualiza con `cycle_id` y `model_snapshot`.
**Workaround:** Usar `create_agent_run_for_strategy(db, client_id=..., client_slug=..., weekly_trends=...)` antes del `run_workflow_for_run(...)` o el BackgroundTask.
**Prevention:** Cualquier entry-point nuevo (webhook, manual rerun, etc.) debe pasar por el helper. No reintroducir overload "convenience" que cree el row inline.
**Source:** `app/api/services/strategy_runner.py`, `app/workflows/content_workflow.py`, `app/workflows/executors.py:load_context`.

### commit-per-piece-leaves-cycle-in-draft

**Symptom:** Una `ContentCycle` row existe con `status="draft"` y solo algunas piezas presentes después de un crash mid-run.
**Root cause:** El executor `persist_all` commitea cada pieza en su propio `SessionLocal()` (commit-per-piece). Si el workflow crashea entre piezas, las ya escritas quedan; el cycle no se rollbackea. Es deliberado — partial-write se prefiere a perder todo, el operador puede salvarlo desde la UI.
**Workaround:** Inspeccionar el último `agent_run` row del cliente (`error_message`) y revisar las piezas parciales en `/clients/{slug}/cycles/{id}`.
**Prevention:** Si la semántica deseada cambia a "all-or-nothing", envolver `persist_all` en una transacción única — pero eso pierde el beneficio HITL.
**Source:** `app/workflows/executors.py:persist_all`.

### runtime-settings-snapshot-resolved-once-at-workflow-build

**Symptom:** Cambiar la API key o el modelo en `/settings` mid-run afecta al run en curso. O al revés: cambios en `app_settings` durante un run no se ven hasta el próximo trigger.
**Root cause:** Si cada `build_*` o cada retry resolvía settings independientemente, dos llamadas dentro del mismo run podían ver valores distintos. Eso rompe la auditabilidad: `agent_run.metadata_json["model_snapshot"]` no podría ser una tupla coherente.
**Workaround:** `build_content_workflow()` llama `resolve_runtime_settings(db, agent_name)` UNA vez por agente al construir el Workflow (5 agentes = 5 lecturas), guarda los valores en variables locales, los pasa como kwargs a `build_<agent>(api_key=..., model_override=...)`. El BackgroundTask llama `build_content_workflow()` UNA vez al inicio del run; los retries del Loop `retry_failed_pieces` reusan el mismo `copy_generator` (mismo modelo + misma key).
**Prevention:** Cualquier nuevo agente del pipeline debe seguir el patrón: factory `build_<agent>(*, api_key, model_override)` con kwargs requeridos para que mypy atrape olvidos. NO leer env/DB dentro de los executors o agents — el snapshot se hace upstream y se propaga.
**Source:** `app/agents/base.py:resolve_runtime_settings`, `app/workflows/content_workflow.py:build_content_workflow`.

### app-settings-empty-string-asymmetric-by-key

**Symptom:** Operador hace explicit-clear de la API key en `/settings` (campo vacío + `confirm_clear=1`); el row queda con `value=""`. Espera auth error claro pero el sistema sigue corriendo con la key del `.env`. O al revés: setea `default_model=""` esperando que vuelva al default y nunca pasa porque "el sistema respeta el empty".
**Root cause:** Una key vacía debe respetar la intent del operador. Un modelo vacío no tiene semántica útil. Comportamiento **asimétrico** entre los dos campos.
**Workaround:** `resolve_runtime_settings` implementa la asimetría: para `api_key` usa `is not None` (row con `value=""` se respeta, NO cae al env); para `model_id` usa truthy check (`""` es falsy → cae al fallback). Documentado in-line.
**Prevention:** Si se agregan más settings KV editables desde la UI, decidir explícitamente cuál es el comportamiento del empty.
**Source:** `app/agents/base.py:resolve_runtime_settings`.

### model-for-kwargs-required-as-snapshot-tripwire

**Symptom:** Un nuevo agente o un nuevo call site invoca `model_for(agent_name)` sin `api_key`/`model_override` y mypy revienta. Sin esto, el call site silently usaría defaults o re-leería env.
**Root cause:** Decisión consciente: `model_for(agent_name, *, api_key, model_override) -> Claude` y `base_agent_kwargs(..., *, api_key, model_override, ...)` exigen los dos kwargs sin default-None. Olvidos del snapshot se vuelven type errors visibles.
**Workaround:** N/A — esto es el patrón.
**Prevention:** No agregar `= None` defaults a estos kwargs por "convenience".
**Source:** `app/agents/base.py:{model_for,base_agent_kwargs}`.

### agno-step-executor-runtime-introspection

**Symptom:** mypy se queja de que `Step(executor=fn)` no acepta `Callable[[StepInput, RunContext], StepOutput]` — el type stub de Agno declara solo `Callable[[StepInput], ...]`.
**Root cause:** Agno (`agno/workflow/step.py:_call_custom_function`) introspecta la signatura del executor en runtime y pasa `run_context=...` y `session_state=...` como kwargs solo si la función los declara. El type stub no captura esa flexibilidad.
**Workaround:** En `content_workflow.py` envolvemos cada executor con `_exec(fn) = cast(Any, fn)` antes de pasarlo a `Step(executor=...)`. Mantiene mypy strict happy sin romper la signatura ergonómica de los executors.
**Prevention:** Cualquier executor nuevo debería seguir la firma `(step_input: StepInput, run_context: RunContext) -> StepOutput` y usar `_exec(...)` al wirearlo.
**Source:** `app/workflows/content_workflow.py:_exec`, `agno/workflow/step.py:_call_custom_function`.

## Sources

- `app/workflows/content_workflow.py` — Workflow Agno declarativo: 5 agentes + executors + Loop/Condition + `SqliteDb` + `telemetry=False`
- `app/workflows/executors.py` — funciones Python para los pasos no-LLM (`load_context`, `prepare_*`, `merge_and_validate_*`, `pop_next_retry`, `apply_naming_to_skeletons`, `persist_all`, `finalize`)
- `app/agents/content/context_analyst.py` — Agno Agent factory; `output_schema=StrategicBrief`
- `app/agents/content/ideator.py` — Agno Agent factory; `output_schema=ContentIdeas`
- `app/agents/content/calendarizer.py` — Agno Agent factory; `output_schema=CalendarizerOutput`; helpers `validate_format_distribution`, `validate_dates_in_range`
- `app/agents/content/copy_batch_generator.py` — Agno Agent factory con tool `get_brand_vault_context`; output `BatchCopyOutput` (Pass 1: batch coherente)
- `app/agents/content/copy_generator.py` — Agno Agent factory con tool `get_brand_vault_context`; output `CopyContent` (Pass 2: retry single)
- `app/agents/base.py` — `resolve_runtime_settings`, `model_for`, `base_agent_kwargs` con kwargs requeridos
- `app/api/services/strategy_runner.py` — `create_agent_run_for_strategy` + `run_workflow_for_run` (BackgroundTask entry)
- `app/schemas/strategic_brief.py` — `StrategicBrief`, `ContentIdea`, `ContentIdeas` (schemas intermedios; no se persisten en SQLite)
- `app/schemas/content_piece.py` — `CopyContent`, `BatchCopyOutput`, `ContentPiece`
- `app/core/constants.py:MAX_RETRY_ATTEMPTS` — budget del Loop `retry_failed_pieces`
- `prompts/content/{context_analyst,ideator,calendarizer,copy_batch_generator,copy_generator}.md` — instrucciones por agente
- `app/db/repositories/agent_run_repo.py:set_model_snapshot` — escribe `metadata_json["model_snapshot"]` desde el `load_context` step
