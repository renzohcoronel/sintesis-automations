---
date: 2026-05-02
topic: agent-trace-tree-and-workflow-runner
---

# Trace tree de agentes + workflow runner

## Problem Frame

Como no podemos usar AgnoOS UI hoy (el coordinator es procedural, no `Team`; envolver en `Team` está en roadmap pero no programado), queremos una experiencia de observabilidad de agentes **estructuralmente equivalente** a AgnoOS — la misma jerarquía visible y el mismo nivel de drilldown — aceptando latencia de ~1s vía polling en vez de streaming-en-vivo. Drilldown necesario: input/output/tokens/costo por paso, jerarquía workflow → agente → loop_iter → retry, y estado en vivo del paso activo. Hoy:

- `AgentRun` da el estado global del run (running/success/failed) y agregados (tokens, costo).
- `AgentMessage` persiste cada `Agent.arun()` como una fila plana (system + user + response + tokens + cost + sequence_number).
- `/runs/{id}/timeline` muestra esos mensajes como lista plana, ordenados por `sequence_number`.
- El polling HTMX en `/api/runs/{run_id}/status` "adivina" la fase por elapsed seconds (`< 30s → "armando contexto"`, `< 90s → "Grid Planner"`, etc.).

Gaps reales contra AgnoOS:

1. **No hay jerarquía**. El loop por pieza, los retries, y los validators son invisibles en la vista actual — solo queda el mensaje plano del LLM. No se ve "pieza 7 falló validators y reintentó 1 vez".
2. **No hay vista en vivo del paso actual**. El operador ve el spinner pero no sabe en qué pieza va, cuántos tokens lleva acumulados ese paso, ni cuánto falta.
3. **Cada workflow nuevo va a re-inventar telemetría**. Cuando entren reporting, anomaly detection, creative orders (ver Roadmap en `CLAUDE.md`), cada uno va a duplicar el patrón "logger.info + persistir AgentMessage" sin estructura común.
4. **Los workflows actuales son procedurales con loops dinámicos** (`for piece in skeleton: run_copy_generator + retry`). Esto descarta cualquier abstracción declarativa tipo DAG/pipeline (Airflow/Prefect-like). La forma natural del problema es código procedural con telemetría automática.

Stakeholder afectado: el operador único de la UI administrativa. Multi-tenant a nivel de datos, single-tenant a nivel de ejecución.

**Glosario (para evitar overloading del término "step"):**

- **Step de workflow** o **`run_step`** — fila en la tabla `run_steps`. Entidad de datos. Lo que renderiza el árbol.
- **Fase del coordinator** — concepto del código procedural: "carga contexto", "planning", "loop por pieza", "validación". Cada fase abre uno o más `run_steps`.
- **`AgentMessage`** — fila en `agent_messages`. Una llamada a `Agent.arun()`. Atada (vía FK opcional) a un `run_step` de `kind="agent"`. NO es un step.

## Requirements

**Modelo de datos (nuevo)**

