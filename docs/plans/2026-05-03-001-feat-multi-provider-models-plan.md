---
title: 'feat: Multi-provider model support (Anthropic + OpenAI + OpenRouter)'
type: feat
status: active
date: 2026-05-03
origin: docs/brainstorms/2026-05-03-multi-provider-models-requirements.md
---

# feat: Multi-provider model support (Anthropic + OpenAI + OpenRouter)

## Summary

Refactorizar la capa de construcción de modelos LLM en `app/agents/base.py` para que despache entre `agno.models.anthropic.Claude`, `agno.models.openai.OpenAIChat` y `agno.models.openrouter.OpenRouter` según un `default_provider` configurable desde la UI `/settings`. El cambio sustituye el catálogo plano `SUPPORTED_MODELS` por uno agrupado por provider, suma dos rows de API keys a `app_settings`, agrega validación al guardar replicando el patrón de Anthropic, y reescribe las call sites del workflow para que cada agente use su propia tupla `(api_key, model_id, provider)` cuando hay override env por-agente.

---

## Problem Frame

El factory de agentes está acoplado a Anthropic Claude (`from agno.models.anthropic import Claude` en `app/agents/base.py:16`); para evaluar costo/eficiencia con un modelo más barato (gpt-4o-mini, modelos vía OpenRouter, etc.) hoy hay que editar `core/constants.py` y reinstalar deps. El operador no puede tomar esa decisión desde `/settings`.

---

## Requirements

- R1. Catálogo curado agrupado por provider en `app/core/constants.py`, con shape estable consumible desde `base.py` y la UI (provider, id, display_name). Reemplaza `SUPPORTED_MODELS: list[str]` (origin R1).
- R2. La precedencia de resolución (env por-agente → SQLite → env global → constante) se preserva y ahora resuelve también el provider activo (origin R2).
- R3. El env override `AGENT_MODEL_{NAME}` acepta `provider:model` (`openai:gpt-4o`); valor sin prefijo se interpreta como Anthropic por compat (origin R3).
- R4. La constante `DEFAULT_MODEL` se mantiene como fallback final apuntando a un modelo Anthropic; el provider del fallback se infiere del catálogo (origin R4).
- R5. `app_settings` agrega `default_provider`, `openai_api_key`, `openrouter_api_key`; conserva `anthropic_api_key` y `default_model` (origin R5).
- R6. La distinción `is not None` vs falsy de `anthropic_api_key` (`""` = explicit clear) se replica para las dos keys nuevas (origin R6).
- R7. `resolve_runtime_settings(db, agent_name)` retorna una tupla extendida con provider; el snapshot se resuelve **una vez por agente** al entry del coordinator y se propaga por kwargs requeridos sin default (origin R7).
- R8. `model_for()` despacha entre las tres clases de Agno según el provider del snapshot, manteniendo signature strict-keyword (origin R8).
- R9. `/settings` agrega tres campos: keys de OpenAI y OpenRouter, y un select de provider; el select de modelo se vuelve dependiente del provider vía HTMX (origin R9).
- R10. Save bloquea con `form_error` si el `default_provider` elegido tiene su key vacía/no seteada (origin R10).
- R11. Save bloquea con `form_error` si el `default_model` no pertenece al catálogo del `default_provider` (origin R11).
- R12. Validación de keys nuevas al guardar replica el patrón de Anthropic (`AsyncOpenAI.models.list()` con timeout corto, outcomes `ok`/`rejected`/`unreachable`, mismo contrato 200) (origin R12).
- R13. Masking de keys y contrato "siempre 200" del POST `/settings` se preservan idénticos para las dos keys nuevas (origin R13).
- R14. `agent_runs.tokens_used` y `cost_usd` se siguen extrayendo de `WorkflowRunOutput.metrics` sin cambios; sin columnas `provider`/`model_id` en `agent_runs` (origin R14).

