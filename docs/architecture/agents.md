# Arquitectura de agentes

> Diagramas del pipeline Content Calendarization. Generados desde el estado actual del código (`brain/components/agents-content.md`, `brain/components/tools.md`, `brain/components/prompts.md`).
> **Last verified:** 2026-05-03 (post-batch+retry refactor)

El sistema tiene **un único pipeline LLM**, implementado como `agno.workflow.Workflow` declarativo en `app/workflows/content_workflow.py`. **Cinco agentes Agno**: `Context Analyst → Ideator → Calendarizer → Copy Batch Generator (coherencia cross-pieza) → Copy Generator (retry single)`. Más executors Python (operaciones DB + transformaciones) compuestos con primitivos nativos `Step` / `Loop` / `Condition`. La orquestación es declarativa; el control fino sale de los primitivos del runtime.

**Premisa**: la grilla cuenta una historia coherente, no 20 posts inconexos. Por eso el copy se produce en **un solo batch** (1 LLM call con todas las skeletons + brand vault + brief estratégico) y solo las piezas que fallan validación caen al retry granular per-pieza, que recibe las siblings ya aprobadas como contexto.

---

## 1. Arquitectura completa del pipeline

```mermaid
flowchart TB
    subgraph entry["Entry points (todos manuales — no hay scheduler)"]
        BULK["POST /triggers/generate-all<br/>(botón dashboard, itera<br/>todos los clientes activos)"]
        API["POST /api/triggers/<br/>generate-cycle/{slug}"]
        UI["POST /clients/{slug}/generate<br/>(BackgroundTask)<br/>+ cycle_focus opcional"]
    end

    HELPER["create_agent_run_for_strategy<br/>(app/api/services/strategy_runner.py)<br/>━━━━━━━━━━━━━━━<br/>INSERT agent_runs status=running<br/>retorna agent_run_id"]
    RUNNER["run_workflow_for_run<br/>(BackgroundTask entry)<br/>━━━━━━━━━━━━━━━<br/>build_content_workflow()<br/>workflow.arun(input=..., session_id=...)<br/>UPDATE agent_runs con tokens+cost al cierre"]

    subgraph wf["Agno Workflow (declarativo, telemetry=False)"]
        LC["Step load_context (executor)<br/>━━━━━━━━━━━━━━━<br/>resuelve plan, brand_rules, OKRs<br/>convierte format_mix mensual → quincenal<br/>cycle_pillars (input opcional)<br/>crea ContentCycle<br/>popula session_state"]
        CA["Step context_analyst (Agent LLM)<br/>━━━━━━━━━━━━━━━<br/>output_schema=StrategicBrief"]
        PI["Step prepare_ideator_input (executor)"]
        ID["Step ideator (Agent LLM)<br/>━━━━━━━━━━━━━━━<br/>output_schema=ContentIdeas<br/>≥1.5x pieces_per_cycle"]
        PC["Step prepare_calendarizer_input (executor)"]
        CL["Step calendarizer (Agent LLM)<br/>━━━━━━━━━━━━━━━<br/>output_schema=CalendarizerOutput<br/>respeta format_mix QUINCENAL exacto"]
        PS["Step persist_skeleton (executor)<br/>━━━━━━━━━━━━━━━<br/>naming + tag con skeleton_id<br/>session_state['skeletons']"]

        COND{"Condition<br/>plan.includes_copy"}

        subgraph batch["Pass 1: BATCH coherente (1 LLM call)"]
            PB["Step prepare_batch_input (executor)<br/>━━━━━━━━━━━━━━━<br/>todas las skeletons +<br/>brand_voice + brief +<br/>cycle_pillars"]
            CB["Step copy_batch_generator (Agent LLM)<br/>━━━━━━━━━━━━━━━<br/>output_schema=BatchCopyOutput<br/>{contents: list[CopyContent]}<br/>solo campos editables<br/>tools=[get_brand_vault_context]"]
            MV["Step merge_and_validate_batch (executor)<br/>━━━━━━━━━━━━━━━<br/>aplica copies a skeletons<br/>valida c/u<br/>separa clean / retry_queue"]
        end

        RC{"Condition<br/>has_pending_retries"}

        subgraph retryLoop["Pass 2: Loop retry_failed_pieces (solo violaciones)"]
            POP["Step pop_next_retry (executor)"]
            PRI["Step prepare_retry_input (executor)<br/>━━━━━━━━━━━━━━━<br/>pieza fallida + violaciones +<br/>siblings ya aprobadas (contexto)"]
            CG["Step copy_generator (Agent LLM, retry)<br/>━━━━━━━━━━━━━━━<br/>output_schema=CopyContent<br/>tools=[get_brand_vault_context]"]
            MS["Step merge_and_validate_single (executor)<br/>━━━━━━━━━━━━━━━<br/>re-valida<br/>clean / requeue (≤MAX_RETRY_ATTEMPTS=2)<br/>/ manual_review"]
        end

        NM["Step apply_naming_to_skeletons (executor)<br/>(plan sin copy: solo titles)"]

        PA["Step persist_all (executor)<br/>━━━━━━━━━━━━━━━<br/>commit-per-piece<br/>clean → borrador_ia<br/>manual_review → requiere_revision_manual"]
        FN["Step finalize (executor)<br/>━━━━━━━━━━━━━━━<br/>resumen logs<br/>tokens+cost los extrae<br/>el runner del WorkflowRunOutput"]
    end

    subgraph tools["Tools layer"]
        BVTOOL["get_brand_vault_context<br/>(client_slug, query, top_k=3)"]
    end

    subgraph knowledge["Knowledge"]
        LANCE[("LanceDB<br/>brand_vault chunks")]
        BVDB[("brand_vaults / brand_vault_versions<br/>SQLite source-of-truth")]
    end

    subgraph prompts["Prompts (source-of-truth = SQLite)"]
        PROMPTS_TBL[("prompts table<br/>━━━━━━━━━━━━━━━<br/>context_analyst.md<br/>ideator.md<br/>calendarizer.md<br/>copy_generator.md<br/>━━━━━━━━━━━━━━━<br/>seed aditiva: importa<br/>cualquier .md no presente")]
    end

    subgraph db["Persistencia (SQLite — data/app.db)"]
        T_RUNS[("agent_runs<br/>handle público de la UI<br/>tokens_used, cost_usd<br/>metadata_json (cycle_id, model_snapshot)")]
        T_CYCLES[("content_cycles")]
        T_PIECES[("content_pieces<br/>status: borrador_ia /<br/>requiere_revision_manual /<br/>aprobado_con_override")]
        T_PLANS[("service_plans<br/>format_mix mensual<br/>includes_copy")]
        T_AGNO[("agno_sessions<br/>agno_schema_versions<br/>━━━━━━━━━━━━━━━<br/>step tree, per-step metrics<br/>(tracing nativo Agno)")]
    end

    BULK --> HELPER
    API --> HELPER
    UI --> HELPER
    HELPER --> T_RUNS
    HELPER --> RUNNER
    RUNNER --> LC

    LC --> T_CYCLES
    LC --> T_RUNS
    LC -.->|reads| T_PLANS
    LC -.->|reads| BVDB
    LC --> CA

    CA -.->|load_prompt| PROMPTS_TBL
    CA --> PI
    PI --> ID
    ID -.->|load_prompt| PROMPTS_TBL
    ID --> PC
    PC --> CL
    CL -.->|load_prompt| PROMPTS_TBL
    CL --> PS
    PS --> COND

    COND -->|true| PB
    PB --> CB
    CB -.->|load_prompt| PROMPTS_TBL
    CB -.->|tool call| BVTOOL
    CB --> MV
    MV --> RC
    RC -->|retry_queue no vacío| POP
    POP --> PRI
    PRI --> CG
    CG -.->|load_prompt| PROMPTS_TBL
    CG -.->|tool call| BVTOOL
    BVTOOL --> LANCE
    LANCE -.->|indexed from| BVDB
    CG --> MS
    MS -->|violations + attempts<MAX| POP
    MS -->|clean / MAX attempts| RC
    RC -->|queue vacío| PA

    COND -->|false| NM
    NM --> PA

    PA -->|commit-per-piece| T_PIECES
    PA --> FN
    FN --> T_AGNO
    FN --> RUNNER
    RUNNER --> T_RUNS

    classDef llmNode fill:#e1f0ff,stroke:#1e6aa8,stroke-width:2px
    classDef execNode fill:#e8f5e8,stroke:#2d6a2d,stroke-width:1px
    classDef detNode fill:#fff4e1,stroke:#a87a1e,stroke-width:2px
    classDef dbNode fill:#f0f0f0,stroke:#666,stroke-width:1px
    class CA,ID,CL,CB,CG llmNode
    class LC,PI,PC,PS,PB,POP,PRI,NM,PA,FN execNode
    class MV,MS detNode
    class T_RUNS,T_CYCLES,T_PIECES,T_PLANS,T_AGNO,PROMPTS_TBL,LANCE,BVDB dbNode
```