- R1. Nueva tabla `run_steps` con columnas: `id`, `run_id` (FK a `agent_runs`), `parent_step_id` (FK a sí misma, nullable), `kind` (enum string: `workflow`, `agent`, `loop_iter`, `validator`, `retry`), `name` (texto corto humano-legible — ej. `grid_planner`, `piece-2026-05-15-instagram`, `validate_brand_compliance`, `retry-1`), `status` (enum: `running`, `success`, `failed`, `skipped`), `started_at`, `finished_at` (nullable mientras running), `tokens_in`, `tokens_out`, `cost_usd` (todos nullables), `error_message` (nullable), `payload_json` (`MutableDict.as_mutable(JSON)`, para metadata específica del kind: ej. piezas planificadas count, violaciones detectadas, etc.).
- R2. Nueva FK `agent_messages.run_step_id` (nullable, indexed). Cuando un step de kind `agent` ejecuta un `Agent.arun()`, el `AgentMessage` resultante se ata al step. **Solo `kind="agent"` produce `AgentMessage` rows; los kinds `workflow`, `loop_iter`, `validator`, `retry` son contenedores de telemetría sin LLM call asociada.** Esto preserva `agent_messages` como entidad limpia ("una llamada LLM") y separa la dimensión "estructura del workflow" en `run_steps`.
- R3. Migración Alembic con índice compuesto `(run_id, parent_step_id)` para queries de subárbol baratas, e índice en `run_id, status` para "qué steps están corriendo en este run". Backfill: los `agent_messages` existentes mantienen `run_step_id=NULL` (nullable indefinido); no se intenta sintetizar steps retroactivamente.
- R3.1. **PRAGMAs SQLite obligatorios** en `app/db/session.py` vía SQLAlchemy `connect()` event listener: `journal_mode=WAL` (writer no bloquea readers durante commits), `foreign_keys=ON` (enforce FKs — incluyendo el self-referential `parent_step_id` y la nueva `run_step_id`), `busy_timeout=5000`. Hoy ninguno de los tres está seteado (verificado contra `app/db/session.py`); este requirement es prerequisito de R1, R2, y de la concurrencia writer-coordinator + reader-polling de R15. **No es deferred-question; es bloqueante.**

**Step Tracer imperativo (nuevo)**

> Nota de naming: lo llamamos **Step Tracer** y NO "workflow runner". El coordinator sigue siendo dueño del control de flujo (loops, retries, error handling). El Step Tracer solo persiste filas `run_steps` y mantiene el stack de step IDs. Es telemetría, no runtime — confundir los roles invita scope inflation.

- R4. Nuevo módulo `app/workflows/run_context.py` con clase `RunContext` que ofrece un context manager `step(name: str, kind: StepKind, payload: dict | None = None)`. Al entrar: `INSERT` fila `run_steps` con `status="running"`, **inmediatamente seguido de `db.flush()`** para que `step.id` esté disponible (necesario para `attach_message` y para anidamiento). Al salir: `UPDATE` `finished_at` + `status` (`success` si no hubo excepción, `failed` si la hubo, con `error_message` populado de `str(exc)`). Anidamiento via `step.child(...)` o re-entrar `ctx.step(...)` (el `RunContext` mantiene un stack de `current_step_id`).
- R5. `RunContext.attach_message(trace: AgentTrace) -> AgentMessage` para que el coordinator persista el mensaje LLM atado al step actual (`agent_messages.run_step_id = current_step_id`). Reemplaza al `_persist_trace` actual del strategy_coordinator. Llamable solo dentro de un step `kind="agent"`; raise si el current step es de otro kind.
- R6. `RunContext.metrics(tokens_in: int | None, tokens_out: int | None, cost: float | None)` setea métricas en el step actual sin cerrarlo. **Regla de agregación clara:**
  - Steps `kind="agent"` toman métricas directamente desde su `AgentTrace` (vía `attach_message`).
  - Steps `kind="loop_iter"` / `kind="retry"` agregan tokens/cost de sus children al cerrar (no via `metrics()` manual; el cierre del step dispara un sub-query y popula).
  - El run-level `agent_runs.tokens_used`/`cost_usd` se sigue agregando desde `agent_messages` al cierre del run, **NO desde `run_steps`**, para evitar double-counting cuando los steps containers ya rolled up.
- R7. Una función helper `create_run_context(db, run_id) -> RunContext` reemplaza la creación inline del agent_run actual; `create_agent_run_for_strategy` la usa para devolver `(AgentRun, RunContext)`. **Inventariar todos los call-sites antes del refactor**: trigger UI (`app/api/routes/ui/triggers.py:159`), trigger JSON API, cron `biweekly_cycle_generation` (`app/main.py` lifespan + `app/jobs/`). Cualquier nuevo call-site usa el helper.

**Instrumentación del pipeline existente**

