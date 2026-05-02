# Arquitectura visual y configuración

Mapa operativo del sistema post-recorte Meta-only.

## 1. Vista de alto nivel

```mermaid
flowchart LR
    subgraph EXT[Fuentes externas]
        META[Meta Ads / IG / FB]
        NOT[Notion]
        ANT[Anthropic Claude]
    end

    subgraph CORE[Agno Marketing - FastAPI app]
        SCHED[APScheduler<br/>5 cron jobs]
        API[REST API<br/>10 endpoints]
        WF[Reporting Workflow<br/>4 etapas]
        CYC[Cycle Workflow<br/>Strategy Coordinator]
        DB[(SQLite + Alembic<br/>7 tablas)]
        VEC[(LanceDB<br/>Brand Vault)]
        LOG[/structlog stdout<br/>anomaly_alert events/]
    end

    SCHED --> WF
    SCHED --> CYC
    API --> WF
    API --> CYC

    WF -->|extract| META
    WF -->|alerts| LOG
    WF -->|LLM| ANT
    WF --> DB

    CYC -->|read/write| NOT
    CYC -->|LLM| ANT
    CYC --> VEC
    CYC --> DB
```

## 2. Capas internas

Regla dura: las capas no se saltan.

```
┌──────────────────────────────────────────────────────────────┐
│  api/        FastAPI routes (clients, triggers, metrics, hl) │
└─────┬────────────────────────────────────────────────────────┘
      ▼
┌──────────────────────────────────────────────────────────────┐
│  agents/     reporting/* + content/*  (LLM + orquestación)   │
└─────┬────────────────────────────────────────────────────────┘
      ▼
┌──────────────────────────────────────────────────────────────┐
│  tools/      brand_vault_tools, metrics_tools                │
└─────┬────────────────────────────────────────────────────────┘
      ▼
┌──────────────────────────────────────────────────────────────┐
│  services/   meta, notion                    (I/O externo)   │
│  validators/ naming, format, brand, anomaly (reglas duras)   │
│  knowledge/  brand_vault_parser, embeddings, indexer         │
│  db/         models, repositories, session                   │
└─────┬────────────────────────────────────────────────────────┘
      ▼
┌──────────────────────────────────────────────────────────────┐
│  schemas/    DTOs Pydantic compartidos entre capas           │
└──────────────────────────────────────────────────────────────┘
```

## 3. Pipeline de Reporting (Etapas 1-4)

```mermaid
flowchart TD
    Start([Cron / API trigger]) --> E1

    subgraph E1[Etapa 1 - Extracción]
        E1a[run_extraction] --> MetaC[MetaClient]
        MetaC --> Persist1[(platform_metrics)]
    end

    E1 --> E2

    subgraph E2[Etapa 2 - Anomalias]
        E2a[run_anomaly_pass] --> Rules{ANOMALY_RULES<br/>3 reglas}
        Rules -->|baseline 7 dias| Detect
        Detect --> Dedup{has_recent_open_alert<br/>ventana 6h}
        Dedup -->|nueva| LogOut[structlog event<br/>anomaly_alert]
        Dedup --> Persist2[(anomaly_alerts)]
    end

    E2 --> E3

    subgraph E3[Etapa 3 - Diagnosis + Creative Orders]
        E3a[run_diagnosis] -->|apply_rules| Phase61[Phase 6.1 matrix<br/>hook 30, hold 40,<br/>ctr+conv, saves shares]
        Phase61 --> LLM1[Claude opus-4-7<br/>diagnosis.md]
        LLM1 --> Diag[Diagnosis]
        Diag --> E3b[run_creative_orders]
        E3b --> LLM2[Claude opus-4-7<br/>creative_orders.md]
        LLM2 --> PostRules[_enforce_post_rules<br/>min 2, max 6, sort by priority]
        PostRules --> Persist3[(creative_orders)]
    end

    E3 --> E4

    subgraph E4[Etapa 4 - Monthly Report]
        E4a[run_monthly_report] --> LLM3[Claude opus-4-7<br/>monthly_report.md]
        LLM3 --> Validate{contiene los 6<br/>headers H2?}
        Validate -->|no, retry x2| LLM3
        Validate -->|si| MD[reports/&lcub;slug&rcub;/&lcub;YYYY-MM&rcub;.md]
        Validate -->|fallar 3x| MDR[..._requires_review.md]
    end

    E4 --> End([agent_runs.mark_finished])
```

