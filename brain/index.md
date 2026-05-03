# brain — Index

> Dense catalog of all brain nodes. One line per node.
> Read this first in any brain operation.
> To operate the brain, read `CLAUDE.md` in this directory.

**Last updated:** 2026-05-03
**Total nodes:** 13 components

---

## Components

- [[components/agents-content]] — `app/agents/content + app/workflows` — Workflow Agno declarativo, 5 agentes (Context Analyst → Ideator → Calendarizer → Copy Batch Generator → Copy Generator retry) con coherencia por batch + retry granular — `inferred`
- [[components/api]] — `app/api` — FastAPI routes + lifespan: `/health`, `/api/clients/*`, `/api/triggers/generate-cycle/{slug}` — `inferred`
- [[components/core]] — `app/core` (+ `app/config.py`) — settings, constants, types, exceptions, structlog, prompt loader — `inferred`
- [[components/db]] — `app/db` — SQLAlchemy 2.0 models (`clients`, `service_plans`, `okrs`, `content_cycles`, `agent_runs`, `brand_vaults`, …) + sync repositories — `inferred`
- [[components/jobs]] — `app/jobs` — **abandoned** — scheduler removido; la generación se dispara 100% manualmente — `verified`
- [[components/knowledge]] — `app/knowledge` — Brand Vault parser + LanceDB index + retriever + hashed BoW embeddings — `inferred`
- [[components/prompts]] — `prompts/content` — LLM instructions as markdown data (5 archivos, 1 por agente), source-of-truth en tabla `prompts` SQLite, loaded by `load_prompt` — `inferred`
- [[components/schemas]] — `app/schemas` — Pydantic v2 DTOs: `Client*`, `OKR*`, `ContentPiece`, `CycleOutput`, `ValidationResult` — `inferred`
- [[components/scripts]] — `scripts` — CLI dev tools: `seed_dev_data`, `index_brand_vault` — `inferred`
- [[components/services-notion]] — `app/services/notion` — Notion SDK wrapper with rate-limit + backoff, typed DB helpers, property parsers — `inferred`
- [[components/tools]] — `app/tools` — Agno tool adapters (today: `get_brand_vault_context`) — `inferred`
- [[components/validators]] — `app/validators` — deterministic Brand Compliance + Format + naming validators (the hard rules live here) — `inferred`
- [[components/web]] — `app/api/routes/ui` + `app/templates` + `app/static` — UI administrativa custom (Jinja2 + HTMX + Pico) con HITL sobre piezas y timeline de runs — `inferred`