---

## 2. Comunicación entre steps (data flow)

```mermaid
sequenceDiagram
    autonumber
    participant Caller as Caller<br/>(API / UI / bulk button)
    participant Helper as strategy_runner
    participant Runner as run_workflow_for_run
    participant WF as Agno Workflow
    participant Agents as Agno Agents<br/>(LLM)
    participant DB as SQLite
    participant Agno as agno_sessions

    Caller->>Helper: create_agent_run_for_strategy(...)
    Helper->>DB: INSERT agent_runs (status=running)
    Helper-->>Caller: agent_run_id
    Caller->>Runner: run_workflow_for_run(<br/>agent_run_id, client_id,<br/>weekly_trends, commercial_dates,<br/>cycle_focus, cycle_pillars)

    Note over Runner: build_content_workflow()<br/>resolve_runtime_settings × 5<br/>(snapshot por agente:<br/>context_analyst, ideator,<br/>calendarizer, copy_batch_generator,<br/>copy_generator)

    Runner->>WF: workflow.arun(input=..., session_id=...)

    WF->>WF: load_context (executor)
    Note right of WF: lee plan + brand_rules (DB) + OKRs<br/>convierte format_mix MENSUAL → QUINCENAL<br/>(cycle_start.day ≤15 → ceil/2, sino floor/2)<br/>crea ContentCycle, popula session_state
    WF->>DB: INSERT content_cycles
    WF->>DB: UPDATE agent_runs.metadata_json<br/>(cycle_id, model_snapshot)

    WF->>Agents: context_analyst (Agent.arun)
    Agents-->>WF: StrategicBrief
    WF->>WF: prepare_ideator_input
    WF->>Agents: ideator (Agent.arun)
    Agents-->>WF: ContentIdeas (≥1.5x)
    WF->>WF: gate_after_ideator<br/>+ prepare_calendarizer_input<br/>(inyecta format_mix QUINCENAL)
    WF->>Agents: calendarizer (Agent.arun)
    Agents-->>WF: CalendarizerOutput (skeletons)
    WF->>WF: persist_skeleton<br/>(naming + tag con skeleton_id,<br/>session_state.skeletons)

    alt plan.includes_copy
        WF->>WF: prepare_batch_input<br/>(skeletons + brand_voice +<br/>brief + cycle_pillars)
        WF->>Agents: copy_batch_generator (Agent.arun)<br/>1 LLM call con TODAS las skeletons
        Note right of Agents: tool: get_brand_vault_context<br/>(LanceDB retrieval)
        Agents-->>WF: BatchCopyOutput (coherente)
        WF->>WF: merge_and_validate_batch<br/>aplica copies + valida c/u<br/>→ clean_pieces / retry_queue

        opt has_pending_retries
            loop Loop retry_failed_pieces (max=200, end=retry_queue_empty)
                WF->>WF: pop_next_retry
                WF->>WF: prepare_retry_input<br/>(violaciones + siblings clean)
                WF->>Agents: copy_generator (single retry)
                Agents-->>WF: CopyContent
                WF->>WF: merge_and_validate_single<br/>(reencola hasta MAX_RETRY_ATTEMPTS=2,<br/>luego cae a manual_review)
            end
        end
    else !includes_copy
        WF->>WF: apply_naming_to_skeletons
    end

    WF->>WF: persist_all (commit-per-piece)
    WF->>DB: INSERT content_pieces<br/>(clean → borrador_ia,<br/>manual_review → requiere_revision_manual)

    WF->>WF: finalize
    WF->>Agno: agno_sessions (step tree, metrics)
    WF-->>Runner: WorkflowRunOutput

    Runner->>DB: UPDATE agent_runs<br/>(status=success, tokens_used, cost_usd)
    Runner-->>Caller: void
```