**Origin acceptance examples:** AE1, AE2 (env override semantics), AE3 (provider sin key bloquea save), AE4 (cross-validation provider/model), AE5 (validación de OpenAI key), AE6 (explicit clear de OpenRouter key), AE7 (HTMX swap del select de modelo).

---

## Scope Boundaries

- Override por-agente desde la UI (sigue siendo solo `AGENT_MODEL_{NAME}` env).
- Failover automático entre providers.
- Comparación A/B / dual-run del mismo workflow con dos providers.
- Fetch dinámico del catálogo de OpenRouter.
- Catálogo extensible vía `app_settings` o tabla nueva (los modelos viven en `core/constants.py`).
- Columnas `provider` o `model_id` en `agent_runs`.
- Provider abstracto extensible (interface + factory de providers); tres handlers concretos hardcodeados son suficientes para el alcance pedido.
- Token-cost desglosado por provider en la UI.

---

## Context & Research

### Relevant Code and Patterns

- `app/agents/base.py` — factory actual con `Claude(id=, api_key=)`. Snapshot semantics y kwargs requeridos sin default ya documentados en su docstring; el patrón se preserva para los tres providers.
- `app/api/routes/ui/settings.py` — handlers async, contrato "siempre 200", `_validate_against_anthropic` con outcomes `ok`/`rejected`/`unreachable`, mask helper, explicit-clear con confirm checkbox. Referencia exacta para replicar con OpenAI y OpenRouter.
- `app/templates/settings/_form.html` y `edit.html` — fieldset por concern, `hx-post` con `hx-target="#settings-form"` + `hx-swap="outerHTML"`. Patrón a extender con un fieldset por provider y dependent select.
- `app/db/repositories/app_settings_repo.py` — KV plano con `get`, `get_all`, `upsert`; tolerancia a `OperationalError` por tabla ausente.
- `app/workflows/content_workflow.py:79-103` (`build_content_workflow`) — call sites que hoy comparten `api_key` del primer agent y pasan solo `model_override`. Restructurar para que cada agente reciba su tupla completa.
- `app/db/models/app_settings.py` — modelo KV con PK `name`. No requiere cambios estructurales: las nuevas keys se agregan como rows.
- `agno.models.anthropic.Claude`, `agno.models.openai.OpenAIChat`, `agno.models.openrouter.OpenRouter` — tres clases Pydantic con signature `(id=, api_key=, ...)`. `OpenRouter` extiende `OpenAILike` con `base_url="https://openrouter.ai/api/v1"` por default.

### Institutional Learnings

- Los prompts y la API key viven en SQLite como source-of-truth (patrón F2.R7). Las nuevas keys siguen el mismo contrato: row con `value=""` es explicit clear, "no row" cae al env.
- `app_settings_repo` ya tolera tabla ausente — los lectores nuevos no necesitan defensiva extra.

### External References

- Agno 2.x exporta los tres modelos directamente: `from agno.models.openai import OpenAIChat`, `from agno.models.openrouter import OpenRouter`. Los imports están condicionados a que `openai` esté instalado (raise `ImportError` si no), por lo que `pyproject.toml` debe declararlo explícito.
- OpenRouter expone `/models` compatible con OpenAI; `AsyncOpenAI(base_url="https://openrouter.ai/api/v1", api_key=...)` valida la key sin SDK adicional.

---

## Key Technical Decisions

