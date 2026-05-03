---
type: component
name: db
path: app/db
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/core, components/schemas]
depended_by: [components/agents-content, components/api, components/jobs, components/scripts, components/web]
owners: []
tags: [sqlalchemy, sqlite, persistence, audit, alembic]
---

## Purpose

SQLAlchemy 2.0 (`Mapped[T]` style) persistence layer. Sync sessions only — async is reserved for HTTP services. **Doce tablas nuestras** + tablas Agno (`agno_sessions`, `agno_schema_versions`) en el mismo `data/app.db`. Migraciones Alembic (baseline `f2881dbef2fb` → `724f6c025ce0_add_content_pieces_and_agent_messages` → `d3f5fb03b595_add_brand_vault_edits` → `eedc7aa6b20f_add_prompts_and_prompt_versions` → `3fc0b6d7eb50_add_notion_sync_columns_to_content_pieces` → `8e1fb27c4a51_add_app_settings` → `8c0775c07771_add_brand_vaults_and_versions` → `a1b2c3d4e5f6_add_service_plans_and_drop_legacy_client_columns` → `b2c3d4e5f6a7_drop_legacy_tracing_tables`):

- `clients` — slug-keyed; FK `service_plan_id` (NOT NULL) hacia `service_plans`. **Slug is immutable post-creation** (atado a `brand_vaults/{slug}.md` y a la tabla LanceDB `brand_vault_<slug>`). Las columnas legacy `active_platforms` y `pillars` se removieron en `a1b2c3d4e5f6`: las plataformas + formatos viven ahora en el plan, y el concepto de "distribución estratégica por pilares" se reintroducirá como input por ciclo (`cycle_focus`, pendiente).
- `service_plans` — catálogo de contratos comerciales que dictan qué se publica (`a1b2c3d4e5f6`). PK `id`, slug único, columna `format_mix` (JSON `{platform: {format: monthly_count}}` — **declarado mensualmente**), `includes_copy` bool (controla si el flujo corre el Copy Generator), `is_active`, `created_at`. El workflow reparte `format_mix` en dos quincenas con `monthly_to_biweekly_format_mix(monthly_mix, cycle_start)` (1ra mitad ceil/2, 2da mitad floor/2 — la suma de ambas = total mensual). `pieces_per_month_of` y `platforms_of` son helpers derivados (no se persisten — evita drift).
- `okrs` — child of client; per-quarter active flag.
- `content_cycles` — generated grid metadata: window, status (`draft` by default), Notion page id, approved-at/by. Has `pieces` relationship.
- `content_pieces` — each piece in a cycle. Structural fields (`date`, `platform`, `pillar`, `format`, `theme`, `title`) and LLM-editable fields (`copy`, `cta`, `hashtags`, `design_notes`). Status + violations + HITL fields (`manual_override_reason`, `overridden_violations`, `validators_rules_hash` **populado desde Fase 2** vía `app/validators/rules_hash.py`). Notion sync metadata: `notion_page_id`, `notion_synced_at`. Indexed on `cycle_id`.
- `agent_runs` — handle público de cada ejecución del Workflow Agno: `agent_name` ("strategy_coordinator" por compat con queries de UI), `client_id`, `status` (`running|success|failed`), `started_at`, `finished_at`, `input_hash`, `output_hash`, `tokens_used`, `cost_usd`, `metadata_json` (con `MutableDict.as_mutable(JSON)`). El executor `load_context` persiste `cycle_id` y `model_snapshot` (`{service_plan_slug, includes_copy, resolved_at}`) dentro de `metadata_json`. **Nota**: el detalle granular del workflow (steps, mensajes por agente, métricas por step) lo persiste Agno en sus tablas `agno_sessions` / `agno_schema_versions` — no replicamos eso. Las tablas hand-rolled `run_steps` y `agent_messages` se removieron en `b2c3d4e5f6_drop_legacy_tracing_tables`.
- `brand_vault_edits` — auditoría de cada save desde el editor UI: `edited_at`, `edited_by` (NULL hasta auth), `content_hash`, `content_size_bytes`, `indexing_status` (`indexing|ready|failed`), `indexing_error`, `chunks_indexed`. El BackgroundTask del editor transiciona el status. **Esta tabla NO guarda el contenido — solo audita el reindex async.** El contenido vive en `brand_vaults`. Indexed on `client_id`.
- `brand_vaults` — **source-of-truth del Brand Vault** (Fase 2 — `8c0775c07771`). PK = `client_id` (FK a `clients`). Columnas: `content` (Text, markdown completo), `content_hash` (sha256), `version` (Integer, bump por `upsert`), `created_at`, `updated_at` (con `onupdate=func.now()`). `seed_brand_vaults_if_empty()` al lifespan importa los `brand_vaults/*.md` mapeándolos por `client.slug` si la tabla está vacía. Después del primer arranque los `.md` son ficción versionada — ver Quirk en [[components/knowledge]] (`sqlite-is-source-of-truth-md-is-versioned-fiction-brand-vault`).
- `brand_vault_versions` — historial append-only de cada `upsert` del Brand Vault. `client_id` (FK lógico, indexed), `version`, `content`, `content_hash`, `edited_at`, `edited_by` (NULL hasta auth). Espejo del par `prompts`/`prompt_versions`.
- `prompts` — source-of-truth de prompts (Fase 2 R7). PK = `name` (path relativo a `prompts/`, ej. `content/copy_generator.md`). Columnas: `content`, `version`, `created_at`, `updated_at` (con `onupdate=func.now()`). `seed_prompts_if_empty()` al lifespan importa los `.md` de disco si la tabla está vacía — después del primer arranque los `.md` son ficción versionada.
- `prompt_versions` — historial append-only de cada `upsert` de prompt. `name` (FK lógico, no constraint), `version`, `content`, `edited_at`, `edited_by` (NULL hasta auth). Indexed on `name`.
- `app_settings` — KV plano editable desde `/settings` (Fase 2 R1/R7). PK = `name` (varchar 100), `value` (Text, default `""`), `updated_at` (con `onupdate=func.now()`). Hoy contiene `anthropic_api_key` y `default_model`. **Sin tabla `_versions`**: la rotación de la key no necesita audit log; el modelo se audita en `agent_run.metadata_json["model_snapshot"]` por run. Empty-string como sentinel "explicit clear" se respeta para `anthropic_api_key` (NO cae al env), pero NO para `default_model` (sí cae al fallback) — ver Quirk en [[components/agents-content]].

