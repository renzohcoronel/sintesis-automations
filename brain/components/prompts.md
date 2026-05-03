---
type: component
name: prompts
path: prompts/content
confidence: inferred
last_verified: 2026-05-02
depends_on: []
depended_by: [components/agents-content]
owners: []
tags: [prompts, llm, markdown, data]
---

## Purpose

Prompts del LLM tratados como **data**, no Python strings. Loaded via `app.core.prompts.load_prompt(relative_path)`. Per CLAUDE.md: "When changing agent behavior, edit the Markdown, not the Python."

**La fuente de verdad es la tabla `prompts` en SQLite, no el filesystem.** El editor UI vive en `/prompts` y `/prompts/{name:path}/edit`. `seed_prompts_if_empty()` corre al lifespan: si la tabla está vacía importa todos los `prompts/**/*.md`. Después del primer arranque los `.md` en git son ficción versionada — ver Quirk.

Tres prompts core (importados al seed inicial), uno por LLM-driven step en el content pipeline:

- `content/strategy_coordinator.md` — high-level role description for the orchestrator (the actual Python orchestrator is procedural; this prompt is currently loaded for documentation/AgentOS visibility but the procedural code is what drives execution). Menciona `format_mix` del plan contratado como invariante a respetar.
- `content/grid_planner.md` — instructs the Grid Planner to calendarize the matrix `format_mix: {platform: {format: count}}` of the client's contracted plan, plus OKRs, commercial dates and weekly trends. The pillar of each piece is now an LLM choice based on OKR/trend coherence — there is no per-client pillar distribution to honor.
- `content/copy_generator.md` — instructs the Copy Generator: per-platform character/hashtag limits, allowed-only hashtag list (consult Brand Vault via tool), Brand Vault prohibited-word list. The hard rules are duplicated here as guidance — but the deterministic enforcement happens in `app/validators/`, not the prompt.

Los prompts referencian las seis plataformas que soporta el `Platform` literal (`instagram, facebook, linkedin, tiktok, youtube, x`); cada cliente publica solo en las que su `ServicePlan` declare en `format_mix`.

## Public API

- Names en la tabla `prompts` (consumibles por `load_prompt(...)`):
  - `content/strategy_coordinator.md`
  - `content/grid_planner.md`
  - `content/copy_generator.md`
- `app.core.prompts.load_prompt(relative_path, **vars)` — abre una `SessionLocal()`, busca la row por `name=relative_path` en la tabla `prompts`, fallback al `.md` de disco si no existe (caso bootstrap o post-truncate). Sin cache: una conexión por call. `**vars` keys, when present, son formateadas vía `str.format(**vars)`.
- `app.core.prompts.seed_prompts_if_empty() -> int` — se invoca desde el lifespan. Devuelve la cantidad de prompts importados (0 si la tabla ya tenía data). El lifespan envuelve la llamada en `try/except OperationalError` para tolerar tabla ausente (alembic upgrade pendiente).

UI editor (vive en `app/api/routes/ui/prompts.py` — ver [[components/web]]):
- `GET /prompts` — lista de todos los prompts en DB con versión actual y tamaño.
- `GET /prompts/{name:path}/edit`, `POST /prompts/{name:path}/edit` — textarea + history de versiones. `:path` converter permite slashes en el name. `prompt_repo.upsert` crea row append-only en `prompt_versions` con `version` incrementado.

## Dependencies

- **Internal**: `app.db.session.SessionLocal`, `app.db.repositories.prompt_repo`. Consumido por `app.agents.content.*` via `load_prompt`.
- **External**: none.

## Quirks

### sqlite-is-source-of-truth-md-is-versioned-fiction

**Symptom:** Después del primer arranque del server, editar un `.md` en `prompts/` y reiniciar **no** aplica el cambio — el agente sigue usando el contenido viejo. Buscar el contenido del `.md` en logs o en el output del LLM no aparece.
**Root cause:** En Fase 2 (R7) la fuente de verdad pasó a la tabla `prompts` en SQLite. `seed_prompts_if_empty()` importa los `.md` solo cuando la tabla está vacía. En arranques subsecuentes, la función ve `count > 0` y skip. El editor UI escribe directamente en la tabla; los `.md` quedan como ficción versionada (bueno para git history y bootstrap, no para drive runtime).
**Workaround:** Para resincronizar desde disco: detener el server, `sqlite3 data/app.db "DELETE FROM prompts; DELETE FROM prompt_versions;"`, reiniciar el server (la seed corre de nuevo). Alternativa: editar directamente desde la UI en `/prompts/{name}/edit`.
**Prevention:** Documentar el contrato. La UI lista los prompts y muestra la versión actual + última edición — cualquier divergencia con disk debe ser visible. Para nuevos prompts (agregar un `.md` nuevo a `prompts/`): si la seed ya corrió, el nuevo `.md` no se importa automáticamente. `load_prompt` cae al fallback de disk para esa row específica, pero el editor UI no lo lista. Solución: `prompt_repo.upsert(db, name=..., content=...)` desde un script o forzar la seed inicial (truncate + restart).
**Source:** `app/core/prompts.py:load_prompt`, `app/core/prompts.py:seed_prompts_if_empty`, `app/main.py:lifespan`.

## Sources

- `prompts/content/strategy_coordinator.md` — 21 lines (versioned fiction post-seed)
- `prompts/content/grid_planner.md` — 26 lines (versioned fiction post-seed)
- `prompts/content/copy_generator.md` — 18 lines (versioned fiction post-seed)
- `app/core/prompts.py` — `PROMPTS_DIR`, `load_prompt` (DB-backed con disk fallback), `seed_prompts_if_empty`
- `app/db/models/prompt.py` — `Prompt` (PK = name) + `PromptVersion` append-only
- `app/db/repositories/prompt_repo.py` — `upsert` con version increment + history
- `app/main.py:lifespan` — invoca `seed_prompts_if_empty` con `try/except OperationalError`
- `app/agents/content/grid_planner.py:30`, `app/agents/content/copy_generator.py:24` — call sites de `load_prompt`
