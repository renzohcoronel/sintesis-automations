---
type: component
name: core
path: app/core
confidence: inferred
last_verified: 2026-05-02
depends_on: []
depended_by: [components/agents-content, components/api, components/db, components/jobs, components/knowledge, components/schemas, components/services-notion, components/tools, components/validators]
owners: []
tags: [config, logging, types, constants]
---

## Purpose

Cross-cutting primitives used by every other module. Five concerns:

1. **Settings** (`app/config.py`) — `pydantic-settings` reading `.env`. Holds `ANTHROPIC_API_KEY`, `NOTION_TOKEN`, four `NOTION_DB_*` IDs, `DATABASE_URL` (default `sqlite:///./data/app.db`), `LANCEDB_PATH`, `LOG_LEVEL`, `APP_ENV`. `extra="allow"` so unknown env vars don't blow up.
2. **Constants** (`app/core/constants.py`) — `PLATFORM_LIMITS` dict with `copy_max` + `hashtags_max` per platform (instagram 2200/30, facebook 63206/100, linkedin 3000/5, tiktok 2200/8, x 280/3, youtube 5000/15); `DEFAULT_MODEL = "claude-opus-4-7"`; `SUPPORTED_MODELS: list[str]` (3 IDs hardcoded — opus 4.7, sonnet 4.6, haiku 4.5; consumido por el dropdown de `/settings`; mantener alineado con los IDs reales de Anthropic — Agno los pasa tal cual al SDK); `NAMING_CONVENTION_REGEX = r"^\d{8}_[A-Z0-9]+_[A-Z]+_[A-Z]+$"`.
3. **Type aliases** (`app/core/types.py`) — `Literal` types: `Platform`, `Pillar`, `ContentFormat`, `Severity`, `Priority`, `PieceStatus` (includes `borrador_ia`, `requiere_revision_manual`, etc.), `RunStatus`.
4. **Exceptions** (`app/core/exceptions.py`) — `AppError` base + `ConfigurationError`, `ExternalServiceError`, `ValidationError`, `AgentExecutionError`, `ClientNotFoundError`. Mapped to HTTP status codes in route handlers.
5. **Logging + prompts loader** — `setup_logging(level)` configures structlog → JSON to stdout (`app/core/logging.py:11`); `get_logger(name)` returns a bound logger; `load_prompt(relative_path, **vars)` lee de la tabla `prompts` en SQLite (source-of-truth desde Fase 2) abriendo una `SessionLocal()` por call, con fallback al `.md` de disco si la row no existe (`app/core/prompts.py`). `seed_prompts_if_empty()` corre al lifespan e importa los `.md` si la tabla está vacía. Ver [[components/prompts]] para el contrato completo y la quirk del drift `.md` ↔ DB.

## Public API

- `app.config.settings: Settings` (singleton instance).
- `app.core.constants.PLATFORM_LIMITS`, `DEFAULT_MODEL`, `SUPPORTED_MODELS`, `NAMING_CONVENTION_REGEX`.
- `app.core.types`: `Platform`, `Pillar`, `ContentFormat`, `Severity`, `Priority`, `PieceStatus`, `RunStatus`.
- `app.core.exceptions`: `AppError`, `ConfigurationError`, `ExternalServiceError`, `ValidationError`, `AgentExecutionError`, `ClientNotFoundError`.
- `app.core.logging.setup_logging(level)`, `get_logger(name)`.
- `app.core.prompts.load_prompt(relative_path, **vars)`. Lee de la tabla `prompts` (PK = `relative_path`); fallback a `<repo_root>/prompts/<relative_path>` si la row no existe.
- `app.core.prompts.seed_prompts_if_empty() -> int`. Bootstrap de la tabla `prompts` desde disco al lifespan startup. Devuelve cantidad importada (0 si ya hay data).

## Dependencies

- **External**: `pydantic-settings`, `structlog`.
- **Internal**: none — `core` is the bottom layer.

## Quirks

_(none documented yet)_

## Sources

- `app/config.py:7-31` — `Settings` schema and env defaults
- `app/core/constants.py` — `PLATFORM_LIMITS`, `DEFAULT_MODEL`, `SUPPORTED_MODELS`, `NAMING_CONVENTION_REGEX`
- `app/core/types.py:7-20` — `Literal` aliases
- `app/core/exceptions.py:6-39` — exception hierarchy
- `app/core/logging.py:11-33` — structlog wiring
- `app/core/prompts.py` — DB-backed `load_prompt` con fallback a disk + `seed_prompts_if_empty` para el lifespan
