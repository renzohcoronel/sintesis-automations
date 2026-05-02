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

Per-client Brand Vault pipeline: parse Markdown → extract structured rules + narrative chunks → index narrative chunks into LanceDB → expose semantic retrieval.

Two artifacts come out of parsing:
- **`BrandRules`** (dataclass) — hard rules consumed by Brand Compliance: `prohibited_words`, `competitors_not_mentioned`, `topics_avoided`, `allowed_hashtags`, `prohibited_hashtags`, `formality_level`. Used directly by deterministic Python validators, **not** by LLMs.
- **Narrative sections** — `identity`, `voice_tone`, `user_persona`, `pillars`, `okrs` chunked (≤ 1200 chars per chunk, paragraph-aligned) and embedded into a per-client LanceDB table named `brand_vault_<slug>` (slugs are lowercased, `-` → `_`).

Embeddings (`app/knowledge/embeddings.py`) are deterministic bag-of-words with the **hashing trick** at `EMBEDDING_DIM = 256` — no external embedding provider. Suitable for keyword retrieval; the module is the swap point if a real embedding model is added.

Re-indexing replaces the table (`drop_table` + `create_table`, `app/knowledge/vault_indexer.py:117-119`), so it's idempotent.

## Public API

- `app.knowledge.brand_vault_parser`:
  - `BrandRules` (dataclass), `BrandVault` (dataclass: `client_slug`, `rules`, `sections`, `pillars`).
  - `parse_brand_vault(markdown, client_slug) -> BrandVault`.
  - `parse_brand_vault_file(path, client_slug) -> BrandVault`.
- `app.knowledge.vault_indexer`:
  - `index_brand_vault(client_slug, source_path) -> int` — returns chunk count.
  - `list_indexed_clients() -> list[str]`.
  - `get_embedding_dim() -> int`.
  - Helpers `_table_name`, `_table_list`, `_connect` (consumed by `retriever`).
- `app.knowledge.retriever`:
  - `VaultChunk` (dataclass: `chunk_id`, `section`, `content`, `score`).
  - `retrieve_from_vault(client_slug, query, top_k=3) -> list[VaultChunk]`. Raises `ClientNotFoundError` if the LanceDB table for the client doesn't exist.
- `app.knowledge.embeddings.embed_text(text) -> list[float]`, `cosine_similarity(a, b) -> float`, constant `EMBEDDING_DIM = 256`.

## Dependencies

- **Internal**: `app.config.settings.LANCEDB_PATH`, `app.core.logging`, `app.core.exceptions.ClientNotFoundError`.
- **External**: `lancedb`.
- **Filesystem**: reads `brand_vaults/{slug}.md` (caller-provided path); writes to `./data/lancedb/`.

## Quirks

_(none documented yet)_

Notes (each unverified):
- `brand_vault_parser` recognizes specific Spanish H2 section names (`identidad de marca`, `voz y tono`, `pilares de contenido`, etc., `app/knowledge/brand_vault_parser.py:39-47`); a vault written in another language or with renamed headers will silently lose those sections. _(observed — needs verification)_
- `retriever.py` imports `_table_list`/`_table_name` from `vault_indexer` (private names with `_` prefix), so they're effectively a small intra-module API. _(inferred from imports — needs verification)_

## Sources

- `app/knowledge/brand_vault_parser.py:114-143` — `parse_brand_vault` field extraction
- `app/knowledge/brand_vault_parser.py:39-47` — recognized section name map (Spanish)
- `app/knowledge/vault_indexer.py:27-44` — chunk size limit + section headers prepended to embed input
- `app/knowledge/vault_indexer.py:88-121` — `index_brand_vault` (idempotent re-index by drop + create)
- `app/knowledge/embeddings.py:16-40` — hashing-trick BoW embedding at `EMBEDDING_DIM = 256`
- `app/knowledge/retriever.py:30-51` — distance → similarity score conversion (`max(0.0, 1.0 - distance)`)
