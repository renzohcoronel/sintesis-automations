# 04 - Estructura del Proyecto

Organización modular FastAPI-way. Cada módulo tiene una responsabilidad única.

## Árbol del Proyecto

```
agno-marketing/
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── alembic.ini                          # Migrations
├── data/                                # SQLite + LanceDB (gitignored)
│   ├── app.db
│   └── lancedb/
├── brand_vaults/                        # Markdown files por cliente
│   ├── nike.md
│   └── adidas.md
├── reports/                             # Output del workflow de reportes
│   └── nike/
│       └── 2026-04.md
├── migrations/                          # Alembic
│   └── versions/
├── prompts/                             # Prompts versionables como Markdown
│   ├── reporting/
│   │   ├── diagnosis.md
│   │   ├── creative_orders.md
│   │   └── monthly_report.md
│   └── content/
│       ├── strategy_coordinator.md
│       ├── grid_planner.md
│       └── copy_generator.md
└── app/
    ├── __init__.py
    ├── main.py                          # AgentOS bootstrap + FastAPI app
    ├── config.py                        # Settings con pydantic-settings
    │
    ├── core/                            # Núcleo compartido
    │   ├── __init__.py
    │   ├── constants.py                 # Límites de plataformas, etc.
    │   ├── logging.py                   # Setup de logging
    │   ├── exceptions.py                # Excepciones custom
    │   └── types.py                     # Type aliases
    │
    ├── db/                              # Persistencia local
    │   ├── __init__.py
    │   ├── base.py                      # Base declarative
    │   ├── session.py                   # SessionLocal, get_db
    │   ├── models/                      # SQLAlchemy models
    │   │   ├── __init__.py
    │   │   ├── client.py
    │   │   ├── okr.py
    │   │   ├── platform_metric.py
    │   │   ├── creative_order.py
    │   │   ├── content_cycle.py
    │   │   ├── agent_run.py
    │   │   └── anomaly_alert.py
    │   └── repositories/                # Query layer (data access)
    │       ├── __init__.py
    │       ├── client_repo.py
    │       ├── metric_repo.py
    │       ├── creative_order_repo.py
    │       └── agent_run_repo.py
    │
    ├── schemas/                         # Pydantic DTOs
    │   ├── __init__.py
    │   ├── diagnosis.py
    │   ├── creative_order.py
    │   ├── content_piece.py
    │   ├── validation.py
    │   └── client.py
    │
    ├── services/                        # Clientes de APIs externas
    │   ├── __init__.py
    │   ├── notion/
    │   │   ├── __init__.py
    │   │   ├── client.py                # NotionClient (wrapper)
    │   │   ├── databases.py             # Operaciones por DB
    │   │   └── parsers.py               # Notion blocks → Pydantic
    │   └── meta/
    │       ├── __init__.py
    │       ├── client.py
    │       ├── insights.py              # Instagram + Facebook insights
    │       ├── ads.py                   # Meta Ads
    │       └── metrics_calculator.py    # Hook Rate, Hold Rate
    │
    ├── knowledge/                       # Brand Vaults + LanceDB
    │   ├── __init__.py
    │   ├── brand_vault_parser.py        # Markdown → estructurado
    │   ├── vault_indexer.py             # Indexa a LanceDB
    │   └── retriever.py                 # Query semántica
    │
    ├── validators/                      # REGLAS DURAS (sin LLM)
    │   ├── __init__.py
    │   ├── brand_compliance.py
    │   ├── format_validator.py
    │   ├── naming_parser.py
    │   └── anomaly_detector.py
    │
    ├── agents/                          # Definición de agentes Agno
    │   ├── __init__.py
    │   ├── base.py                      # Factory base con config común
    │   ├── reporting/
    │   │   ├── __init__.py
    │   │   ├── workflow.py              # Workflow Agno completo
    │   │   ├── extraction_step.py
    │   │   ├── diagnosis_agent.py
    │   │   ├── creative_orders_agent.py
    │   │   ├── monthly_report_agent.py
    │   │   └── anomaly_step.py
    │   └── content/
    │       ├── __init__.py
    │       ├── team.py                  # Team Agno completo
    │       ├── strategy_coordinator.py
    │       ├── grid_planner.py
    │       ├── copy_generator.py
    │       ├── brand_compliance_agent.py
    │       └── format_validator_agent.py
    │
    ├── tools/                           # Tools custom para agentes
    │   ├── __init__.py
    │   ├── notion_tools.py              # Tools que llaman a services/notion
    │   ├── metrics_tools.py             # Tools que consultan platform_metrics
    │   └── brand_vault_tools.py         # Tools que consultan vector store
    │
    ├── jobs/                            # Tareas programadas
    │   ├── __init__.py
    │   ├── scheduler.py                 # APScheduler bootstrap
    │   ├── extraction_job.py            # Daily 4 AM
    │   ├── diagnosis_job.py             # Monday 6 AM
    │   ├── monthly_report_job.py        # Day 1 of month
    │   ├── anomaly_job.py               # Hourly
    │   └── cycle_generation_job.py      # Quincenal
    │
    └── api/                             # Endpoints FastAPI custom
        ├── __init__.py
        ├── deps.py                      # Dependencies (get_db, get_current_user)
        └── routes/
            ├── __init__.py
            ├── clients.py               # CRUD básico de clientes
            ├── triggers.py              # Disparar agentes manualmente
            └── health.py
```

## Convenciones de Código

### Imports

Orden (PEP 8 + isort):
1. Standard library.
2. Third-party.
3. Local: `from app.config import ...`

Nunca imports relativos (`from ..config`). Siempre absolutos desde `app`.