---

## 3. Pass 1 (batch coherente) + Pass 2 (retry granular) — zoom

El Copy Generator dejó de ser un Loop per-pieza. Ahora hay **dos pases**: el primero es 1 LLM call que ve todas las skeletons + brand vault + brief; el segundo es un Loop granular que solo se ejecuta sobre las piezas que el primer pase falló validación.

```mermaid
stateDiagram-v2
    [*] --> Skeletons: persist_skeleton<br/>session_state.skeletons

    Skeletons --> Pass1: prepare_batch_input<br/>(todas las skeletons +<br/>brand_voice + brief + cycle_pillars)
    Pass1 --> BatchAgent: copy_batch_generator (1 LLM call)
    BatchAgent --> MergeBatch: BatchCopyOutput<br/>{contents: list[CopyContent]}
    MergeBatch --> Split: merge_and_validate_batch<br/>aplica copies + valida c/u

    Split --> AllClean: retry_queue == []
    Split --> Pass2: retry_queue ≠ []

    state Pass2 {
        [*] --> Pop: pop_next_retry
        Pop --> PrepareRetry: prepare_retry_input<br/>(violaciones específicas +<br/>siblings ya aprobadas)
        PrepareRetry --> RetryAgent: copy_generator (single)
        RetryAgent --> RevalidateOne: CopyContent
        RevalidateOne --> CleanedPiece: violations == []
        RevalidateOne --> Requeue: violations ≠ []<br/>attempts < MAX_RETRY_ATTEMPTS=2
        RevalidateOne --> Exhausted: attempts == MAX_RETRY_ATTEMPTS
        Requeue --> Pop: re-encola
        CleanedPiece --> [*]: → clean_pieces
        Exhausted --> [*]: → manual_review
    }

    Pass2 --> AllClean: retry_queue vacío

    AllClean --> Persist: persist_all<br/>(commit-per-piece)
    Persist --> [*]

    note right of MergeBatch
        Validators defensivos:
        si copy_batch_generator devuelve
        un payload no parseable (e.g. 401),
        cuenta como violation máxima
        en lugar de romper el step.
        Misma defensa en Pass 2.
    end note

    note right of Pass2
        Loop nativo Agno (Loop retry_failed_pieces,
        max_iterations=200, end_condition=retry_queue_empty).
        Envuelto en Condition has_pending_retries
        para evitar 1 iteración fantasma cuando
        el batch sale limpio.
    end note

    note right of Persist
        clean_pieces → status=borrador_ia
        manual_review → status=requiere_revision_manual

        UI HITL:
        - POST /pieces/{id}/edit (re-valida)
        - POST /pieces/{id}/approve-override
          (con manual_override_reason)
    end note
```

