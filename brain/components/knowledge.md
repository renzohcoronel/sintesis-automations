---
type: component
name: knowledge
path: app/knowledge
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/core]
depended_by: [components/agents-content, components/tools, components/scripts]
owners: []
tags: [brand-vault, lancedb, embeddings, retrieval]
---

## Purpose

Per-client Brand Vault pipeline: contenido en SQLite (source-of-truth) → parse Markdown → extract structured rules + narrative chunks → index narrative chunks into LanceDB → expose semantic retrieval.

**El contenido del Brand Vault vive en la tabla `brand_vaults` en SQLite** (PK = `client_id`, columnas `content`, `content_hash`, `version`, `created_at`, `updated_at`). La tabla append-only `brand_vault_versions` guarda el historial de cada `upsert`. Los `.md` en `brand_vaults/` son **ficción versionada** post-seed (mismo patrón que prompts en F2.R7) — se usan solo en el seed inicial y para `git diff` legible.

Two artifacts come out of parsing:
- **`BrandRules`** (dataclass) — hard rules consumed by Brand Compliance: `prohibited_words`, `competitors_not_mentioned`, `topics_avoided`, `allowed_hashtags`, `prohibited_hashtags`, `formality_level`. Used directly by deterministic Python validators, **not** by LLMs.
- **Narrative sections** — `identity`, `voice_tone`, `user_persona`, `pillars`, `okrs` chunked (≤ 1200 chars per chunk, paragraph-aligned) and embedded into a per-client LanceDB table named `brand_vault_<slug>` (slugs are lowercased, `-` → `_`). _Nota:_ "pillars" acá refiere a la sección narrativa "Pilares de contenido" del Brand Vault `.md` (texto de marca, indexable para retrieval), no a la columna `clients.pillars` ya removida.

Embeddings (`app/knowledge/embeddings.py`) are deterministic bag-of-words with the **hashing trick** at `EMBEDDING_DIM = 256` — no external embedding provider. Suitable for keyword retrieval; the module is the swap point if a real embedding model is added.

Re-indexing replaces the table (`drop_table` + `create_table`, `app/knowledge/vault_indexer.py`), so it's idempotent.

`index_brand_vault` se invoca también desde un BackgroundTask del editor UI (`app/api/services/brand_vault_editor.py:reindex_in_background`) tras cada save desde `/clients/{slug}/brand-vault`. El task abre su propia `SessionLocal()`, lee el contenido desde la tabla `brand_vaults` y actualiza el row de `brand_vault_edits` con `indexing_status` (`indexing` → `ready`/`failed`) y `chunks_indexed`. **Snapshot mid-run:** el coordinator lee `brand_rules` una vez al start (vía `load_brand_rules` desde DB), así ediciones tomadas durante un run en curso afectan al próximo run, no al actual.

## Public API

- `app.knowledge.brand_vault_parser`:
  - `BrandRules` (dataclass), `BrandVault` (dataclass: `client_slug`, `rules`, `sections`).
  - `parse_brand_vault(markdown, client_slug) -> BrandVault`.
  - `parse_brand_vault_file(path, client_slug) -> BrandVault` — solo para bootstrap / scripts CLI / seed inicial; **no debe invocarse desde request handlers ni desde el coordinator** (esos usan el loader, que lee de DB).
- `app.knowledge.brand_vault_loader` (Fase 2 — DB-as-source-of-truth):
  - `load_brand_vault(db, *, client_id, client_slug) -> BrandVault | None` — lee el contenido desde `brand_vaults` y lo parsea.
  - `load_brand_rules(db, *, client_id, client_slug) -> BrandRules` — atajo que devuelve solo las reglas duras; `BrandRules()` vacío si no hay row.
  - `seed_brand_vaults_if_empty() -> int` — invocado al lifespan; importa los `.md` de `brand_vaults/` si la tabla está vacía. Skipea archivos cuyo `{slug}` no matchea ningún cliente (loguea `brand_vault_seed_orphan`).
- `app.knowledge.vault_indexer`:
  - `index_brand_vault(client_slug, content: str) -> int` — recibe el contenido directamente desde DB (NO ya un path). Devuelve chunk count.
  - `list_indexed_clients() -> list[str]`.
  - `get_embedding_dim() -> int`.
  - Helpers `_table_name`, `_table_list`, `_connect` (consumed by `retriever`).
- `app.knowledge.retriever`:
  - `VaultChunk` (dataclass: `chunk_id`, `section`, `content`, `score`).
  - `retrieve_from_vault(client_slug, query, top_k=3) -> list[VaultChunk]`. Raises `ClientNotFoundError` if the LanceDB table for the client doesn't exist.
