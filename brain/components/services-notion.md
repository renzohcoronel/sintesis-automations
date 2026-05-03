---
type: component
name: services-notion
path: app/services/notion
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/core]
depended_by: [components/api]
owners: []
tags: [notion, http-service, rate-limit, external-api]
---

## Purpose

The only external service today. Wraps `notion-client` (sync SDK) behind a process-shared semaphore for rate-limiting and a 5-attempt exponential backoff on 429s. Exposes typed helpers per Notion DB used in the project: Clients, Content Grid, Trends, Commercial Dates.

Design intent (from CLAUDE.md): `services/` never touches the DB; agents never call `httpx`/SDKs directly — they go through `tools/`. This module is the implementation of the second half of that contract.

**Sync a Notion DB Grilla está cableado desde Fase 2 pero NO en el coordinator** — el sync es **manual desde la UI** (botones por pieza y por cycle en `/pieces/{id}` y `/clients/{slug}/cycles/{id}`). El servicio que orquesta el sync vive en `app/api/services/notion_sync.py` (capa API, no este módulo). Este módulo expone los helpers low-level: `create_content_piece` y `update_content_piece`.

## Public API

- `app.services.notion.client.NotionClient(token=None)`:
  - `query_database(database_id, filter_=None, page_size=100)` — paginates `databases.query` until `has_more` is false.
  - `create_page(parent, properties, children=None)`.
  - `update_page(page_id, properties)`.
  - `retrieve_database(database_id)`.
  - `health_check() -> {"ok": bool, "service": "notion", "error"?: str}`. Verifies token + that `NOTION_DB_CLIENTS` is retrievable.
  - Rate limit: module-level `_RATE_LIMIT = Semaphore(3)`; backoff: `_BASE_BACKOFF_SECONDS * 2**attempt`, up to `_MAX_RETRIES = 5`.
- `app.services.notion.databases.NotionDatabases(client=None)`:
  - `list_active_clients()` — filters by `Active` checkbox.
  - `list_weekly_trends()`.
  - `list_commercial_dates(client_relation_id)`.
  - `create_content_piece(client_relation_id, cycle_relation_id, title, publication_date, platform, pillar, content_format, copy, cta, hashtags, design_notes, status="borrador_ia")` — raises `RuntimeError` if `NOTION_DB_CONTENT_GRID` is not configured. **Desde Fase 2**: `client_relation_id` y `cycle_relation_id` son `str | None` — si vienen vacíos/None la propiedad correspondiente se omite del payload (Notion crea la página sin esa relation).
  - `update_content_piece(page_id, *, ...)` — actualiza una page existente con el mismo set de propiedades. **Agregada en Fase 2** para soportar re-sync desde UI tras edits/overrides.
  - Helper privado `_piece_properties(...)` reusado por `create_content_piece` y `update_content_piece` para construir el dict de propiedades.
- `app.services.notion.parsers` — pure functions over Notion property dicts: `parse_title`, `parse_rich_text`, `parse_select`, `parse_multi_select`, `parse_checkbox`, `parse_relation_ids`, `parse_date`, `parse_number`, `parse_url`.

## Dependencies

- **Internal**: `app.config.settings` (`NOTION_TOKEN`, `NOTION_DB_CLIENTS`, `NOTION_DB_CONTENT_GRID`, `NOTION_DB_TRENDS`, `NOTION_DB_COMMERCIAL_DATES`), `app.core.exceptions.{ConfigurationError, ExternalServiceError}`, `app.core.logging`.
- **External**: `notion-client` (`Client`, `errors.APIResponseError`, `errors.HTTPResponseError`).

## Quirks

### notion-enum-requires-manual-coordination

**Symptom:** Sincronizar una pieza con `status="aprobado_con_override"` (o cualquier valor de `PieceStatus` no presente en el ENUM de Notion) falla con un error del SDK del estilo `validation_error: <option> is not a valid option for property Status`. El sync queda visible en la UI con el error textual del SDK pero sin éxito.
**Root cause:** Notion DB Grilla tiene la propiedad `Status` configurada como `select`, y el ENUM de opciones se define en la UI de Notion — no se auto-crea. Cuando el código local agrega un valor nuevo al `Literal` `PieceStatus` (ej. `aprobado_con_override`), Notion lo rechaza hasta que un humano lo agregue manualmente al ENUM en la UI de Notion.
**Workaround:** El operador agrega la opción nueva al ENUM `Status` en la Notion DB Grilla antes de sincronizar piezas con ese estado. Mientras tanto, las piezas con override se quedan en SQLite y la UI muestra el error de sync claramente.
**Prevention:** Cualquier valor nuevo agregado a `PieceStatus` en `app/core/types.py` requiere coordinación con el dueño de la Notion DB. Documentado en el session de Fase 2 como pending operacional. Si el flow se moviera a creación programática del ENUM (Notion API soporta crear `select` options), agregar un health-check que verifique paridad de ENUMs al startup.
**Source:** `app/services/notion/databases.py:_select`, `app/api/services/notion_sync.py`.

Notes (each unverified):
- `NotionClient._execute` uses a `threading.Semaphore` and `time.sleep` for backoff (`app/services/notion/client.py:11, 52`). It is a **sync** service; calling it from an `async` handler (e.g. `health/detailed`) blocks the event loop while the semaphore is held. _(observed — likely a real Quirk; promote on next ingest)_
- `NotionDatabases.create_content_piece` raises bare `RuntimeError` (`app/services/notion/databases.py:67`) instead of `ConfigurationError` from `app.core.exceptions`. _(inconsistency with rest of codebase — needs verification)_
- `_rich_text` truncates content to 2000 chars (`app/services/notion/databases.py:13`); pieces with longer copy will be silently cut when written to Notion. _(observed)_

## Sources

- `app/services/notion/client.py:25-27` — rate limit + retry constants
- `app/services/notion/client.py:39-57` — `_execute` retry/backoff loop
- `app/services/notion/client.py:59-83` — `query_database` paginates via `start_cursor`
- `app/services/notion/client.py:109-117` — `health_check` requires `NOTION_DB_CLIENTS`
- `app/services/notion/databases.py` — `_piece_properties` helper, `create_content_piece` y `update_content_piece` (Fase 2)
- `app/services/notion/parsers.py:9-53` — property parsers
- Servicio de orquestación del sync MANUAL (capa API): `app/api/services/notion_sync.py` — sync_piece, sync_cycle, manejo de errores agregado