- R8. `run_strategy_coordinator` recibe el `RunContext` (no opcional) y abre el step raíz `kind="workflow"`, name=`strategy_coordinator`. Internamente abre hijos:
  - `kind="agent"`, name=`grid_planner` (un solo step, agent message atado).
  - Por cada pieza: `kind="loop_iter"`, name=`piece-{date}-{platform}` que contiene:
    - `kind="agent"`, name=`copy_generator` (con su agent message).
    - `kind="validator"`, name=`validate_brand_compliance` (status según violaciones).
    - `kind="validator"`, name=`validate_format` (idem).
    - Si hay retry: `kind="retry"`, name=`retry-{n}` que contiene a su vez `agent` + `validator` hijos.
- R9. `payload_json` por `kind`:
  - `loop_iter`: `{platform, pillar, format, theme, date}` — para que el árbol diga "Reel · 2026-05-15" sin querys extra.
  - `validator`: `{violations: [...], rule_count: int}`.
  - `retry`: `{retry_index: int, feedback: str}`.
  - `agent`: opcional (los detalles ya están en `agent_messages`).
- R10. **Reconciliación de orphan steps al startup.** En `app/main.py` `lifespan`, antes de arrancar el scheduler: para cada `agent_run` con `status IN ("success","failed")`, marcar todos sus `run_steps` con `status="running"` como `status="failed"` con `error_message="orphaned: parent run terminated without closing this step"` y `finished_at = agent_run.finished_at`. **Adicionalmente**, `agent_run_repo.mark_failed` debe cascadear a `UPDATE run_steps SET status='failed', finished_at=NOW(), error_message='cascaded from agent_run failure' WHERE run_id=? AND status='running'`. Esto evita que el header panel y los icons ◐ mientan indefinidamente tras un crash silencioso.

**UI: trace tree per-run**

- R11. La ruta `/runs/{run_id}/timeline` se reemplaza por la vista trace tree (URL preservada para no romper enlaces; la vista plana actual se conserva como `?view=flat` opcional, con un toggle visible en la página). El template renderiza el árbol recursivamente desde los steps con `parent_step_id IS NULL`. **La elección de `<details>`/`<summary>` nativos vs render plano con CSS indent se decide en planning** — el doc original los elegía como requirement; lo movemos a Key Decisions porque es implementación, no contrato funcional. El contrato es: jerarquía visible, nodos colapsables, drilldown al expandir.
- R12. Cada nodo muestra: ícono/glifo de status (`◐` running, `✓` success, `✗` failed, `↻` retry, `⊘` skipped) **acompañado de un texto de status equivalente para accesibilidad** (`role="img" aria-label="..."` o status text adjacente — los glyphs Unicode no son accesibles solos), name, duración (`finished_at - started_at`, o `now - started_at` si running), tokens (in/out abreviados — `3.2k tok`), costo, y un **snippet de `payload_json` específico por kind** (formato definido en R12.1).
- R12.1. **Formato del snippet por `kind`** (lo elegimos acá para no diferir a planning):
  - `workflow`: vacío (el header panel ya muestra el resumen del run).
  - `agent`: vacío en summary; los detalles del LLM call viven en el expand (R13).
  - `loop_iter`: `{platform} · {theme}` truncado a 60 chars (ej. `instagram · Lanzamiento Air Max temporada otoño`).
  - `validator`: `{rule_count} reglas · {len(violations)} violaciones` (con coloreo rojo si > 0).
  - `retry`: `retry {retry_index}/2 · feedback: {first_60_chars}…`.