- `app.knowledge.embeddings.embed_text(text) -> list[float]`, `cosine_similarity(a, b) -> float`, constant `EMBEDDING_DIM = 256`.

## Dependencies

- **Internal**: `app.config.settings.LANCEDB_PATH`, `app.core.logging`, `app.core.exceptions.ClientNotFoundError`, `app.db.session.SessionLocal` (loader/seed), `app.db.repositories.{brand_vault_repo, client_repo}` (loader/seed).
- **External**: `lancedb`, `sqlalchemy.orm.Session` (loader).
- **Filesystem**: reads `brand_vaults/{slug}.md` **solo en seed inicial**; el contenido runtime viene de SQLite. LanceDB writes to `./data/lancedb/`.

## Quirks

### sqlite-is-source-of-truth-md-is-versioned-fiction-brand-vault

**Symptom:** Después del primer arranque del server, editar `brand_vaults/{slug}.md` en disco y reiniciar **no** aplica el cambio — el coordinator y los validators siguen viendo el contenido viejo. El editor UI (`/clients/{slug}/brand-vault`) tampoco lo refleja.
**Root cause:** Espejo del Quirk de prompts (F2.R7). La fuente de verdad es la tabla `brand_vaults` en SQLite. `seed_brand_vaults_if_empty()` corre al lifespan e importa los `.md` solo cuando la tabla está vacía. En arranques subsecuentes ve `count > 0` y skip. El editor UI escribe directamente a DB (con bump de `version` y row append-only en `brand_vault_versions`) — los `.md` quedan como ficción versionada (útil para git history y bootstrap, no para drive runtime). El reindex de LanceDB lee también desde DB (`reindex_in_background` → `brand_vault_repo.get_content` → `index_brand_vault(slug, content)`). El usuario marcó esta regla explícitamente: "El brandkit SIEMPRE se debe leer de la base de datos."
**Workaround:** Para resincronizar desde disco: detener el server, `sqlite3 data/app.db "DELETE FROM brand_vaults; DELETE FROM brand_vault_versions;"`, reiniciar (la seed corre de nuevo). Alternativa: editar desde la UI en `/clients/{slug}/brand-vault`. Para nuevos clientes (agregar `brand_vaults/{nuevo}.md` post-seed): la seed no re-importa automáticamente; usar el editor UI o `scripts/index_brand_vault --client {nuevo}` (el script ahora también upsertea a DB antes de reindexar LanceDB).
**Prevention:** Cualquier nuevo consumer (validators, agents, eval rig, CLI) debe leer via `app.knowledge.brand_vault_loader.{load_brand_vault, load_brand_rules}` — **no** via `parse_brand_vault_file` ni via lectura directa de disco. `parse_brand_vault_file` queda solo para bootstrap. Si en el futuro hay un caso de "leer disco runtime" (ej. un dry-run sin DB), crear una función separada `load_brand_rules_from_disk(...)` y dejar el contrato del runtime path intacto.
**Source:** `app/knowledge/brand_vault_loader.py`, `app/db/models/brand_vault.py`, `app/db/repositories/brand_vault_repo.py`, `app/api/services/brand_vault_editor.py`, `app/main.py:lifespan`, `migrations/versions/8c0775c07771_add_brand_vaults_and_versions.py`. Memory: `feedback_brand_vault_db_source_of_truth.md`.

Notes (each unverified):
- `brand_vault_parser` recognizes specific Spanish H2 section names (`identidad de marca`, `voz y tono`, `pilares de contenido`, etc., `app/knowledge/brand_vault_parser.py:39-47`); a vault written in another language or with renamed headers will silently lose those sections. _(observed — needs verification)_
- `retriever.py` imports `_table_list`/`_table_name` from `vault_indexer` (private names with `_` prefix), so they're effectively a small intra-module API. _(inferred from imports — needs verification)_

## Sources

- `app/knowledge/brand_vault_parser.py:114-143` — `parse_brand_vault` field extraction
- `app/knowledge/brand_vault_parser.py:39-47` — recognized section name map (Spanish)
- `app/knowledge/brand_vault_loader.py` — `load_brand_vault`, `load_brand_rules`, `seed_brand_vaults_if_empty` (Fase 2 — DB-as-source-of-truth)
- `app/knowledge/vault_indexer.py` — `index_brand_vault(client_slug, content: str)` (signature cambiada en Fase 2; antes recibía `source_path`); idempotent re-index by drop + create
- `app/knowledge/embeddings.py:16-40` — hashing-trick BoW embedding at `EMBEDDING_DIM = 256`
- `app/knowledge/retriever.py:30-51` — distance → similarity score conversion (`max(0.0, 1.0 - distance)`)