## 4. Pipeline de Calendarización quincenal

```mermaid
flowchart TD
    Start([Cron dia 1 y 16 / API]) --> SC[run_strategy_coordinator]
    SC -->|crea ContentCycle status=draft| DB1[(content_cycles)]
    SC --> Vault[Cargar BrandRules<br/>brand_vaults/&lcub;slug&rcub;.md]
    SC --> Pending[list_pending creative_orders]

    SC --> GP[run_grid_planner<br/>LLM]
    GP -->|prompt: grid_planner.md| LLM1[Claude]
    LLM1 --> Skel[15-30 ContentPiece<br/>solo esqueleto]
    Skel --> ValidPil{validate_pillar_distribution<br/>+/- 10%}

    ValidPil --> Loop{Por cada pieza}

    Loop --> CG[run_copy_generator<br/>LLM]
    CG -->|prompt: copy_generator.md| LLM2[Claude]
    LLM2 --> Naming[build_naming<br/>YYYYMMDD_CLI_PILAR_FORMATO]
    Naming --> ValBrand[validate_brand_compliance]
    Naming --> ValFmt[validate_format]
    ValBrand & ValFmt --> Check{violaciones?}
    Check -->|si, retry x2| CG
    Check -->|no| OK[completed pieces]
    Check -->|persisten 2x| Manual[requires_manual_review]

    OK & Manual --> Out[CycleOutput]
    Out --> Mark[creative_orders.mark_applied<br/>todas las pending del ciclo]
    Mark --> AR[(agent_runs.mark_finished)]
```

## 5. Modelo de datos

```mermaid
erDiagram
    Client ||--o{ OKR : tiene
    Client ||--o{ PlatformMetric : produce
    Client ||--o{ CreativeOrder : recibe
    Client ||--o{ ContentCycle : agenda
    Client ||--o{ AnomalyAlert : alerta
    ContentCycle ||--o{ CreativeOrder : aplica
    AgentRun }o--|| Client : ejecutado-para

    Client {
        int id PK
        str slug UK
        str name
        json active_platforms
        json pillars
        bool is_active
    }
    OKR {
        int id PK
        int client_id FK
        str objective
        str key_result
        float current_value
        float target_value
        str unit
        bool is_active
    }
    PlatformMetric {
        int id PK
        int client_id FK
        str platform
        str entity_id
        str metric_name
        float metric_value
        date metric_date
    }
    CreativeOrder {
        int id PK
        int client_id FK
        int applied_in_cycle_id FK
        str title
        str description
        str priority
        str status
        date due_date
        datetime applied_at
    }
    ContentCycle {
        int id PK
        int client_id FK
        date cycle_start
        date cycle_end
        str status
    }
    AnomalyAlert {
        int id PK
        int client_id FK
        str metric_name
        float observed_value
        float baseline_value
        str severity
        datetime resolved_at
    }
    AgentRun {
        int id PK
        str agent_name
        int client_id FK
        str input_hash
        str output_hash
        int tokens_used
        float cost_usd
        str status
    }
```

## 6. Crons activos

| Job | Cron | Llama a | Output |
|---|---|---|---|
| `daily_extraction` | `04:00 *` | `run_extraction_job` por cliente activo | filas en `platform_metrics` |
| `hourly_anomaly_pass` | `:00 * * *` | `run_anomaly_job` | `anomaly_alerts` + evento `anomaly_alert` a structlog |
| `weekly_diagnosis` | `Mon 06:00` | `run_diagnosis_job` | `Diagnosis` + `CreativeOrders` |
| `monthly_report` | `1 08:00 * *` | `run_monthly_report_job` | MD en `reports/{slug}/` |
| `biweekly_cycle_generation` | `1,16 07:00 * *` | `run_cycle_generation_job` | `ContentCycle` + Pieces |