### Nombres

- Snake case para módulos, funciones, variables.
- PascalCase para clases.
- SCREAMING_SNAKE para constantes.
- Sufijos consistentes: `_repo` para repositorios, `_service` cuando hay lógica de negocio compleja, `_client` para wrappers de APIs externas.

### Tipado

- Type hints obligatorios en funciones públicas y métodos.
- `mypy --strict` debe pasar (configurado en `pyproject.toml`).
- Usar `Mapped[T]` en SQLAlchemy 2.0 style.
- Pydantic v2 (`BaseModel`, `Field`, `field_validator`).

### Async vs Sync

- Servicios HTTP: async (`httpx.AsyncClient`).
- DB: sync para el prototipo (SQLAlchemy session común). Async session si después se migra a Postgres con asyncpg.
- Agno agents: respetar la API de Agno (mezclar según convenga, Agno soporta ambos).

### Errores

- Excepciones custom en `app/core/exceptions.py`:
  - `ConfigurationError`
  - `ExternalServiceError(service: str)`
  - `ValidationError`
  - `AgentExecutionError(agent_name: str)`
  - `ClientNotFoundError(client_slug: str)`
- Las APIs FastAPI mapean estas a status codes apropiados en un middleware.

### Logging

- Structured logging (JSON) con `structlog`.
- Cada agent_run loguea: `agent_name`, `client_slug`, `run_id`, `event`.
- Nivel default: INFO. Configurable por `LOG_LEVEL` en `.env`.
- NUNCA loguear credenciales o tokens completos. Si necesitás loguear un token para debug, hacer `token[:8] + "..."`.

## Configuración (`app/config.py`)

```python
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="allow",  # para permitir vars dinámicas tipo META_*_NIKE
    )

    # App
    APP_ENV: str = "development"
    DATABASE_URL: str = "sqlite:///./data/app.db"
    LOG_LEVEL: str = "INFO"

    # Anthropic
    ANTHROPIC_API_KEY: str

    # Notion
    NOTION_TOKEN: str
    NOTION_DB_CLIENTS: str
    NOTION_DB_CONTENT_GRID: str
    NOTION_DB_PAID_TRACKER: str
    NOTION_DB_FEEDBACK_LOG: str
    NOTION_DB_CREATIVE_ORDERS: str
    NOTION_DB_TRENDS: str
    NOTION_DB_COMMERCIAL_DATES: str

    # LanceDB
    LANCEDB_PATH: str = "./data/lancedb"

    def client_meta_token(self, client_slug: str) -> str:
        key = f"META_ACCESS_TOKEN_{client_slug.upper()}"
        return self._get_dynamic(key)

    def _get_dynamic(self, key: str) -> str:
        import os
        val = os.getenv(key)
        if not val:
            raise ConfigurationError(f"Missing env var: {key}")
        return val


settings = Settings()
```

## Bootstrap (`app/main.py`)

```python
from agno.os import AgentOS
from agno.db.sqlite import SqliteDb
from app.agents.reporting.workflow import build_reporting_workflow
from app.agents.content.team import build_content_team
from app.jobs.scheduler import setup_scheduler
from app.config import settings

db = SqliteDb(db_file=settings.DATABASE_URL.replace("sqlite:///", ""))

reporting_workflow = build_reporting_workflow(db)
content_team = build_content_team(db)

agent_os = AgentOS(
    description="Marketing Agency Multi-Agent System",
    workflows=[reporting_workflow],
    teams=[content_team],
    db=db,
    tracing=True,
)

app = agent_os.get_app()

# Schedulers
setup_scheduler(reporting_workflow, content_team)

# Routers custom
from app.api.routes import clients, triggers, health
app.include_router(health.router)
app.include_router(clients.router, prefix="/api/clients", tags=["clients"])
app.include_router(triggers.router, prefix="/api/triggers", tags=["triggers"])
```

## Dependencias (`pyproject.toml`)

```toml
[project]
name = "agno-marketing"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "agno[os]>=2.0",
    "anthropic>=0.40",
    "fastapi>=0.110",
    "uvicorn[standard]>=0.27",
    "pydantic>=2.6",
    "pydantic-settings>=2.2",
    "sqlalchemy>=2.0",
    "alembic>=1.13",
    "lancedb>=0.10",
    "httpx>=0.27",
    "structlog>=24.1",
    "apscheduler>=3.10",
    "python-dotenv>=1.0",
    "notion-client>=2.2",
    "facebook-business>=20.0",
    "python-frontmatter>=1.1",
    "markdown-it-py>=3.0",
]

[project.optional-dependencies]
dev = [
    "mypy>=1.9",
    "ruff>=0.3",
]

[tool.ruff]
line-length = 100
target-version = "py311"
select = ["E", "F", "I", "N", "W", "UP", "B", "SIM"]

[tool.mypy]
strict = true
python_version = "3.11"
```

## Reglas de Capas (Important)

Las capas se respetan estrictamente. Nadie salta capas:

```
api/  →  agents/  →  tools/  →  services/ + validators/ + db/repositories/
                              ↓
                              schemas/ (DTOs entre capas)
```

- Los **agentes** NUNCA llaman directo a `httpx` o a APIs externas. Usan **tools** que envuelven **services**.
- Los **services** NUNCA llaman a la DB. Solo hablan con APIs externas.
- Los **repositories** NUNCA llaman a APIs externas. Solo a la DB.
- Los **validators** son funciones puras: input Pydantic → output Pydantic. No tocan DB ni APIs.
- Las **routes** de FastAPI NUNCA tienen lógica de negocio. Llaman a un agente o a un service.
