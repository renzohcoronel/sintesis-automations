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

The `NotionDatabases.create_content_piece` helper exists and is typed end-to-end, but is **not yet wired into the Strategy Coordinator** — writing the grid to Notion as `borrador_ia` is the next concrete step in the implementation path.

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
  - `create_content_piece(client_relation_id, cycle_relation_id, title, publication_date, platform, pillar, content_format, copy, cta, hashtags, design_notes, status="borrador_ia")` — raises `RuntimeError` if `NOTION_DB_CONTENT_GRID` is not configured.
- `app.services.notion.parsers` — pure functions over Notion property dicts: `parse_title`, `parse_rich_text`, `parse_select`, `parse_multi_select`, `parse_checkbox`, `parse_relation_ids`, `parse_date`, `parse_number`, `parse_url`.

## Dependencies

- **Internal**: `app.config.settings` (`NOTION_TOKEN`, `NOTION_DB_CLIENTS`, `NOTION_DB_CONTENT_GRID`, `NOTION_DB_TRENDS`, `NOTION_DB_COMMERCIAL_DATES`), `app.core.exceptions.{ConfigurationError, ExternalServiceError}`, `app.core.logging`.
- **External**: `notion-client` (`Client`, `errors.APIResponseError`, `errors.HTTPResponseError`).

## Quirks

_(none documented yet)_

Notes (each unverified):
- `NotionClient._execute` uses a `threading.Semaphore` and `time.sleep` for backoff (`app/services/notion/client.py:11, 52`). It is a **sync** service; calling it from an `async` handler (e.g. `health/detailed`) blocks the event loop while the semaphore is held. _(observed — likely a real Quirk; promote on next ingest)_
- `NotionDatabases.create_content_piece` raises bare `RuntimeError` (`app/services/notion/databases.py:67`) instead of `ConfigurationError` from `app.core.exceptions`. _(inconsistency with rest of codebase — needs verification)_
- `_rich_text` truncates content to 2000 chars (`app/services/notion/databases.py:13`); pieces with longer copy will be silently cut when written to Notion. _(observed)_

## Sources

- `app/services/notion/client.py:25-27` — rate limit + retry constants
- `app/services/notion/client.py:39-57` — `_execute` retry/backoff loop
- `app/services/notion/client.py:59-83` — `query_database` paginates via `start_cursor`
- `app/services/notion/client.py:109-117` — `health_check` requires `NOTION_DB_CLIENTS`
- `app/services/notion/databases.py:51-88` — `create_content_piece` field mapping
- `app/services/notion/parsers.py:9-53` — property parsers