Todo se registra en `agent_runs` con `input_hash`, `output_hash`, `tokens_used`, `cost_usd`.

## 7. API REST

| Método | Path | Función |
|---|---|---|
| `GET` | `/health` | Liveness |
| `GET` | `/health/detailed` | Notion + DB + banner notifications=stdout |
| `GET` | `/api/clients/` | Lista clientes activos |
| `GET` | `/api/clients/{slug}` | Detalle |
| `POST` | `/api/clients/` | Alta |
| `POST` | `/api/triggers/extract/{slug}` | Manual: extracción |
| `POST` | `/api/triggers/anomaly/{slug}` | Manual: anomalías |
| `POST` | `/api/triggers/diagnose/{slug}` | Manual: diagnosis |
| `POST` | `/api/triggers/workflow/{slug}` | Manual: pipeline completo |
| `POST` | `/api/triggers/generate-cycle/{slug}` | Manual: grilla |
| `GET` | `/api/metrics/feedback-loop/{slug}` | % órdenes aplicadas en ≤15d |

## 8. Configuración requerida (.env)

### 8.1 Globales (siempre necesarias)

| Variable | Para qué | Cómo obtener |
|---|---|---|
| `ANTHROPIC_API_KEY` | Todos los agentes LLM | console.anthropic.com |
| `DATABASE_URL` | SQLAlchemy | default `sqlite:///./data/app.db` |
| `LANCEDB_PATH` | Brand Vault embeddings | default `./data/lancedb` |
| `LOG_LEVEL` | structlog | default `INFO` |

### 8.2 Notion (global, una vez)

| Variable | Notas |
|---|---|
| `NOTION_TOKEN` | Internal Integration token |
| `NOTION_DB_CLIENTS` | DB ID con clientes |
| `NOTION_DB_CONTENT_GRID` | DB de la grilla |
| `NOTION_DB_PAID_TRACKER` | DB de tracking paid |
| `NOTION_DB_FEEDBACK_LOG` | DB de feedback |
| `NOTION_DB_CREATIVE_ORDERS` | DB órdenes creativas |
| `NOTION_DB_TRENDS` | DB tendencias |
| `NOTION_DB_COMMERCIAL_DATES` | DB fechas comerciales |

> **Pregunta de simplificación:** ¿Cuántas de estas DB realmente se usan hoy en el código?

### 8.3 Por cada cliente (replicar bloque)

Convención: sufijo `_{SLUG_UPPER}`. Para `nike`:

```env
META_ACCESS_TOKEN_NIKE=
META_AD_ACCOUNT_ID_NIKE=act_
META_IG_ACCOUNT_ID_NIKE=
META_FB_PAGE_ID_NIKE=
```

4 variables × N clientes. **Posible simplificación:** mover credenciales
a la tabla `clients` en DB.

## 9. Prompts (LLM contracts)

Todos viven en `prompts/`, se cargan vía `app.core.prompts.load_prompt()` y se pasan como `instructions` al `Agent` Agno.

| Archivo | Tamaño | Agente | Output Pydantic |
|---|---|---|---|
| `reporting/diagnosis.md` | 29 líneas | DiagnosisAgent | `Diagnosis` |
| `reporting/creative_orders.md` | 25 líneas | CreativeOrdersAgent | `CreativeOrdersOutput` |
| `reporting/monthly_report.md` | 48 líneas | MonthlyReportAgent | `MonthlyReportOutput` |
| `content/grid_planner.md` | 27 líneas | GridPlanner | `GridPlannerOutput` (lista `ContentPiece`) |
| `content/copy_generator.md` | 18 líneas | CopyGenerator | `ContentPiece` |
| `content/strategy_coordinator.md` | 24 líneas | (procedural, no Agno) | — |

