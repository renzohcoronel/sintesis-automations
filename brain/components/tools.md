---
type: component
name: tools
path: app/tools
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/knowledge, components/core]
depended_by: [components/agents-content]
owners: []
tags: [agno-tools, llm, brand-vault]
---

## Purpose

Adapter layer between LLM agents and `services/` / `knowledge/`. Exists because of the layer rule in CLAUDE.md: agents must not call external APIs or knowledge stores directly — they go through `tools/`.

Today the layer is intentionally minimal: a single tool that lets the Copy Generator query the per-client Brand Vault via semantic retrieval. Adding a Notion-write tool, a metrics-fetch tool, etc. would land here.

## Public API

- `app.tools.brand_vault_tools.get_brand_vault_context(client_slug, query, top_k=3) -> list[dict[str, str | float]]` — returns retrieved chunks as serializable dicts (`section`, `content`, `score`). Wired into `build_copy_generator()` as `tools=[get_brand_vault_context]` (`app/agents/content/copy_generator.py:27`).

## Dependencies

- **Internal**: `app.knowledge.retriever.retrieve_from_vault`, `app.core.logging`.
- **External**: none direct (delegates to `knowledge` for LanceDB).

## Quirks

_(none documented yet)_

## Sources

- `app/tools/brand_vault_tools.py:11-28` — `get_brand_vault_context` and its tool docstring (the docstring is what the LLM sees, so it's part of the public contract)
- `app/agents/content/copy_generator.py:27` — registration as an Agno agent tool