- **Per-agent snapshot triple (no shared api_key)**: `resolve_runtime_settings` retorna `(api_key, model_id, provider)` y se llama una vez por agente (5 veces en el workflow). Rationale: el override env por-agente puede cambiar provider, lo cual obliga a cambiar la `api_key`. Compartir `api_key` del primer agente como hace hoy `content_workflow.py:83` es un bug latente apenas se active multi-provider; corrige el patrón ahora.
- **Tupla plana vs NamedTuple/dataclass**: la signature retorna `tuple[str, str, str]` por simetría con la actual `tuple[str, str]` y mínima superficie de cambio en mypy/imports. El orden es `(api_key, model_id, provider)` — provider al final porque es el campo nuevo y los call sites pueden hacer unpack parcial.
- **`Provider` como `Literal["anthropic", "openai", "openrouter"]`**: definido en `app/core/constants.py` junto al catálogo. Sin Enum — el valor se persiste como string en SQLite y la `Literal` mantiene el strict typing en mypy.
- **Validación OpenRouter vía `AsyncOpenAI` con `base_url`**: no se introduce cliente HTTP propio. Rationale: OpenRouter es OpenAI-compatible para `/models`, replicar el patrón Anthropic con el mismo SDK reduce código y deps.
- **`SUPPORTED_MODELS` se reemplaza por `MODEL_CATALOG: dict[Provider, list[ModelEntry]]`**: shape de dict para acceso O(1) por provider en el handler de validación cruzada y el endpoint HTMX. `ModelEntry` es un `TypedDict` con `id` + `display_name`.
- **`DEFAULT_PROVIDER` constante derivada del catálogo**: no se introduce un slot env separado. La precedencia para provider es: env `AGENT_MODEL_*` (parsed) → SQLite `default_provider` → provider del catálogo que contiene `DEFAULT_MODEL` (lookup helper).
- **Endpoint HTMX dedicado para el dependent select**: `GET /settings/models?provider=<p>` retorna un partial `<select>` pre-poblado. Rationale: consistente con el resto de partials en `app/templates/` (ej. `pieces/_edit_form.html`); evita lógica de cliente JS.
- **Fail-fast en cross-validation provider/model en el POST handler**: ambas validaciones (provider tiene key, model pertenece al catálogo del provider) corren antes de tocar SQLite o llamar a Anthropic/OpenAI. Mantiene el contrato del handler simple y evita estados parciales.

---

## Open Questions

### Resolved During Planning

- **¿`openai` SDK es transitiva vía Agno o explicit dep?**: explicit. Agno 2.x importa `from openai import APIConnectionError, ...` al top-level de `agno.models.openai.chat`; con `openai` ausente el import falla. Se agrega a `pyproject.toml` (U1).
- **¿Import path exacto de Agno 2.x?**: `from agno.models.openai import OpenAIChat` y `from agno.models.openrouter import OpenRouter`. Verificado en `.venv/lib/python3.11/site-packages/agno/models/`.
- **¿Cómo cambia `content_workflow.py`?**: cada agente recibe su propio snapshot `(api_key, model_id, provider)`. Hoy comparte `api_key` del primer call.
- **¿Lista inicial recomendada de OpenRouter IDs?**: `anthropic/claude-3.5-sonnet`, `openai/gpt-4o`, `openai/gpt-4o-mini`, `meta-llama/llama-3.3-70b-instruct`, `google/gemini-2.0-flash-exp`. Operador puede ajustarla en cualquier momento editando la constante.

### Deferred to Implementation

- **Lista inicial concreta de modelos OpenAI**: el implementador debe alinear con los IDs vigentes al momento del merge (ej. `gpt-4o`, `gpt-4o-mini`, `o1`, `o3-mini`). El catálogo es curado; sin necesidad de validación contra la API.
- **Mensajes de error literales del form**: las strings de `form_error` se afinan al implementar (consistentes con el tono del template existente).

---

## Implementation Units

- U1. **Agregar `openai` SDK como dep + env vars de keys nuevas**

**Goal:** Habilitar los imports de Agno (`OpenAIChat`, `OpenRouter`) y declarar las dos env vars de fallback para las keys nuevas.

**Requirements:** R5

**Dependencies:** None

**Files:**
- Modify: `pyproject.toml` (agregar `"openai>=1.50"` a `dependencies`)
- Modify: `app/config.py` (agregar `OPENAI_API_KEY: str = ""` y `OPENROUTER_API_KEY: str = ""`)
- Modify: `.env.example` (documentar las dos vars nuevas)

**Approach:**
- `openai` se declara como dep directa, no opcional. Sin `openai` los imports de Agno fallan al importar `app/agents/base.py` post-refactor.
- Versión `>=1.50` cubre `AsyncOpenAI(base_url=...)` que se necesita para OpenRouter.
- En `.env.example`, las nuevas vars van comentadas con un hint sobre que la UI `/settings` es el path canónico (env solo es fallback).