Patrón común en cada prompt:
1. Rol ("Eres un...")
2. Inputs que recibe
3. Output esperado
4. Reglas duras ("NUNCA inventes métricas...")
5. Schema de salida

> **Pregunta de simplificación:** El prompt `strategy_coordinator.md` describe lógica que está en código procedural. ¿Lo mantenemos como doc, lo borramos, o lo convertimos en Team Agno real?

## 10. Brand Vault

Markdown por cliente en `brand_vaults/{slug}.md`. Secciones H2 mapeadas:

| Sección H2 | Campos parseados | Uso |
|---|---|---|
| Identidad | nombre, categoría, tagline | retrieval |
| Voz y tono | personalidad, formalidad, pronombres, palabras clave | retrieval + copy |
| Buyer persona | nombre, edad, ocupación | retrieval |
| Pilares | distribución % | grid planner |
| OKRs | objetivos | retrieval |
| Reglas (BrandRules) | prohibited_words, competitors_not_mentioned, topics_avoided, allowed_hashtags, prohibited_hashtags | brand_compliance validator |

Indexado en LanceDB con embeddings hashing-trick 256d. **Otra superficie de simplificación:** los embeddings podrían reemplazarse por keyword search dado el tamaño pequeño de un Brand Vault.

## 11. Tools que reciben los agentes


| Tool | Quién la usa | Función |
|---|---|---|
| `get_brand_vault_context(client_slug, query, top_k)` | Diagnosis, CopyGenerator | retrieval del vault |
| `get_historical_baseline(client_slug, metric_name, days)` | Diagnosis | baseline 7d para context |

## 12. Validators puros (sin LLM)

| Módulo | Reglas |
|---|---|
| `naming_parser` | regex `^\d{8}_[A-Z0-9]+_[A-Z]+_[A-Z]+$` |
| `format_validator` | platform char limits, hashtag count, URL syntax |
| `brand_compliance` | prohibited words, competitors, topics_avoided, hashtags |
| `anomaly_detector` | 3 reglas: spike vs baseline 7d, drop DoD, drop vs baseline por entity |

## 13. Dependencias top-level

| Paquete | Uso |
|---|---|
| `agno[os]>=2.0` | Agent, Workflow, AgentOS |
| `anthropic` | Claude SDK |
| `fastapi`, `uvicorn` | API |
| `sqlalchemy>=2.0`, `alembic` | DB |
| `pydantic>=2`, `pydantic-settings` | DTOs y settings |
| `lancedb` | Vector store |
| `apscheduler` | Cron |
| `notion-client` | Notion SDK |
| `facebook-business` | Plataforma Meta |
| `httpx` | Cliente HTTP (Notion + Meta) |
| `structlog` | Logging JSON (sink de alertas) |
| `python-frontmatter`, `markdown-it-py` | Brand Vault parser |

---

## 14. Mapa para discusión de simplificaciones

Áreas candidatas a simplificar, en orden de impacto:

1. **Credenciales por cliente en `.env` dinámico** → mover a tabla `client_credentials` o JSON en `clients`.
2. **LanceDB + embeddings hashing-trick** para un Brand Vault de un solo MD por cliente. Posible: keyword search en memoria.
3. **7 Notion DBs** declaradas en `.env`. Auditar cuáles realmente se leen/escriben en código y borrar las muertas.
4. **`strategy_coordinator.md`** describe lógica que está en código procedural. Decidir: documentación, prompt vivo, o eliminar.
5. **`run_full_reporting_workflow`** vs los triggers individuales. Hay duplicación entre el cron `weekly_diagnosis` (que llama diagnosis+creative) y el workflow completo.
6. **Diagnosis + Creative Orders** podrían ser un único agente con 2 outputs si el costo de mantenerlos separados supera el beneficio.
7. **Validators de retry x2**: si en 2 intentos no resuelve, igual queda en `requires_manual_review`. ¿Vale la pena el segundo intento?