Repositories under `app/db/repositories/` are pure DB layer — they **never** call external APIs (per CLAUDE.md layer rules).

## Public API

- `app.db.base.Base` — declarative base.
- `app.db.session.{engine, SessionLocal, get_db}` — sync engine + `sessionmaker`. SQLite-specific `connect_args={"check_same_thread": False}` when `DATABASE_URL` starts with `sqlite`.
- `app.db.models.{Client, OKR, ContentCycle, ContentPiece, AgentRun, BrandVault, BrandVaultEdit, BrandVaultVersion, Prompt, PromptVersion, AppSettings, ServicePlan}` — all loaded via `app/db/models/__init__.py` (load-bearing — see Quirks).
- `app.db.repositories.client_repo`: `get_by_slug(db, slug)`, `get_by_id(db, client_id)`, `list_active(db)`, `list_all(db)`, `create(db, ClientCreate)`, `update(db, client, *, name, notion_page_id, service_plan_id)` (slug es inmutable; ver Quirk), `set_active(db, client, *, is_active)`.
- `app.db.repositories.service_plan_repo`: `get_by_id(db, plan_id)`, `get_by_slug(db, slug)`, `list_all(db)`, `list_active(db)`, `create(db, ServicePlanCreate)`, `update(db, plan, *, name, format_mix, includes_copy, is_active)`, `count(db)`.
- `app.db.repositories.agent_run_repo`: `create(db, agent_name, input_hash, client_id=None, metadata=None)`, `mark_finished(db, run_id, output_hash=None, tokens_used=None, cost_usd=None)`, `mark_failed(db, run_id, error_message)`, `attach_cycle_id(db, run_id, cycle_id)` (popula `metadata_json["cycle_id"]` desde el `load_context` executor), `set_model_snapshot(db, run_id, snapshot)` (popula `metadata_json["model_snapshot"]` con `{service_plan_slug, includes_copy, resolved_at}`).
- `app.db.repositories.content_piece_repo`: `create(db, *, cycle_id, ..., status, violations, validators_rules_hash=None) -> ContentPiece`, `get_by_id(db, piece_id)`, `get_by_cycle(db, cycle_id)`, `approve_with_override(db, piece_id, *, reason, current_violations, validators_rules_hash=None)`, `update_fields_and_revalidate(db, piece_id, *, copy, cta, hashtags, design_notes, new_violations, new_status, validators_rules_hash=None)`.
- `app.db.repositories.brand_vault_edit_repo`: `create_pending(db, *, client_id, content_hash, content_size_bytes)`, `mark_ready(db, edit_id, *, chunks_indexed)`, `mark_failed(db, edit_id, *, error)`, `list_by_client(db, client_id, *, limit=20)`, `get_latest(db, client_id)`.
- `app.db.repositories.brand_vault_repo`: `get_by_client_id(db, client_id)`, `get_content(db, client_id) -> str | None`, `upsert(db, *, client_id, content, edited_by=None)` (incrementa `version` y crea row append-only en `brand_vault_versions`), `list_versions(db, client_id, *, limit=20)`, `count(db)`.
- `app.db.repositories.prompt_repo`: `get_by_name(db, name)`, `list_all(db)`, `upsert(db, *, name, content, edited_by=None)` (incrementa `version` y crea row en `prompt_versions`), `list_versions(db, name, *, limit=20)`, `count(db)`.
- `app.db.repositories.app_settings_repo`: `get(db, name) -> str | None` (envuelve `OperationalError` para tolerar tabla ausente — ver Quirk; devuelve `None` también con rollback), `get_all(db) -> dict[str, str]` (mismo wrap), `upsert(db, *, name, value) -> AppSettings` (persiste empty string si caller lo pide; sentinel "explicit clear" — ver Quirk en [[components/agents-content]]).