**Por qué dos pases.** Cuando el Copy Generator era un Loop per-pieza, cada pieza se generaba aislada de las demás → la grilla no contaba una historia (hooks repetidos, sin callbacks, sin progresión). El batch resuelve la coherencia narrativa en 1 LLM call. Pero un solo LLM call puede fallar validación en algunas piezas — ahí entra el retry granular, que sí necesita aislamiento per-pieza pero aprovecha las siblings ya aprobadas como contexto.

---

## 4. Conversión `format_mix` mensual → quincenal

El plan declara cantidades **mensuales** en `service_plans.format_mix`. Cada ciclo del workflow es **quincenal**, así que `load_context` reparte la matriz con `monthly_to_biweekly_format_mix(monthly_mix, cycle_start)`. Regla determinista: la 1ra mitad del mes redondea hacia arriba; la 2da, hacia abajo. Suma de ambas quincenas = total mensual.

```mermaid
flowchart LR
    M["plan.format_mix MENSUAL<br/>━━━━━━━━━━━━━━━<br/>{instagram:<br/>  reel: 4, story: 8<br/>}<br/>{facebook:<br/>  post: 4, story: 4<br/>}<br/>━━━━━━━━━━━━━━━<br/>= 20 piezas/mes"]
    DAY{cycle_start.day}
    H1["1ra quincena (días 1-15)<br/>ceil(monthly / 2)<br/>━━━━━━━━━━━━━━━<br/>{instagram:<br/>  reel: 2, story: 4<br/>}<br/>{facebook:<br/>  post: 2, story: 2<br/>}<br/>━━━━━━━━━━━━━━━<br/>= 10 piezas/quincena"]
    H2["2da quincena (días 16+)<br/>floor(monthly / 2)<br/>━━━━━━━━━━━━━━━<br/>{instagram:<br/>  reel: 2, story: 4<br/>}<br/>{facebook:<br/>  post: 2, story: 2<br/>}<br/>━━━━━━━━━━━━━━━<br/>= 10 piezas/quincena"]
    SUM["Σ = 20 piezas/mes ✓"]

    M --> DAY
    DAY -->|≤15| H1
    DAY -->|≥16| H2
    H1 --> SUM
    H2 --> SUM

    classDef noteNode fill:#fff8dc,stroke:#a87a1e,stroke-width:1px
    class SUM noteNode
```