- R13. Los nodos `kind="agent"` con `agent_message` atado exponen, dentro del `<details>` expandido: prompt del system colapsable (resumen + expand), user input, response. **Reusa el mismo partial Jinja que la vista flat actual** (`runs/_agent_message.html`, a extraer de `runs/timeline.html` líneas 31-54) para evitar duplicación de render.
- R14. Estados visualmente distintos: `running` (azul, con `aria-busy`), `success` (verde tenue), `failed` (rojo con `error_message` inline), `skipped` (gris). El color es secundario; el ícono + texto es la señal primaria (no comunicar status solo por color, R14 alinea con la regla del companion brainstorm `ui-clarity-and-settings` R12).
- R14.1. **Default open/closed por kind y status (heurística server-side)** — para que la vista sea útil en vivo sin requerir interacción, el server renderiza con `<details open>` los nodos cuyo `status IN ("running", "failed")`, y colapsados los `success`/`skipped`. Limitación aceptada: cuando un run termina exitosamente, todos los nodos colapsan en el siguiente tick — el operador re-expande manualmente para drilldown post-mortem. Se acepta porque (a) el caso vivo es el dominante (operador mira durante el run, no después), (b) el flat view (`?view=flat`) sigue disponible para post-mortem rápido sin clicks. Este requirement reemplaza la mitigación más invasiva (localStorage client-side, morphdom).
- R15. La vista del trace tree se auto-refresca cada **1 segundo** mientras `agent_run.status=="running"`, vía HTMX `hx-trigger="every 1s"`. Cuando el run finaliza, la respuesta del endpoint omite el `hx-trigger` (el `<article>` raíz se re-renderiza sin el atributo, deteniendo el polling). El swap es del subárbol completo (`hx-target="#trace-root"`, `hx-swap="outerHTML"`); el renderizado server-side regenera todo el árbol en cada tick. Combinado con R14.1, los nodos abiertos por default permanecen abiertos a través de los swaps porque el server los re-renderiza con `open` (no se preserva DOM identity, se preserva la heurística).
- R15.1. **Endpoint del re-render**: nuevo `GET /runs/{run_id}/tree-fragment` (server-rendered HTML del subárbol completo, no JSON). Separado del polling actual `/api/runs/{run_id}/status` que sirve a la pantalla de trigger (esa pantalla sigue redirigiendo al cycle en `success`, sin cambios). Las dos vistas coexisten con cadencias y propósitos distintos.
- R16. La vista incluye un panel de "header" con: status global, elapsed, tokens acumulados (de `agent_runs.tokens_used`, agregado al cierre o nullable durante el run), costo acumulado, count de steps por status (`24 success · 1 running · 0 failed`). Counts derivados del subárbol — los numbers son reales, no estimaciones por `elapsed_seconds` como hoy.

**UI: integración con la vista actual**

- R17. El partial de polling (`runs/_polling.html`) deja de "adivinar" el paso actual por elapsed seconds. **Regla concreta de presentación** (resuelve la ambigüedad "último step running" — durante un run hay 3-4 steps `running` simultáneos):
  1. **Texto principal**: el `loop_iter` running más reciente (orden por `started_at DESC`), formateado como `"{verb} pieza {N} de {total}"` donde `N = count(loop_iter children con status=success) + 1` y `total = count(loop_iter children del workflow root)`.
  2. **Texto secundario** (sub-acción): el deepest non-loop_iter step running bajo ese `loop_iter` — por ejemplo `"Generando copy"` (kind=agent), `"Validando brand compliance"` (kind=validator), `"Reintentando (2/2)"` (kind=retry).
  3. Si no hay `loop_iter` running aún (fase inicial: workflow → grid_planner): mostrar el name del agent step running (`"Planificando grid (Grid Planner)"`).
  4. Cuando todos los steps cierran y el run pasa a `success`, redirige al cycle como hoy.
- R18. La página `/clients/{slug}/cycles/{id}` agrega un link directo al trace tree del run que generó el cycle (hoy hay que ir a la lista de runs primero).

**Compatibilidad con futuros workflows (design principle, no requirement bloqueante)**

- R19. La API del Step Tracer (`RunContext`) y la UI de trace tree están diseñadas para que un workflow futuro pueda reusarlas sin tocarlas: el coordinator nuevo recibe un `RunContext` por inyección, abre steps con `kind`s existentes, y si necesita un `kind` nuevo se agrega al enum (sumar enum value en SQLite es una migración trivial; la UI tiene render genérico para kinds desconocidos: ícono neutro + name). **Esto es una guía de diseño, no un requirement validable** — sin un segundo workflow concreto no se puede falsificar. La validación real ocurre cuando aterriza el segundo workflow (probable: weekly diagnosis o creative orders del Roadmap). En planning se sketcheará un workflow ficticio (3 fases + 1 LLM call + persistencia) para presionar la API antes de congelarla, sin escribir código.