## Dependencies

- **Internal**: `app.config.settings.DATABASE_URL`, `app.schemas.client.ClientCreate` (used by `client_repo.create`), `app.schemas.service_plan.ServicePlanCreate` (used by `service_plan_repo.create`).
- **External**: `sqlalchemy` (Core + ORM), `alembic`.

## Quirks

### models-init-load-bearing-for-autogenerate

**Symptom:** A new model exists in `app/db/models/<name>.py` and inherits `Base`, but `uv run alembic revision --autogenerate -m "..."` produces an empty migration (no `op.create_table` for the new model).
**Root cause:** `migrations/env.py` does `from app.db import models  # noqa: F401` to populate `Base.metadata`. If the new model isn't re-exported in `app/db/models/__init__.py`, it's never imported during the autogenerate sweep and Alembic doesn't see it.
**Workaround:** Add the new class to the imports AND the `__all__` list in `app/db/models/__init__.py`. Re-run autogenerate.
**Prevention:** Treat `app/db/models/__init__.py` as load-bearing infrastructure. The file has a comment block explaining this. After autogenerate, eyeball the produced migration to confirm the expected tables/columns appear before running `upgrade head`.
**Source:** `app/db/models/__init__.py`, `migrations/env.py:12`, commit `4e35d16`.

### metadata-json-column-name

**Symptom:** `AgentRun` exposes its JSON column as `metadata_json`, not `metadata`.
**Root cause:** `metadata` is a reserved attribute on SQLAlchemy's declarative `Base` (it's the `MetaData` registry). Using `metadata` on a model would shadow it.
**Workaround:** Use `metadata_json` when reading/writing audit metadata. Same pattern applies to any future model that wants a dict column.
**Prevention:** Don't rename it back. The collision is silent at import time and only blows up at table-mapping time.
**Source:** `app/db/models/agent_run.py`.

### naive-utcnow-deprecated