**Patterns to follow:**
- `app/config.py:20` (`ANTHROPIC_API_KEY: str = ""`) — string plano con default vacío.

**Test scenarios:**
- Test expectation: none — pure config/dependency declaration. Verificación: `uv sync --extra dev` instala `openai`, `uv run python -c "from agno.models.openai import OpenAIChat; from agno.models.openrouter import OpenRouter"` no falla.

**Verification:**
- `uv sync --extra dev` reescribe `uv.lock` con `openai` resuelto.
- `uv run mypy app/` y `uv run ruff check app/` pasan sin nuevas warnings (config solo agrega campos).

---

- U2. **Reemplazar `SUPPORTED_MODELS` por `MODEL_CATALOG` agrupado por provider**

**Goal:** Exponer un catálogo curado con shape estable consumible desde `base.py`, `settings.py` y la UI.

**Requirements:** R1, R4

**Dependencies:** None

**Files:**
- Modify: `app/core/constants.py`

**Approach:**
- Definir `Provider = Literal["anthropic", "openai", "openrouter"]`.
- Definir `class ModelEntry(TypedDict): id: str; display_name: str`.
- Reemplazar `SUPPORTED_MODELS: list[str]` por `MODEL_CATALOG: dict[Provider, list[ModelEntry]]`.
- Agregar helper `def provider_for_model(model_id: str) -> Provider | None` que busca el modelo en el catálogo y retorna el provider; es el lookup que `DEFAULT_PROVIDER` constante usa.
- Agregar constante `PROVIDERS: tuple[Provider, ...] = ("anthropic", "openai", "openrouter")` para ordering estable en la UI.
- Mantener `DEFAULT_MODEL = "claude-opus-4-7"` como hoy (su provider se deriva vía `provider_for_model(DEFAULT_MODEL)`).
- Lista inicial: Anthropic mantiene los tres IDs actuales; OpenAI con `gpt-4o`, `gpt-4o-mini`, `o3-mini`; OpenRouter con los 5 IDs decididos en planning.

**Patterns to follow:**
- `app/core/constants.py:8-11` (`PlatformLimits` TypedDict) — shape para `ModelEntry`.

**Test scenarios:**
- Test expectation: none — pure data structure. Verificación delegada a U3/U4 (consumers).

**Verification:**
- `uv run mypy app/` pasa con la nueva `Literal` y `TypedDict`.
- `provider_for_model("claude-opus-4-7")` retorna `"anthropic"`; `provider_for_model("inexistente")` retorna `None`.

---

- U3. **Refactor `app/agents/base.py` — provider dispatch + triple snapshot + parsing de env override**

**Goal:** `model_for()` construye la clase Agno correcta según provider; `resolve_runtime_settings` resuelve y retorna `(api_key, model_id, provider)` por agente; el env override `AGENT_MODEL_*` acepta `provider:model` con compat para valor sin prefijo.

**Requirements:** R2, R3, R6, R7, R8

**Dependencies:** U1, U2

**Files:**
- Modify: `app/agents/base.py`

**Approach:**
- Importar las tres clases: `from agno.models.anthropic import Claude`, `from agno.models.openai import OpenAIChat`, `from agno.models.openrouter import OpenRouter`. El union de retorno de `model_for` queda como `Claude | OpenAIChat | OpenRouter`.
- Reescribir `resolve_runtime_settings` con la nueva precedencia:
  - Para el modelo+provider: parsear `AGENT_MODEL_{NAME}` con `_parse_env_override(value) -> tuple[Provider, str]` que detecta `provider:model`; si no tiene prefijo, retorna `("anthropic", value)` (compat). Si el SQLite `default_provider` está vacío/None, derivar provider vía `provider_for_model(model_id)` con fallback a `provider_for_model(DEFAULT_MODEL)`.
  - Para la api_key: lookup directo a la row correspondiente al provider activo (`f"{provider}_api_key"`), preservando la asimetría `is not None` vs falsy. Fallback a env del provider correspondiente (`OPENAI_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY` desde `settings`).