## Success Criteria

**Funcionales (verificables manualmente con un trigger en seed_dev_data):**

- El operador, mientras corre un trigger manual, ve un árbol que avanza nodo a nodo cada ~1s sin recargar la página, identifica en qué pieza va, y si una pieza está en retry.
- Después de un run fallido, el operador navega al trace tree y en menos de 30s identifica: cuál fue el step que falló (rojo, abierto por default por R14.1), cuántos retries hubo, qué violaciones de validators dispararon retries, y el `error_message` del SDK si aplica.
- Tras un crash silencioso (kill -9 al proceso mid-run): al reiniciar el server, el header panel del run en cuestión NO muestra steps `running` huérfanos; todos quedaron marcados `failed` por R10.

**Performance (medibles con un smoke run de 24 piezas):**

- P95 de render del endpoint `GET /runs/{id}/tree-fragment` < 500ms con ~80-100 nodos persistidos y un writer concurrente (el coordinator).
- Cero `database is locked` errors en logs durante el smoke run (verifica que R3.1 — WAL + busy_timeout — está activo).
- Tick drops del polling < 5% sobre un run de 5 min (cantidad de ticks recibidos / cantidad esperada > 0.95).

**Extensibilidad (no medible hasta el segundo workflow; checklist al planning):**

- El sketch del segundo workflow (en planning, sin escribir código) se expresa con la API actual del `RunContext` sin necesitar nuevos métodos públicos. Si requiere métodos nuevos, esos se incluyen en R4-R7 antes de cerrar planning.

## Scope Boundaries

- **No** se introduce SSE/WebSockets en este alcance. Polling HTMX cada 1s es suficiente para single-operator. Si más adelante el lag visible duele, agregar un endpoint SSE para los eventos de step es un cambio aislado al partial.
- **No** se instrumenta el LLM raw ni cada tool call (ej. `get_brand_vault_context`) como nodo del tree en el día 1. Steps a nivel de agente + validator + retry alcanza para la vista "tipo AgnoOS" objetivo. Si después se quiere drilldown más fino, sumar `kind="tool_call"` y `kind="llm_call"` es aditivo.
- **No** se construye un dashboard global "control room" multi-cliente/multi-run en este alcance. La tabla `run_steps` ya soporta esa query, queda como Fase B.
- **No** se reemplaza Pico.css ni se introduce un componente de tree pre-armado (Treant.js, Tabulator, etc.) ni se vendoriza extensión `htmx-ext-morph`. La preservación de estado expandido se resuelve con la heurística server-side de R14.1, no con DOM-identity preservation.
- **No** se cambia el modelo declarativo del workflow. El Step Tracer es **imperativo**: el coordinator escribe `async with ctx.step(...)`. No se construye un sistema tipo Airflow/Prefect.
- **No** se reescribe `agent_messages`. Solo se le suma una FK opcional a `run_steps`. El timeline plano actual sigue funcionando como vista alternativa (`?view=flat`) hasta que el trace tree esté validado y/o indefinidamente.
- **No** se mide ni grafica latencia entre steps (ej. tiempo "muerto" entre el cierre de un step y la apertura del siguiente). Las métricas son por step, no agregadas inter-step.
- **No** se persiste el estado expandido del operador entre ticks ni entre sesiones (no localStorage, no cookies). La heurística R14.1 es suficiente para el caso vivo; el operador acepta re-expandir manualmente para post-mortem.
- **No** se cierra la puerta a envolver el coordinator en un Agno `Team` más adelante (CLAUDE.md menciona ese path como roadmap). El Step Tracer es independiente del modelo procedural-vs-Team: si en el futuro el coordinator pasa a `Team`, los `RunContext.step` calls pueden insertarse en hooks de Agno (on_agent_start/on_agent_end). Esta brainstorm no apuesta contra ese path; lo precede.

## Key Decisions