**Symptom:** `agent_run_repo.mark_finished` / `mark_failed` use `datetime.utcnow()`, which is deprecated in Python ≥ 3.12.
**Root cause:** Pre-existing code; not yet migrated to `datetime.now(timezone.utc)`.
**Workaround:** Aware-vs-naive doesn't matter today because the column is stored without timezone. Comparisons in the same codebase work.
**Prevention:** When migrating to Python 3.12+, change to `datetime.now(timezone.utc)` and verify alembic-generated columns use `DateTime(timezone=True)` if you want true tz-awareness. _(observation — needs verification when 3.12 lands)_
**Source:** `app/db/repositories/agent_run_repo.py`.

### mutable-dict-for-json-columns

**Symptom:** Mutar in-place una columna JSON (`run.metadata_json["cycle_id"] = 42`) y `commit()` aparenta funcionar pero el siguiente `SELECT` devuelve el valor anterior. No hay error, no hay warning — el `UPDATE` simplemente no se emite.
**Root cause:** SQLAlchemy 2.0 detecta cambios comparando **identidad** del atributo, no contenido. Las mutaciones in-place sobre dicts/lists JSON no cambian la identidad del objeto; el `UnitOfWork` no marca la instance como dirty.
**Workaround:** Para las columnas que ya están desplegadas (no usan `MutableDict`), reasignar el dict completo: `run.metadata_json = {**run.metadata_json, "k": v}` — fuerza nueva identidad. O llamar `flag_modified(run, "metadata_json")` antes del commit.
**Prevention:** Declarar la columna con `mapped_column(MutableDict.as_mutable(JSON), default=dict)` (o `MutableList.as_mutable(JSON)` para listas). Aplicado en Fase 2 a `agent_run.metadata_json`. Patrón completo documentado en `docs/solutions/best-practices/sqlalchemy-mutabledict-json-columns-2026-05-02.md`. Considerar aplicarlo proactivamente a cualquier nueva columna JSON tipo dict/list.
**Source:** `app/db/models/agent_run.py`, working-tree fix de Fase 2 (sin commit), `docs/solutions/best-practices/sqlalchemy-mutabledict-json-columns-2026-05-02.md`.

### app-settings-repo-tolerates-missing-table

**Symptom:** Después de pull con la migración `8e1fb27c4a51` sin haber corrido `alembic upgrade head`, cualquier endpoint que llame a `resolve_runtime_settings` (todos los flows del coordinator y el dashboard handler) crashea con `OperationalError: no such table: app_settings`. La app no llega a servir la home.
**Root cause:** El bootstrap path debe permitir levantar la app antes de aplicar migraciones nuevas (mismo principio que el `lifespan-hooks-tolerate-missing-tables` de [[components/api]] para `prompts`). Sin tolerancia, cada nueva tabla rompe el flujo "pull → uvicorn → ver UI".
**Workaround:** `app_settings_repo.get` y `get_all` envuelven `OperationalError` en try/except, hacen `db.rollback()` (porque SQLAlchemy invalida la session si la query falla mid-transaction), loggean `app_settings_table_missing` y devuelven `None`/`{}`. El caller (`resolve_runtime_settings`, `_build_context` de `/settings`, `dashboard.py`) cae al fallback de env como si el row no existiera. Correr `uv run alembic upgrade head` y reiniciar.
**Prevention:** Cualquier nuevo repo que se invoque desde el lifespan o desde un endpoint que se hitee al startup debe seguir el mismo patrón: `try/except OperationalError + rollback + None/empty default`. **`upsert` no necesita el wrap** — fallaría loud al primer write, que es lo correcto (no se debe persistir en una tabla que no existe).
**Source:** `app/db/repositories/app_settings_repo.py:{get,get_all}`, `migrations/versions/8e1fb27c4a51_add_app_settings.py`.

### client-slug-immutable-post-creation

