---
type: component
name: prompts
path: prompts/content
confidence: inferred
last_verified: 2026-05-03
depends_on: []
depended_by: [components/agents-content]
owners: []
tags: [prompts, llm, markdown, data]
---

## Purpose

Prompts del LLM tratados como **data**, no Python strings. Loaded via `app.core.prompts.load_prompt(relative_path)`. Per CLAUDE.md: "When changing agent behavior, edit the Markdown, not the Python."

**La fuente de verdad es la tabla `prompts` en SQLite, no el filesystem.** El editor UI vive en `/prompts` y `/prompts/{name:path}/edit`. `seed_prompts_if_empty()` corre al lifespan en modo **aditivo**: importa de disco solo los `.md` que aún no estén en la tabla. Después del primer arranque los `.md` en git son ficción versionada — ver Quirk.

Cinco prompts core, uno por agente LLM en el content pipeline:

- `content/context_analyst.md` — role del Context Analyst. Sintetiza Brand Vault + OKRs + plan + tendencias + fechas comerciales en un `StrategicBrief` que orienta a los agentes downstream.
- `content/ideator.md` — instruye al Ideator: producir ≥1.5x `pieces_per_cycle` ideas (`ContentIdeas`) tomando los pillars del input (`cycle_pillars`) si fueron pasados, o infiriéndolos del Brand Vault.
- `content/calendarizer.md` — instruye al Calendarizer a calendarizar la matriz `format_mix: {platform: {format: count}}` (ya convertida a quincenal) plus OKRs, fechas comerciales y trends. Output: `CalendarizerOutput` (skeletons sin copy todavía).
- `content/copy_batch_generator.md` — Pass 1 del copy. Recibe TODAS las skeletons + brand vault + brief + cycle_pillars y produce los copies de la quincena entera en 1 LLM call (`BatchCopyOutput`), explicitando coherencia narrativa cross-pieza (sin repetir hooks, callbacks, progresión temática).
- `content/copy_generator.md` — Pass 2 del copy (modo single retry). Recibe una pieza fallida + violaciones específicas + siblings ya aprobadas como contexto, y produce un `CopyContent` que respeta los límites per-plataforma y la lista de hashtags permitidos. Las hard rules están duplicadas aquí como guidance — la enforcement determinística vive en `app/validators/`, no en el prompt.

Los prompts referencian las seis plataformas que soporta el `Platform` literal (`instagram, facebook, linkedin, tiktok, youtube, x`); cada cliente publica solo en las que su `ServicePlan` declare en `format_mix`.

## Public API

- Names en la tabla `prompts` (consumibles por `load_prompt(...)`):
  - `content/context_analyst.md`
  - `content/ideator.md`
  - `content/calendarizer.md`
  - `content/copy_batch_generator.md`
  - `content/copy_generator.md`
- `app.core.prompts.load_prompt(relative_path, **vars)` — abre una `SessionLocal()`, busca la row por `name=relative_path` en la tabla `prompts`, fallback al `.md` de disco si no existe (caso bootstrap o post-truncate). Sin cache: una conexión por call. `**vars` keys, when present, son formateadas vía `str.format(**vars)`.
- `app.core.prompts.seed_prompts_if_empty() -> int` — se invoca desde el lifespan en modo aditivo. Devuelve la cantidad de prompts importados (0 si todos ya estaban en DB). El lifespan envuelve la llamada en `try/except OperationalError` para tolerar tabla ausente (alembic upgrade pendiente).

UI editor (vive en `app/api/routes/ui/prompts.py` — ver [[components/web]]):
- `GET /prompts` — lista de todos los prompts en DB con versión actual y tamaño.
- `GET /prompts/{name:path}/edit`, `POST /prompts/{name:path}/edit` — textarea + history de versiones. `:path` converter permite slashes en el name. `prompt_repo.upsert` crea row append-only en `prompt_versions` con `version` incrementado.

## Dependencies

- **Internal**: `app.db.session.SessionLocal`, `app.db.repositories.prompt_repo`. Consumido por `app.agents.content.*` via `load_prompt`.
- **External**: none.

## Quirks

### sqlite-is-source-of-truth-md-is-versioned-fiction

**Symptom:** Después del primer arranque del server, editar un `.md` en `prompts/` y reiniciar **no** aplica el cambio — el agente sigue usando el contenido viejo. Buscar el contenido del `.md` en logs o en el output del LLM no aparece.
**Root cause:** En Fase 2 (R7) la fuente de verdad pasó a la tabla `prompts` en SQLite. La seed es **aditiva**: importa los `.md` cuyas rows no existen, pero no sobreescribe rows existentes. En arranques subsecuentes, los `.md` modificados no se re-importan; el editor UI escribe directamente en la tabla. Los `.md` quedan como ficción versionada (bueno para git history y bootstrap, no para drive runtime).
**Workaround:** Para resincronizar desde disco: detener el server, `sqlite3 data/app.db "DELETE FROM prompts WHERE name='content/<name>.md'; DELETE FROM prompt_versions WHERE prompt_name='content/<name>.md';"`, reiniciar (la seed re-importa solo ese row). Alternativa: editar directamente desde la UI en `/prompts/{name}/edit`.
**Prevention:** Documentar el contrato. La UI lista los prompts y muestra la versión actual + última edición — cualquier divergencia con disk debe ser visible. Para agregar un agente nuevo + su prompt: agregás el `.md` y reiniciás — la seed aditiva lo importa solo (porque su row no existe). Para reflejar cambios al `.md` de un prompt existente, hay que pasar por la UI o el truncate selectivo arriba.
**Source:** `app/core/prompts.py:load_prompt`, `app/core/prompts.py:seed_prompts_if_empty`, `app/main.py:lifespan`.

## Sources

- `prompts/content/context_analyst.md` — versioned fiction post-seed
- `prompts/content/ideator.md` — versioned fiction post-seed
- `prompts/content/calendarizer.md` — versioned fiction post-seed
- `prompts/content/copy_batch_generator.md` — versioned fiction post-seed (Pass 1: batch coherente)
- `prompts/content/copy_generator.md` — versioned fiction post-seed (Pass 2: retry single)
- `app/core/prompts.py` — `PROMPTS_DIR`, `load_prompt` (DB-backed con disk fallback), `seed_prompts_if_empty` (aditiva)
- `app/db/models/prompt.py` — `Prompt` (PK = name) + `PromptVersion` append-only
- `app/db/repositories/prompt_repo.py` — `upsert` con version increment + history
- `app/main.py:lifespan` — invoca `seed_prompts_if_empty` con `try/except OperationalError`
- `app/agents/content/{context_analyst,ideator,calendarizer,copy_batch_generator,copy_generator}.py` — call sites de `load_prompt`