- Reescribir `model_for(agent_name, *, api_key, model_override, provider)`: dispatch con un dict `{"anthropic": Claude, "openai": OpenAIChat, "openrouter": OpenRouter}[provider](id=model_override, api_key=api_key)`. Mantener el patrón "sin key, dejar que el SDK falle en arun()".
- Actualizar `base_agent_kwargs` para aceptar `provider` como kwarg required y forwardearlo a `model_for`.
- Documentar en docstrings: el snapshot se resuelve por-agente; el env override `provider:model` con compat para valor sin prefijo; los tres slots de api_key con la misma asimetría.

**Patterns to follow:**
- Docstring + signature actual de `resolve_runtime_settings` (snapshot semantics, kwargs sin default-None).
- `app/api/routes/ui/settings.py:99-126` (`_validate_against_anthropic`) — handler por provider.

**Test scenarios:**
- Test expectation: none — verificación funcional vía smoke (curl + logs). Sin `tests/` por convención del proyecto (CLAUDE.md). Smoke deseado:
  - Happy path: con `default_provider=openai` + `openai_api_key=<valida>` + `default_model=gpt-4o` en SQLite, un trigger `POST /api/triggers/generate-cycle/{slug}` corre el workflow contra OpenAI sin auth error.
  - Edge case: `AGENT_MODEL_COPY_GENERATOR=openai:gpt-4o-mini` con default `anthropic:claude-opus-4-7` — el workflow corre context_analyst con Claude y copy_generator con OpenAI (verificable via logs `agent_name` + token usage por step en `agno_sessions`).
  - Edge case (compat): `AGENT_MODEL_CALENDARIZER=claude-sonnet-4-6` (sin prefijo) interpreta como Anthropic.
  - Error path: `default_provider=openai` con `openai_api_key=""` (explicit clear) — el run falla con auth error de OpenAI (no fallback a env), confirmando la asimetría documentada.

**Verification:**
- `uv run mypy app/` pasa con el nuevo union return de `model_for` y la tupla de 3.
- Importar `app.agents.base` no falla.

---

- U4. **Actualizar call sites en `app/workflows/content_workflow.py` para consumir el snapshot triple per-agent**

**Goal:** Cada agente del workflow recibe su propia tupla `(api_key, model_id, provider)`; eliminado el patrón actual de compartir `api_key` del primer call.

**Requirements:** R7

**Dependencies:** U3

**Files:**
- Modify: `app/workflows/content_workflow.py`

**Approach:**
- En `build_content_workflow()`, las 5 llamadas a `resolve_runtime_settings` ahora retornan tupla de 3. Reasignar variables: `api_key_analyst, model_analyst, prov_analyst = resolve_runtime_settings(db, "context_analyst")` (idem por agente).
- Cada `build_*` call recibe su tupla completa: `build_context_analyst(api_key=api_key_analyst, model_override=model_analyst, provider=prov_analyst)`.
- Actualizar las signatures de las 5 funciones `build_*_agent` (en `app/agents/content/*.py`) para aceptar `provider` como kwarg required y forwardearlo a `base_agent_kwargs`.

**Patterns to follow:**
- `app/workflows/content_workflow.py:91-103` — patrón de keyword args ya establecido.

**Test scenarios:**
- Test expectation: none — verificado vía smoke en U3.

**Verification:**
- `uv run mypy app/` pasa con la nueva signature de las builders.
- Un trigger manual contra Nike (`POST /api/triggers/generate-cycle/nike`) completa con default Anthropic sin regresiones (smoke baseline).

---

- U5. **Validación de OpenAI/OpenRouter keys + cross-validation provider/model en `/settings`**