**Symptom:** Cambiar `client.slug` después de crear el cliente parece inocuo pero rompe (a) la indexación LanceDB (la tabla vieja `brand_vault_<old_slug>` queda huérfana, las queries van a una tabla inexistente), (b) la validación de naming en `validate_format` (compara `parsed.client_token` contra `slug.upper()`), (c) el path de disco del Brand Vault (`brand_vaults/{slug}.md`).
**Root cause:** El slug se usa como identificador físico en múltiples sistemas externos al row del cliente: filesystem (`brand_vaults/`), LanceDB (`brand_vault_<slug>`), validators (naming token). No hay rename en cascada.
**Workaround:** Si hay que renombrar, hacerlo en SQL + renombrar el archivo en disco + `index_brand_vault` con el nuevo slug + verificar que `validate_format` no rompe. Mejor: nunca renombrar; crear cliente nuevo y desactivar el viejo.
**Prevention:** El form de edit en `/clients/{slug}/edit` muestra el campo `readonly` con un `<small>` explicando que es inmutable. `ClientUpdate` schema no expone `slug`. Para cambios futuros: mantener el slug como inmutable en la API.
**Source:** `app/api/routes/ui/clients.py:edit_client_form`, `app/templates/clients/form.html`, `app/schemas/client.py:ClientUpdate`, `app/knowledge/vault_indexer.py:_table_name`.

## Sources

- `app/db/session.py` — engine + `sessionmaker` config
- `app/db/models/__init__.py` — load-bearing imports + `__all__`
- `app/db/models/client.py` — `Client` table + relationships (`service_plan`, `okrs`, `cycles`, `runs`)
- `app/db/models/service_plan.py` — `ServicePlan` table (catálogo de contratos comerciales)
- `app/db/models/okr.py` — `OKR` schema
- `app/db/models/content_cycle.py` — `ContentCycle` schema, default `status="draft"`, has `pieces` relationship
- `app/db/models/content_piece.py` — `ContentPiece` schema; `validators_rules_hash` populado desde Fase 2; `notion_page_id`/`notion_synced_at` (sync manual)
- `app/db/models/agent_run.py` — `AgentRun` schema; `metadata_json` con `MutableDict.as_mutable(JSON)` desde Fase 2; ahora aloja `cycle_id` y `model_snapshot`
- `app/db/models/brand_vault_edit.py` — auditoría de saves del Brand Vault editor (Fase 2)
- `app/db/models/brand_vault.py` — `BrandVault` (PK = `client_id`) + `BrandVaultVersion` append-only (Fase 2 — source-of-truth del Brand Vault)
- `app/db/models/prompt.py` — `Prompt` (PK = `name`) + `PromptVersion` append-only (Fase 2)
- `app/db/models/app_settings.py` — KV plano (Fase 2): `name` PK + `value` text + `updated_at`
- `app/db/repositories/client_repo.py` — client CRUD + `update`, `set_active`, `list_all`
- `app/db/repositories/agent_run_repo.py` — run lifecycle helpers + `attach_cycle_id` + `set_model_snapshot`
- `app/db/repositories/content_piece_repo.py` — piece CRUD + HITL helpers + `validators_rules_hash` parameter
- `app/db/repositories/brand_vault_edit_repo.py` — Brand Vault audit log
- `app/db/repositories/brand_vault_repo.py` — Brand Vault source-of-truth (DB-backed) + version history
- `app/db/repositories/prompt_repo.py` — Prompt source-of-truth (DB-backed) + version history
- `app/db/repositories/app_settings_repo.py` — KV `get`/`get_all` (con `OperationalError` wrap) + `upsert`
- `migrations/versions/f2881dbef2fb_initial_schema.py` — baseline migration
- `migrations/versions/724f6c025ce0_add_content_pieces_and_agent_messages.py` — Fase 1 migration
- `migrations/versions/d3f5fb03b595_add_brand_vault_edits.py` — Fase 2 migration
- `migrations/versions/eedc7aa6b20f_add_prompts_and_prompt_versions.py` — Fase 2 migration
- `migrations/versions/3fc0b6d7eb50_add_notion_sync_columns_to_content_pieces.py` — Fase 2 migration
- `migrations/versions/8e1fb27c4a51_add_app_settings.py` — Fase 2 migration (`app_settings` KV)
- `migrations/versions/8c0775c07771_add_brand_vaults_and_versions.py` — Fase 2 migration (Brand Vault como source-of-truth en SQLite)
- `migrations/versions/a1b2c3d4e5f6_add_service_plans_and_drop_legacy_client_columns.py` — introduce `service_plans` y dropea `clients.active_platforms` + `clients.pillars`