- **Tabla nueva `run_steps` en vez de extender `agent_messages`** — el step de workflow y el mensaje LLM son entidades distintas. La alternativa más liviana evaluada (sumar `parent_message_id` + `step_kind` a `agent_messages`, con filas tipo `role="step"` sin LLM content) se descartó porque overloadea la semántica de la tabla y obliga a queries con condicionales (`WHERE step_kind IS NOT NULL`); el costo extra del nuevo table + JOIN es aceptable contra esa deuda. La FK `agent_messages.run_step_id` une las dos entidades sin acoplar su evolución.
- **Imperativo, no declarativo** — los workflows actuales y previsibles tienen loops dinámicos (`for piece in skeleton`). Forzar declarativo (lista de steps + decoradores) agrega ceremonia sin pagar y rompe la legibilidad del coordinator. La API es `async with ctx.step(...)`.
- **Polling 1s en lugar de SSE** — single-operator + árboles chicos (decenas de nodos) hacen que el costo de polling sea despreciable, y permite postergar la complejidad de SSE (reconexión, back-pressure, EventSourceResponse) hasta que duela. Cuando duela, el cambio es localizado a un endpoint.
- **Re-render server-side completo del subárbol en cada tick + heurística open-by-default (R14.1)** — diff incremental no se justifica con árboles chicos. El estado expandido NO se preserva DOM-side; se reconstruye server-side por la heurística (running/failed → open, success/skipped → closed). Limitación aceptada: post-completion, todo colapsa y el operador re-expande manualmente — el flat view (`?view=flat`) cubre el caso post-mortem rápido. Se descartaron explícitamente: localStorage client-side (rompe "sin JS custom"), htmx-morph extension (vendor extra), per-step polling (defeats simplicity).
- **Render con `<details>`/`<summary>` recursivo vs flat con CSS indent** — decisión deferida a planning con preferencia por `<details>` por simplicidad y por accesibilidad nativa. Flat es plan B si (a) profile muestra que recursión Jinja excede el budget de R-perf, o (b) la profundidad real (workflow → loop_iter → retry → agent → expand) genera indent visualmente inviable en el viewport del operador.
- **Granularidad: agentes + validators + retries (sin tool calls ni LLM raw)** — alcanza para la experiencia "tipo AgnoOS" objetivo. Validators como filas separadas (vs mergear a `payload_json` del parent) se mantiene a propósito: el operador necesita ver "qué validador falló y cuándo" sin abrir el `loop_iter`; mergearlos al parent obliga a un click extra para info diagnóstica. El costo (~40% más rows: ~145 vs ~85 para 24 piezas) es aceptable para SQLite + WAL.
- **`RunContext` se inyecta, no es global** — pasarlo explícito por argumentos evita acoplar a `contextvars` o singletons. Es serializable, testeable, y cualquier nuevo agente que lo reciba sabe que tiene que abrir steps.
- **El partial de polling existente deja de "adivinar"** — R17 define la regla concreta: `loop_iter` running más reciente para el text principal, deepest non-loop_iter child para el text secundario. Esto borra deuda funcional ya identificada en el brainstorm `ui-clarity-and-settings` (R16 sobre progreso percibible) y la subsume — **R16b de ese brainstorm queda obsoleto y debe borrarse de su doc** (ver Next Steps).
- **Naming "Step Tracer" en vez de "Workflow Runner"** — el módulo es telemetría, no runtime. El coordinator sigue siendo dueño del control de flujo. Llamarlo "runner" invita a que un futuro PR le agregue retry policies, scheduling, fan-out — work que pertenece al coordinator. El nombre elegido lo deja en su lugar.

## Dependencies / Assumptions