**Goal:** El POST de `/settings` valida las keys nuevas con el patrón de Anthropic, bloquea con `form_error` si el provider activo no tiene key, y bloquea con `form_error` si el modelo no pertenece al catálogo del provider.

**Requirements:** R9, R10, R11, R12, R13

**Dependencies:** U2, U3

**Files:**
- Modify: `app/api/routes/ui/settings.py`

**Approach:**
- Agregar `_validate_against_openai(api_key) -> tuple[str, str | None]` y `_validate_against_openrouter(api_key) -> tuple[str, str | None]`. Ambos usan `AsyncOpenAI`; el de OpenRouter pasa `base_url="https://openrouter.ai/api/v1"`. Mismo set de excepciones que el de Anthropic mapeado a outcomes `ok`/`rejected`/`unreachable`. La excepción 401 se mapea a `rejected`; timeout/connection a `unreachable`.
- El handler `settings_save` se extiende para aceptar tres campos extra de Form: `openai_api_key`, `openrouter_api_key`, `default_provider`. El existente `default_model` se conserva.
- Cross-validation order (fail-fast antes de tocar SQLite/red):
  1. `default_provider in PROVIDERS` (defensa contra dropdown manipulado).
  2. `default_model in {entry["id"] for entry in MODEL_CATALOG[default_provider]}` (cross-validation R11).
  3. Si el provider activo es uno cuya key viene vacía/no seteada → `form_error` (R10). Considerar tanto el typed value del form como la stored row para el provider activo.
  4. Para cada key que cambió y no es vacía: validar con el handler correspondiente. `rejected` bloquea; `ok`/`unreachable` permiten save (warning en `unreachable`).
  5. Explicit-clear de cada key sigue requiriendo confirm checkbox (uno por key, cada uno con su propio `name=confirm_clear_<provider>` para no colisionar).
- Actualizar `_build_context` para retornar `model_options` por provider (dict) y los nuevos masks (`openai_api_key_masked`, `openrouter_api_key_masked`). El "modelo actual resuelto" sigue mostrando el efectivo.
- Agregar handler `GET /settings/models` para el HTMX swap del select de modelo: query param `provider`, retorna un partial `<select>` con las opciones del catálogo de ese provider. Validar query param contra `PROVIDERS`.

**Patterns to follow:**
- `app/api/routes/ui/settings.py:99-126` (`_validate_against_anthropic`).
- `app/api/routes/ui/settings.py:138-253` (`settings_save`) — control flow ramificado por caso, contrato siempre 200, retención de typed values.
- `app/db/repositories/app_settings_repo.py` — KV plano.

**Test scenarios:**
- Happy path (R12 / AE5): typing `openai_api_key=sk-valid-...` + provider=openai + model=gpt-4o → AsyncOpenAI.models.list() responde 200 → SQLite persiste, contexto retorna `saved_at`.
- Error path (R10 / AE3): provider=openai con `openai_api_key=""` (no row, no typed) → `form_error="La key de OpenAI está vacía..."`, retiene typed values, no toca SQLite.
- Error path (R11 / AE4): provider=anthropic + model=gpt-4o → `form_error="Modelo gpt-4o no pertenece al provider anthropic"`, no toca SQLite.
- Error path (R12): typing `openai_api_key=sk-bad` + provider=openai → AsyncOpenAI 401 → `form_error="OpenAI rechazó la key..."`, retiene typed.
- Edge case (R12): typing `openai_api_key=sk-...` + AsyncOpenAI timeout → `form_warning="OpenAI no respondió a tiempo..."`, persiste igual.
- Edge case (R6 / AE6): OpenRouter key vacía + `confirm_clear_openrouter=1` → upsert con `value=""`, log `explicit_clear_openrouter_key`.
- Integration (R9 / AE7): GET `/settings/models?provider=openai` retorna un partial con `<select id="model-select" name="default_model">` con options `gpt-4o`, `gpt-4o-mini`, etc.
- Edge case: GET `/settings/models?provider=invalid` retorna 400 con mensaje claro (no leak de stacktrace).

