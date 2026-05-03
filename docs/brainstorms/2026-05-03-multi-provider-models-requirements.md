---
date: 2026-05-03
topic: multi-provider-models
---

# Multi-provider model support (Anthropic + OpenAI + OpenRouter)

## Summary

Habilitar que el operador elija, desde la UI `/settings`, entre tres providers de LLM (Anthropic, OpenAI, OpenRouter) y un modelo dentro del provider activo, manteniendo un único `default_model` efectivo por instalación. Cada provider tiene su propia API key persistida en `app_settings`. El cambio mantiene el contrato de snapshot del coordinator (resolver una sola vez al entry y propagar) y no introduce override por-agente en UI.

---

## Problem Frame

Hoy el sistema está acoplado a Anthropic Claude: `app/agents/base.py:16` importa `agno.models.anthropic.Claude` y `model_for()` siempre construye esa clase. La precedencia en `resolve_runtime_settings()` resuelve `(api_key, model_id)` solo dentro del universo Anthropic, y el catálogo `SUPPORTED_MODELS` en `app/core/constants.py:26-30` lista únicamente IDs de Claude.

La motivación operativa es **costo/eficiencia**: el operador quiere poder elegir un modelo más barato (gpt-4o-mini, modelos abiertos vía OpenRouter, etc.) para todo el workflow cuando la complejidad del cliente o ciclo no justifica Claude Opus, sin tocar código ni `.env`. Hoy esa elección requiere editar `constants.py` y reinstalar dependencias del SDK.

No se busca failover automático ni comparación A/B entre providers — el caso es que un operador, en un momento dado, decide qué provider+modelo correr para los próximos ciclos.

---

## Requirements

**Catálogo y precedencia**

- R1. `app/core/constants.py` expone un catálogo curado de modelos agrupado por provider, con shape estable consumible desde `base.py` y la UI: una entrada por modelo declarando `provider` ∈ {`anthropic`, `openai`, `openrouter`}, `id` (string que el SDK de Agno consume tal cual) y `display_name`. La constante actual `SUPPORTED_MODELS: list[str]` se reemplaza por esta estructura.
- R2. La precedencia para resolver el modelo activo se mantiene (env por-agente → SQLite → env global → constante), pero ahora resuelve también el provider activo. Empty-string en SQLite sigue cayendo al fallback.
- R3. El env override por-agente `AGENT_MODEL_{NAME}` acepta `provider:model` (ej. `openai:gpt-4o`, `openrouter:anthropic/claude-3.5-sonnet`). Un valor sin prefijo (`claude-sonnet-4-6`) se interpreta como Anthropic por compatibilidad con el override existente.
- R4. La constante `DEFAULT_MODEL` se mantiene como fallback final, sigue apuntando a un modelo Anthropic. No introduce un `DEFAULT_PROVIDER` separado en código — el provider del fallback final se infiere de la entrada del catálogo.

**Persistencia y contrato de snapshot**

- R5. `app_settings` agrega tres rows configurables vía la UI: `default_provider` (uno de los tres providers), `openai_api_key`, `openrouter_api_key`. La row existente `anthropic_api_key` se conserva sin cambios. La row `default_model` sigue siendo un string pero ahora puede contener IDs de cualquier provider.
- R6. La distinción `is not None` vs falsy de `anthropic_api_key` (`""` = explicit clear, no fallback al env) se replica idéntica para `openai_api_key` y `openrouter_api_key`.
- R7. `resolve_runtime_settings(db, agent_name)` retorna ahora una tupla extendida `(api_key, model_id, provider)` (o un objeto equivalente, decisión de planning). El snapshot se sigue resolviendo una sola vez al entry del coordinator y se propaga a `model_for()` y `base_agent_kwargs()` por kwargs requeridos sin default.
- R8. `model_for()` construye `agno.models.anthropic.Claude`, `agno.models.openai.OpenAIChat` o `agno.models.openrouter.OpenRouter` según el provider del snapshot, pasando la `api_key` correspondiente. La signature sigue siendo strict-keyword (sin defaults) para que mypy capture call sites incompletos.

**UI `/settings`**

- R9. El form de `/settings` agrega tres campos a los actuales: una API key para OpenAI, una API key para OpenRouter, y un select de provider. El select de modelo se vuelve dependiente del provider seleccionado (HTMX swap del select de modelo cuando cambia el provider).
- R10. Al guardar, si el `default_provider` elegido tiene su API key correspondiente vacía o no seteada, el handler responde con `form_error` específico ("La key de OpenAI está vacía — no podés activar OpenAI sin una key válida"), retiene los valores tipeados, y no persiste el cambio de provider/modelo.
- R11. Al guardar, si `default_model` no pertenece al catálogo del `default_provider` elegido, el handler responde con `form_error` ("Modelo `gpt-4o` no pertenece al provider `anthropic`") y no persiste. Defensa contra dropdown manipulado (paralela a la validación actual contra `SUPPORTED_MODELS`).
- R12. Validación de las nuevas keys al guardar replica el patrón de Anthropic: llamada de prueba con timeout corto al endpoint `/models` del provider (OpenAI vía `AsyncOpenAI`, OpenRouter vía `AsyncOpenAI` con `base_url=https://openrouter.ai/api/v1`), con outcomes `ok` / `rejected` / `unreachable` y la misma semántica: `rejected` bloquea el save, `unreachable` lo acepta con `form_warning`.
- R13. El masking de keys (`_mask_api_key`) y el contrato "siempre 200" del POST de `/settings` se preservan idénticos para las dos keys nuevas.