**Casos impares** (suma asimétrica, total preservado):

| `monthly` | 1ra quincena (`ceil`) | 2da quincena (`floor`) | Σ |
|---|---|---|---|
| 4 | 2 | 2 | 4 ✓ |
| 3 | 2 | 1 | 3 ✓ |
| 2 | 1 | 1 | 2 ✓ |
| 1 | 1 | 0 | 1 ✓ |

Cuando un `(platform, format)` cae a 0 en una quincena (caso `monthly=1`), se omite del dict resultante. `CalendarizerOutput.pieces.min_length=0` tolera explícitamente que esa pieza no exista en una quincena.

---

## Lecturas clave

- **Workflow declarativo, no procedural**: `app/workflows/content_workflow.py` define el pipeline con `Step`/`Loop`/`Condition` de Agno. El control fino (retry budget, end_condition, branching) sale de los primitivos del runtime — no se reimplementa en Python.
- **Cinco agentes LLM**: Context Analyst, Ideator, Calendarizer, Copy Batch Generator, Copy Generator (retry single). Cada uno con `output_schema` Pydantic propio. Los dos del copy son los únicos con tools (`get_brand_vault_context`).
- **Coherencia por batch + retry granular**: el Copy Batch Generator produce los copies de toda la quincena en 1 LLM call (con todas las skeletons + brand vault + brief), respetando la regla "la grilla cuenta una historia". Solo las piezas que fallan validación entran al Loop `retry_failed_pieces` per-pieza, que recibe las siblings clean como contexto. Reemplaza al ex Loop per-pieza que aislaba cada pieza del resto.
- **Executors Python**: `load_context`, `prepare_ideator_input`, `gate_after_ideator`, `prepare_calendarizer_input`, `persist_skeleton`, `prepare_batch_input`, `merge_and_validate_batch`, `pop_next_retry`, `prepare_retry_input`, `merge_and_validate_single`, `apply_naming_to_skeletons`, `persist_all`, `finalize`. Cada uno recibe `(StepInput, RunContext)` y muta `session_state`.
- **State sharing vía `session_state`**: dict serializable que persiste durante todo el run. Agno introspecta la signatura del executor y le pasa `run_context` solo si lo declara.
- **`format_mix` mensual, ciclos quincenales**: `monthly_to_biweekly_format_mix` reparte el plan en dos mitades del mes (ceil 1ra, floor 2da). Suma de ambas = contrato mensual.
- **Snapshot de runtime settings al build**: `resolve_runtime_settings(db, agent_name)` se llama 5 veces (una por agente) al construir el Workflow. Los retries del Loop `retry_failed_pieces` reusan el mismo `copy_generator` (mismo modelo + key). Mid-run no cambia (auditabilidad).
- **Tools como capa de aislamiento**: por la regla de capas (`agents/ → tools/ → services/+knowledge/`), el LLM nunca toca LanceDB ni Notion directamente. Hoy hay un solo tool: `get_brand_vault_context`.
- **Validators determinísticos defensivos**: las hard rules (Brand Compliance, Format) viven en Python puro (`app/validators/`), no en prompts. `merge_and_validate_batch` y `merge_and_validate_single` son defensivos: si los agentes copy devuelven un payload no parseable (caso típico: error 401 devuelto como string), se interpreta como violación máxima en lugar de romper el step.
- **Commit-per-piece** sigue siendo el contrato: cada pieza es una transacción independiente — un crash deja piezas parciales recuperables, no un cycle vacío. El cycle queda en `status="draft"` y el humano puede salvar desde la UI.
- **Persistencia dual en `data/app.db`**: nuestras tablas (`agent_runs`, `content_cycles`, `content_pieces`, `service_plans`, `prompts`, …) más las tablas Agno (`agno_sessions`, `agno_schema_versions`) que persisten el step tree y métricas por step. La timeline detallada vive ahí — la UI propia muestra solo el handle del run.
- **`telemetry=False`** en el Workflow: nada se postea a `os-api.agno.com`.
- **Prompts como data en SQLite (seed aditiva)**: tabla `prompts` es source-of-truth post-bootstrap; los `.md` en disco son ficción versionada. `seed_prompts_if_empty()` importa cualquier `.md` que aún no esté en DB — agregar un agente nuevo = agregar `<nombre>.md` y reiniciar.