- **Confirmado** en `app/db/models/agent_run.py` y `docs/solutions/best-practices/sqlalchemy-mutabledict-json-columns-2026-05-02.md`: `MutableDict.as_mutable(JSON)` es el patrón válido para `run_steps.payload_json`.
- **Confirmado** por feasibility review: `app/agents/content/strategy_coordinator.py` se estructura como el doc describe (grid_planner → for piece in skeleton → _generate_with_retries con MAX_RETRIES_PER_PIECE=2 → _validate_piece). El refactor con `RunContext` encaja sin pelearse con control de flujo.
- **Confirmado** por feasibility review: HTMX 1.9.12 (vendored) soporta `hx-trigger="every 1s"` nativo; el patrón de auto-stop por omisión del atributo en la respuesta es válido.
- **Confirmado contra `app/db/session.py`** que NO setea WAL ni `foreign_keys=ON`. R3.1 lo formaliza como bloqueante en vez de assumption.
- Asume que el operador acepta el lag visible de ~1s del polling como "estructuralmente equivalente a AgnoOS" suficiente. Si la queja real es que 1s se siente lento, el plan B (SSE) está dimensionado.
- Asume que la tabla `agent_messages` actual se mantiene como entidad de "llamada LLM" y NO se migra su semántica. Solo se suma la FK `run_step_id`.
- Asume que el operador acepta la limitación de R14.1 (post-success todos los nodos colapsan, requiere re-expansión manual para post-mortem). Si en uso real esto fricciona, la mitigación es agregar `?view=flat` como default post-completion automáticamente.

## Outstanding Questions

### Resolve Before Planning

- **R16b del brainstorm `ui-clarity-and-settings`** (columna `current_step` en `agent_runs` + escritura del coordinator) queda subsumido por R17 + R3 de este doc. Acción: borrar R16b explícitamente de `docs/brainstorms/2026-05-02-ui-clarity-and-settings-requirements.md` antes de empezar a planificar. Si R16b se ejecuta primero, crea una columna que después hay que des-cablear — rework con cero recovery value.

### Deferred to Planning

- [Affects R4][Technical] ¿`StepKind` es un `Enum` Python o un `Literal[...]` + check constraint en SQL? Decidir consistencia con cómo modelan otros enums en el código actual (`AgentRun.status`, `ContentPiece.status` son strings sin constraint).
- [Affects R5][Technical] El `_persist_trace` actual del coordinator se reemplaza por `RunContext.attach_message`. La transición: nueva migración suma `run_step_id` nullable; el coordinator nuevo lo popula; se difiere el make-non-null a una migración futura cuando todos los runs nuevos tengan steps. `agent_message_repo.append` necesita aceptar `run_step_id` como kwarg opcional.
- [Affects R8][Technical] El step `kind="workflow"` del coordinator, ¿es uno solo (`name="strategy_coordinator"`) o son N (uno por fase: "load_context", "plan_grid", "generate_copies")? Inclinación: uno solo + steps `kind="agent"` directamente debajo. Validar legibilidad del árbol resultante con un seed real.
- [Affects R11][Technical] Confirmar el toggle `?view=flat` y el comportamiento del breadcrumb desde el trace tree (link al cycle generado, no solo al cliente, para que el flujo "run terminó → veo el cycle" sea 1 click).
- [Affects R11][Performance] Render con `<details>` recursivo Jinja vs render flat con CSS indent: bench rápido en planning con 100 nodos sintéticos. Si recursivo P95 < 500ms (R-perf), seguir; si no, plan B flat.
- [Affects R15.1][Technical] Estrategia de carga del subárbol: `selectinload(RunStep.children)` vs single query con materialized path vs CTE recursivo. Inclinación: `selectinload` por simplicidad y por que SQLite soporta CTEs recursivos sin problema en versiones recientes; bench en planning si pesa.
- [Affects R19][Technical] Sketch de un workflow ficticio de "weekly diagnosis" (3 fases + 1 LLM call + persistencia + 1 anomaly check con threshold + 1 alert) usando solo la API actual de `RunContext`. Si requiere métodos nuevos del context, agregarlos a R4-R7 antes de cerrar planning.

## Next Steps

-> `/ce:plan` for structured implementation planning.

**Coordinación con `2026-05-02-ui-clarity-and-settings-requirements.md`:** este brainstorm se ejecuta **antes** del Track A de ese otro doc, porque R17 aquí subsume R16b allá. La acción explícita en planning: borrar R16b del companion doc y referenciar este brainstorm como su reemplazo. Track B del companion (settings page con API key + modelo) es independiente y se puede ejecutar en paralelo.