**Telemetría y auditoría**

- R14. `agent_runs.tokens_used` y `cost_usd` se siguen extrayendo de `WorkflowRunOutput.metrics` de Agno sin cambios — Agno expone metrics consistentes para los tres providers. No se agregan columnas `provider` ni `model_id` a `agent_runs` en esta iteración.

---

## Acceptance Examples

- AE1. **Covers R3.** Dado que la SQLite tiene `default_provider=anthropic` y `default_model=claude-opus-4-7`, cuando el env tiene `AGENT_MODEL_COPY_GENERATOR=openai:gpt-4o`, entonces `copy_generator` corre con OpenAI gpt-4o y el resto de los agentes con Anthropic Opus.
- AE2. **Covers R3.** Dado el env `AGENT_MODEL_CALENDARIZER=claude-sonnet-4-6` (sin prefijo), entonces `calendarizer` corre con Anthropic claude-sonnet-4-6 (compat con override existente).
- AE3. **Covers R10.** Dado que `openai_api_key` está vacía, cuando el operador guarda `default_provider=openai` + `default_model=gpt-4o`, el form muestra `form_error`, retiene los valores tipeados y la SQLite no cambia.
- AE4. **Covers R11.** Cuando el operador envía `default_provider=anthropic` + `default_model=gpt-4o`, el form muestra `form_error` y no persiste.
- AE5. **Covers R12.** Dado que el operador ingresa una `openai_api_key` nueva, cuando OpenAI responde 401, el form muestra `form_error` con detalle y la SQLite no cambia. Cuando OpenAI tarda más del timeout, la key se guarda con `form_warning`.
- AE6. **Covers R5, R6.** Dado que el operador deja `openrouter_api_key` vacía y tilda confirm-clear, la row se persiste con `value=""` (explicit clear) y futuros runs con provider OpenRouter fallarán con auth error en lugar de caer al env.
- AE7. **Covers R9.** Cuando el operador cambia el select de provider de Anthropic a OpenAI, el select de modelo se reemplaza vía HTMX con el catálogo de modelos OpenAI (sin recargar la página).

---

## Success Criteria

- Un operador puede pasar el workflow completo de Anthropic Opus a OpenAI gpt-4o-mini editando dos campos en `/settings` y guardando, sin tocar código ni reiniciar el server, y el siguiente run usa el provider+modelo nuevo.
- Un operador con la key incorrecta de OpenAI ve un mensaje claro en `/settings` antes de gatillar un run, no un auth error opaco mid-workflow.
- `ce-plan` puede tomar este doc y generar el patch sin tener que decidir: cómo se llaman las nuevas rows de `app_settings`, cuándo se valida cada key, qué pasa si el modelo no pertenece al provider, ni cómo se extiende el env override por-agente.

---

## Scope Boundaries

- Override por-agente desde la UI (sigue siendo solo `AGENT_MODEL_{NAME}` env).
- Failover automático entre providers si el activo se cae o rate-limita.
- Comparación A/B / dual-run del mismo workflow con dos providers.
- Fetch dinámico del catálogo de OpenRouter (lista de cientos de modelos) — el catálogo curado vive en `constants.py` y se mantiene a mano.
- Catálogo extensible vía `app_settings` o tabla nueva — los modelos disponibles se hardcodean en `core/constants.py` por ahora.
- Columnas `provider` o `model_id` en `agent_runs`. La trazabilidad por step ya vive en las tablas Agno (`agno_sessions`); duplicarla acá es trabajo futuro si surge un caso real.
- Provider abstracto extensible (interface + factory de providers). Implementación con tres handlers concretos hardcodeados es suficiente para el alcance pedido.
- Token-cost tracking diferenciado por provider en la UI. Hoy `agent_runs.cost_usd` agrega un total; planning puede confirmar si Agno reporta cost por-step para los tres providers, pero la UI no lo desglosa en esta iteración.

---

## Key Decisions