**Verification:**
- `uv run mypy app/` y `uv run ruff check app/` pasan.
- Smoke: cargar `/settings`, guardar una OpenAI key inválida → ver el error inline. Guardar una válida → ver `saved_at`. Cambiar provider en el dropdown → el select de modelo se reemplaza vía HTMX sin recargar la página.

---

- U6. **Actualizar templates `_form.html` y `edit.html` con dependent select y nuevos fieldsets**

**Goal:** El form de `/settings` muestra los tres slots de API key (uno por provider) y dos selects acoplados (provider → modelo) que se actualizan vía HTMX.

**Requirements:** R9, R13

**Dependencies:** U5

**Files:**
- Modify: `app/templates/settings/_form.html`
- Modify: `app/templates/settings/edit.html` (ajuste del subtítulo si aplica)
- Create: `app/templates/settings/_model_select.html` (partial retornado por `GET /settings/models`)

**Approach:**
- Replicar el fieldset de "API key de Anthropic" para `<fieldset>` de OpenAI y otro de OpenRouter. Cada uno con su `_mask_api_key` rendering, su `confirm_clear_{provider}` checkbox, y su botón Mostrar/Ocultar. Mantener placeholders consistentes (`sk-...`, `sk-or-...`).
- Reemplazar el fieldset "Modelo por defecto" con dos selects:
  - `<select name="default_provider" hx-get="/settings/models" hx-trigger="change" hx-target="#model-select-container" hx-include="this">` con options por `PROVIDERS`.
  - `<div id="model-select-container">{% include "settings/_model_select.html" %}</div>` con el select de modelos del provider activo en el render inicial.
- `_model_select.html` recibe `model_options` (lista de `ModelEntry`) y `model_id_selected` y renderiza `<select id="model-select" name="default_model">` con cada option `value="{{ entry.id }}"` y label `{{ entry.display_name }} ({{ entry.id }})`.
- Mantener el masking helper actual; agregar masks para las dos keys nuevas en el contexto del template.

**Patterns to follow:**
- `app/templates/settings/_form.html` actual — fieldset structure, masking display, HTMX swap del form.
- `app/templates/clients/_trigger_form.html` o equivalente — para HTMX `hx-get` con `hx-target` distinto al form root (acá apuntamos a `#model-select-container`).

**Test scenarios:**
- Happy path: render inicial muestra los 3 fieldsets de keys + el select de provider con el actual + el select de modelo del provider actual.
- Integration (AE7): cambiar el provider en el `<select>` dispara `hx-get` que reemplaza solo `#model-select-container` con el partial `_model_select.html` del provider nuevo. La key, el confirm_clear y los demás campos no se pierden (el target del swap es solo el contenedor del select de modelo).
- Edge case: render con SQLite `default_provider="openai"` + key vacía muestra el form sin error inline (el error solo aparece al intentar guardar).

**Verification:**
- Smoke browser: cargar `/settings`, ver los 3 fieldsets + ambos selects. Cambiar provider → HTMX swap del select de modelo. Guardar → ver el rendering del partial `_form.html` retornado.

---

## System-Wide Impact

- **Interaction graph:** El cambio toca el path crítico de construcción de modelos (todos los runs pasan por `model_for`). Cualquier regresión en el dispatch rompe el workflow entero — el smoke contra Nike (Anthropic baseline) es el gate mínimo antes de probar OpenAI/OpenRouter.
- **Error propagation:** Errores de auth de OpenAI/OpenRouter en el primer LLM call del workflow se reportan al `agent_runs` row vía el except handler ya existente en `_run_strategy_in_background`. No se cambia el manejo de errores runtime, solo se agrega un nuevo origen posible.
- **State lifecycle risks:** Save de `/settings` con cross-validation fail-fast: si la validación de OpenAI key falla en el medio (caso "key cambió + provider cambió + modelo cambió"), la SQLite no debe quedar parcialmente actualizada. El handler hoy ya hace upsert separados — cuidado de no persistir provider/model si la key vino con `rejected`. Documentado en U5.
- **API surface parity:** El env override `AGENT_MODEL_*` mantiene compat con valor sin prefijo. Los `.env` existentes con `AGENT_MODEL_GRID_PLANNER=claude-sonnet-4-6` siguen funcionando.
- **Integration coverage:** El smoke con Nike + Anthropic Opus es el regression gate; un smoke adicional con OpenAI gpt-4o-mini valida el dispatch.
- **Unchanged invariants:** El bind 127.0.0.1, la ausencia de auth, el patrón de prompts en SQLite, la estructura de `agent_runs`, el contrato del workflow Agno — nada cambia. Las tablas Agno (`agno_sessions`) siguen siendo source of truth para el step tree.

