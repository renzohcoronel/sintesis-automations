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
2. **Constants** (`app/core/constants.py`) — `PLATFORM_LIMITS` dict with `copy_max` + `hashtags_max` per platform (instagram 2200/30, facebook 63206/100, linkedin 3000/5, tiktok 2200/8, x 280/3, youtube 5000/15); `DEFAULT_MODEL = "claude-opus-4-7"`; `NAMING_CONVENTION_REGEX = r"^\d{8}_[A-Z0-9]+_[A-Z]+_[A-Z]+$"`.
3. **Type aliases** (`app/core/types.py`) — `Literal` types: `Platform`, `Pillar`, `ContentFormat`, `Severity`, `Priority`, `PieceStatus` (includes `borrador_ia`, `requiere_revision_manual`, etc.), `RunStatus`.
4. **Exceptions** (`app/core/exceptions.py`) — `AppError` base + `ConfigurationError`, `ExternalServiceError`, `ValidationError`, `AgentExecutionError`, `ClientNotFoundError`. Mapped to HTTP status codes in route handlers.
5. **Logging + prompts loader** — `setup_logging(level)` configures structlog → JSON to stdout (`app/core/logging.py:11`); `get_logger(name)` returns a bound logger; `load_prompt(relative_path, **vars)` reads markdown from `prompts/` and optionally formats placeholders (`app/core/prompts.py:10`).

## Public API

- `app.config.settings: Settings` (singleton instance).
- `app.core.constants.PLATFORM_LIMITS`, `DEFAULT_MODEL`, `NAMING_CONVENTION_REGEX`.
- `app.core.types`: `Platform`, `Pillar`, `ContentFormat`, `Severity`, `Priority`, `PieceStatus`, `RunStatus`.
- `app.core.exceptions`: `AppError`, `ConfigurationError`, `ExternalServiceError`, `ValidationError`, `AgentExecutionError`, `ClientNotFoundError`.
- `app.core.logging.setup_logging(level)`, `get_logger(name)`.
- `app.core.prompts.load_prompt(relative_path, **vars)`. Resolves to `<repo_root>/prompts/<relative_path>` (`app/core/prompts.py:7`).

## Dependencies

- **External**: `pydantic-settings`, `structlog`.
- **Internal**: none — `core` is the bottom layer.

## Quirks

_(none documented yet)_

## Sources

- `app/config.py:7-31` — `Settings` schema and env defaults
- `app/core/constants.py:13-20` — `PLATFORM_LIMITS` table
- `app/core/constants.py:24` — `NAMING_CONVENTION_REGEX`
- `app/core/types.py:7-20` — `Literal` aliases
- `app/core/exceptions.py:6-39` — exception hierarchy
- `app/core/logging.py:11-33` — structlog wiring
- `app/core/prompts.py:7-14` — prompt path resolution and templating