- **Provider explícito como segundo campo (no inferencia por prefijo del ID)**: dos selects dependientes en UI, dos rows en `app_settings` (`default_provider` + `default_model`). Rationale: con OpenRouter en el catálogo, los IDs `vendor/model` son ambiguos (`anthropic/claude-opus-4-5` vía OpenRouter no es lo mismo que claude-opus-4-7 vía Anthropic directo); el provider explícito elimina la ambigüedad y le da al operador feedback claro de a dónde se está hablando.
- **Catálogo curado en `core/constants.py`, no fetch dinámico**: para los tres providers, una lista corta y mantenida a mano. Rationale: OpenRouter tiene cientos de modelos pero el operador realista usa 5-10; la lista curada es previsible, sin lifecycle de cache, y consistente con el modelo "constants no tocan red".
- **Replicar el patrón de validación de Anthropic para las dos keys nuevas, en vez de trust-on-save**: tres handlers concretos (`_validate_against_anthropic`, `_validate_against_openai`, `_validate_against_openrouter`), mismo contrato de outcomes (`ok`/`rejected`/`unreachable`). Rationale: el patrón existente le da feedback inmediato al operador (key inválida ≠ workflow falla mid-run); replicar es barato y mantiene la UX consistente.
- **Env override `AGENT_MODEL_{NAME}` acepta `provider:model` con compat para valor sin prefijo**: no se introduce `AGENT_PROVIDER_{NAME}` separado. Rationale: una sola env var por agente es más simple operacionalmente; el formato `provider:model` es discoverable desde un grep, y el fallback "sin prefijo = anthropic" preserva los overrides existentes en `.env` sin migración.
- **`default_model` queda como string plano (no JSON ni provider+id encoded)**: provider vive en una row separada. Rationale: simetría con la row actual, facilita el dropdown de la UI, y mantener dos rows independientes evita que un cambio de provider corrompa el modelo elegido.

---

## Dependencies / Assumptions

- Agno expone `agno.models.openai.OpenAIChat` y `agno.models.openrouter.OpenRouter` con API equivalente al `Claude` actual (constructor con `id=` + `api_key=`, integración con `Agent(model=...)`). **Asunción no verificada — `ce-plan` debería confirmar contra la versión instalada de Agno antes de seleccionar el import path final.**
- OpenRouter expone un endpoint `/models` compatible con el shape de OpenAI accesible vía `AsyncOpenAI(base_url="https://openrouter.ai/api/v1", api_key=...).models.list()`. **Asunción no verificada — alternativa de planning: llamar al endpoint con `httpx` directo si Agno no incluye un cliente OpenRouter adecuado para validación.**
- Los modelos elegidos vía OpenRouter respetan el formato de output estructurado que usan los agentes (`output_schema`). Si algún modelo OpenRouter no soporta JSON-mode estricto, el operador es responsable de no elegirlo (no se valida en código). El catálogo curado de OpenRouter en `constants.py` debería filtrar a modelos compatibles.
- `WorkflowRunOutput.metrics` reporta `tokens_used` y `cost_usd` agregados de manera consistente para los tres providers. **Asunción a verificar en planning.**
- El sandbox 127.0.0.1 sigue siendo la única defensa de auth. Agregar dos keys más al `app_settings` no cambia el modelo de seguridad pero aumenta la superficie de credenciales en `data/app.db`; aceptable hasta que Phase 2 ship single-user auth.

---

## Outstanding Questions

### Resolve Before Planning

- Ninguna. Los puntos abiertos son técnicos / dependen de la versión de Agno instalada.

### Deferred to Planning

- [Affects R8][Technical] Confirmar el import path exacto y la signature de `OpenAIChat` / `OpenRouter` en la versión de Agno instalada — si difieren del `Claude(id=, api_key=)` actual, `model_for()` necesita un dispatch más elaborado.
- [Affects R12][Technical] ¿La SDK de OpenAI (`AsyncOpenAI`) es transitiva vía Agno, o hay que agregarla como dep explícita en `pyproject.toml`? Idem OpenRouter (probablemente vía la misma `AsyncOpenAI` con `base_url`).
- [Affects R1, R3][Needs research] Lista corta inicial recomendada para el catálogo de OpenRouter (5-10 IDs) — depende de qué modelos del momento vale la pena exponer al operador. Empezar con `anthropic/claude-3.5-sonnet`, `openai/gpt-4o`, `openai/gpt-4o-mini`, `meta-llama/llama-3.3-70b-instruct`, `google/gemini-2.0-flash-exp` como starting point.
- [Affects R7][Technical] ¿`resolve_runtime_settings` retorna tupla de 3 (`api_key, model_id, provider`) o un namedtuple/dataclass? Decisión de estilo para `ce-plan`; cualquiera es aceptable mientras los call sites en `content_workflow.py:83-87` se actualicen.
- [Affects R9][Technical] El swap HTMX del select de modelo cuando cambia el provider necesita un endpoint nuevo (`GET /settings/models?provider=openai` que retorna un partial con `<select>` pre-poblado). Confirmar que el approach es consistente con el resto de partials en `app/templates/`.