## Referencias cruzadas

- [[../brain/components/agents-content]] — quirks completos: `caller-creates-the-agent-run`, `commit-per-piece-leaves-cycle-in-draft`, `runtime-settings-snapshot-resolved-once-at-workflow-build`, `app-settings-empty-string-asymmetric-by-key`, `model-for-kwargs-required-as-snapshot-tripwire`, `agno-step-executor-runtime-introspection`
- [[../brain/components/tools]]
- [[../brain/components/prompts]]
- [[../brain/components/validators]]
- [[../brain/components/knowledge]]
- [[../brain/components/db]] — sección `service_plans` + nota de tablas Agno

## Sources

- `app/workflows/content_workflow.py` — Workflow Agno declarativo: Steps, Loops, Conditions, `SqliteDb`, `telemetry=False`
- `app/workflows/executors.py` — `load_context`, `prepare_ideator_input`, `gate_after_ideator`, `prepare_calendarizer_input`, `persist_skeleton`, `prepare_batch_input`, `merge_and_validate_batch`, `pop_next_retry`, `prepare_retry_input`, `merge_and_validate_single`, `apply_naming_to_skeletons`, `persist_all`, `finalize`, end_conditions, evaluator
- `app/agents/content/context_analyst.py` — `output_schema=StrategicBrief`
- `app/agents/content/ideator.py` — `output_schema=ContentIdeas` (≥1.5x pieces_per_cycle)
- `app/agents/content/calendarizer.py` — `output_schema=CalendarizerOutput` (`min_length=0` para tolerar quincenas vacías), `validate_format_distribution`, `validate_dates_in_range`
- `app/agents/content/copy_batch_generator.py` — `output_schema=BatchCopyOutput`, `tools=[get_brand_vault_context]` (Pass 1: batch coherente)
- `app/agents/content/copy_generator.py` — `output_schema=CopyContent`, `tools=[get_brand_vault_context]` (Pass 2: retry single)
- `app/agents/base.py` — `resolve_runtime_settings`, `model_for`, `base_agent_kwargs` (kwargs requeridos sin default-None)
- `app/api/services/strategy_runner.py` — `create_agent_run_for_strategy`, `run_workflow_for_run`
- `app/schemas/{strategic_brief,content_piece,service_plan}.py`
- `app/schemas/service_plan.py:monthly_to_biweekly_format_mix` — reparto determinista mensual → quincenal
- `app/tools/brand_vault_tools.py:get_brand_vault_context`
- `app/validators/{brand_compliance,format_validator}.py`
- `app/core/constants.py:PLATFORM_LIMITS` + `MAX_RETRY_ATTEMPTS`
- `prompts/content/{context_analyst,ideator,calendarizer,copy_batch_generator,copy_generator}.md`