---

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| `openai` SDK añade ~10MB a la imagen + dep transitiva. | Aceptable: es la única forma de soportar OpenAI/OpenRouter via Agno. Documentado en U1. |
| OpenRouter retorna modelos que no soportan structured output (`output_schema` de Agno). | El catálogo curado en `MODEL_CATALOG` filtra a modelos compatibles; si el operador pone uno incompatible, el run falla en runtime con error claro de Agno. Sin validación de capability automática (deferido). |
| El env override `AGENT_MODEL_*` con valor sin prefijo se interpreta como Anthropic. Si alguien tenía `AGENT_MODEL_X=gpt-4o` en un `.env` (improbable hoy), pasa a romper porque "gpt-4o" no está en el catálogo de Anthropic. | Aceptable: pre-multi-provider, ese valor ya estaba roto (Claude rechazaba `gpt-4o`). El refactor no introduce regresión real; el log message del fallback hace explícito el provider asumido. |
| `AsyncOpenAI(base_url="https://openrouter.ai/...").models.list()` puede no comportarse idéntico al de OpenAI directo (ej. retorna paginación distinta). | El patrón Anthropic solo verifica que la llamada **no** levante `AuthenticationError`/401. La forma del response no se inspecciona, así que diferencias de paginación no afectan el outcome. |
| Multiprovider expone una superficie de credenciales mayor en `data/app.db`. | Aceptable hasta que Phase 2 ship single-user auth. Documentado en CLAUDE.md ya. |
| Race condition entre cross-validation y persistencia: dos requests simultáneos al POST de `/settings` podrían intercalarse. | Acepta: `/settings` es de uso humano, no concurrente; SQLite single-writer + upsert determinístico evita corrupción. No se introduce locking. |

---

## Documentation / Operational Notes

- Actualizar `CLAUDE.md` (sección "Implemented today") para reflejar:
  - `default_provider` + `default_model` en `app_settings`.
  - `MODEL_CATALOG` agrupado por provider en `core/constants.py`.
  - `AGENT_MODEL_*` env override con sintaxis `provider:model` (compat con valor sin prefijo).
  - `OPENAI_API_KEY` y `OPENROUTER_API_KEY` como env fallbacks.
- Actualizar `README.md` solo si menciona específicamente que el sistema corre sobre Anthropic.
- No hay migration de SQLite: las nuevas keys son rows nuevas en `app_settings`, no columnas. El primer `app_settings_repo.upsert` las crea.
- Operacional: al deployar, instalar la new dep (`uv sync --extra dev`) antes de levantar el server, sino `app.agents.base` falla al import.

---

## Sources & References

- **Origin document:** [docs/brainstorms/2026-05-03-multi-provider-models-requirements.md](../brainstorms/2026-05-03-multi-provider-models-requirements.md)
- Code references: `app/agents/base.py`, `app/api/routes/ui/settings.py`, `app/workflows/content_workflow.py`, `app/core/constants.py`, `app/db/repositories/app_settings_repo.py`, `app/templates/settings/_form.html`
- Agno classes: `agno.models.anthropic.Claude`, `agno.models.openai.OpenAIChat`, `agno.models.openrouter.OpenRouter` (Agno 2.x)
- External: OpenRouter API docs (https://openrouter.ai/docs) — `/models` endpoint OpenAI-compatible
