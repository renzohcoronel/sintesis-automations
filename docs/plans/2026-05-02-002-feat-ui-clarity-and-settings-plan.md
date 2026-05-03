---
title: feat: UI clarity + settings (API key + modelo)
type: feat
status: active
date: 2026-05-02
deepened: 2026-05-02
origin: docs/brainstorms/2026-05-02-ui-clarity-and-settings-requirements.md
---

# feat: UI clarity + settings (API key + modelo)

## Overview

Dos tracks independientes sobre la UI administrativa:

- **Track A — UX quick wins**: navbar con `/settings`, promoción del link a Brand Vault desde el detalle del cliente, panel "Estado" local-only en el dashboard, status_badge multi-domain (cubrir piece + run + cycle + indexing con texto-siempre-visible y color como canal redundante), H1+subtítulo consistente en pantallas con identidad ambigua.
- **Track B — Settings page**: nueva tabla `app_settings` (KV plano), página `/settings` con API key + modelo dropdown, validación contra Anthropic en save, snapshot semantics resueltas en el entry point del coordinator (un solo punto de resolución, no kwargs propagados por toda la pila).

Track A se shipea primero (riesgo cero, valor inmediato). El panel "Estado" se introduce en Track A leyendo del env como fallback; Track B lo extiende con una edición trivial cuando `app_settings` exista.

**No incluido** (subsumido en otro brainstorm): visibilidad del paso actual durante el polling. La idea original (`current_step` column + writes del coordinator) fue eliminada del origen — esa lógica ahora la deriva el Step Tracer del trace tree (`docs/brainstorms/2026-05-02-agent-trace-tree-requirements.md` R17). Si se ejecutara antes que el trace tree, crearía una columna que después habría que des-cablear.

## Problem Frame

Hoy el operador no puede:

1. Identificar de un vistazo el estado del sistema (jerarquía visual rota, badges inconsistentes, panel de estado inexistente).
2. Encontrar el editor de Brand Vault (existe en `app/templates/clients/detail.html:23` como botón secundario perdido entre dos otros).
3. Rotar API key o cambiar de modelo sin editar `.env` y reiniciar el server (friccionante para experimentación con Opus/Sonnet/Haiku).

(Ver origen: `docs/brainstorms/2026-05-02-ui-clarity-and-settings-requirements.md`.)

## Requirements Trace

Track A:
- R8. Breadcrumb a las pantallas que falten — verificación pre-implementación: el research confirmó que solo `dashboard.html` carece de uno y es razonable (root); `/settings` sumará la suya en Unit 7. Se mueve a verification checklist.
- R9. Navbar global con `/settings` agregado.
- R10. Promover link Brand Vault en `/clients/{slug}`.
- R11. Dashboard "Estado" panel local-only (3 indicadores) con 3 estados explícitos.
- R12. Status badges con texto-siempre-visible + color como canal redundante; extender el partial a run/cycle/indexing statuses.
- R13. H1 + subtítulo consistente (in-place, sin partial nuevo).
- R14. Primary/secondary button distinction.
- R17. Sin Tailwind, sin Node, sin build. Pico + CSS custom.
- R18. Inventario de partials nuevos (`_components/breadcrumb.html`, `_components/system_status_panel.html`).
- R20. Discoverability rule: cada ruta UI alcanzable en ≤2 clicks (verificación al cierre).

Track B:
- R1. Página `/settings` con API key + modelo.
- R2. Persistir en SQLite, validar contra Anthropic con `client.models.list()`. Distinguir 401 (rechaza save, error inline, retiene typed) de network/5xx (acepta con warning).
- R2b. Post-save HTMX partial con timestamp + masked field.
- R3. Mask + toggle reveal (sin auto-hide, sin endpoint separado). Implementación: `data-target` id en el button, no `previousElementSibling` (resiliente a cambios de markup).
- R4. Dropdown sourced desde `app/core/constants.py:SUPPORTED_MODELS`.
- R5. Snapshot semantics: cada run resuelve key+model **al entry del coordinator** (no en el handler) y los pasa a cada construcción de agente. In-flight conservan snapshot. Retries del Copy Generator dentro de la misma pieza reusan el snapshot sin re-leer.
- R7. Precedencia: `AGENT_MODEL_{NAME}` env > SQLite > `DEFAULT_MODEL` env. Empty-string en form con `confirm_clear` = sentinel "explicit clear" que NO cae al env (mantiene la intent del operador).

## Scope Boundaries

- No auth, no RBAC, no CSRF (sigue valiendo el bind 127.0.0.1).
- No cifrar la API key en SQLite.
- No configurar API key por cliente ni modelo por agente desde la UI.
- No reemplazar Pico.css.
- No dark mode.
- Desktop-only, sin responsive breakpoints.
- No tocar el coordinator para visibilidad del paso actual — eso es del trace tree work.

### Deferred to Separate Tasks

- **`current_step` / visibilidad del paso actual durante runs**: subsumido por `docs/brainstorms/2026-05-02-agent-trace-tree-requirements.md` R17 (Step Tracer derivado de `run_steps`).
- **Sync del modelo a Notion DB Grilla**: sigue siendo manual, no en alcance.

## Context & Research

### Relevant Code and Patterns

- **KV pattern (canónico)**: `app/db/models/prompt.py`, `app/db/repositories/prompt_repo.py`, `migrations/versions/eedc7aa6b20f_add_prompts_and_prompt_versions.py`. Replicar el shape (PK + value + updated_at). Sin tabla de history (a diferencia de `prompts` — la rotación de API key no necesita audit log).
- **Status badge actual**: `app/templates/_components/status_badge.html` cubre solo `PieceStatus`. Hay 4 vocabularies en uso (PieceStatus, AgentRun, ContentCycle, indexing) con conditionals inline en `clients/detail.html:31-35`, `runs/list.html:36-40`, `runs/timeline.html:18`, `cycles/detail.html:16,43`, `clients/brand_vault.html:28-33,76-81`, `prompts/edit.html:52` (este último es un boolean, queda inline).
- **status_badge label map**: hoy mapea PieceStatus a labels en español ("Borrador IA", "Requiere revisión"). Al extender a otras vocabularies, mantener label maps en español por consistencia (`brand_vault.html` ya usa "indexado"/"indexando…"/"falló").
- **Breadcrumb pattern**: `app/templates/cycles/detail.html:4-10` es canónico. 10 templates ya lo usan; `dashboard.html` no aplica (root). `/settings` sumará una al crearse.
- **Agno Claude wrapper**: `app/agents/base.py:14-22`. Hoy `model_for(agent_name) -> Claude(id=model_id)` sin pasar `api_key=`. Agno lee env en construcción. **Para snapshot semantics: cambiar a `model_for(agent_name, *, api_key, model_override) -> Claude` con kwargs requeridos** (no default-None — para que mypy atrape call sites no actualizados).
- **`base_agent_kwargs`**: única call site de `model_for` hoy. Llamado desde `build_grid_planner` y `build_copy_generator`. Esos builders deben aceptar `api_key` y `model_override` y pasarlos.
- **Polling endpoint**: `app/api/routes/ui/triggers.py:246-254` ya devuelve `tokens_used`, `cost_usd`, `pieces_generated`. Sin cambios en este plan (R16a ya satisfecho; R16b deferred al trace tree work).
- **Background task pattern**: `app/api/routes/ui/triggers.py:106-134` — abre `SessionLocal()` propio, recibe primitivos. Aplicable a cómo el bg task pasa `api_key`/`model_id` al coordinator.
- **Brand Vault link actual**: `app/templates/clients/detail.html:20-25` — tres `role=button class=secondary` siblings. Promover Brand Vault: dropear `secondary`, reordenar primero, agregar al header como acción primaria.
- **Routes inventory**: 23 endpoints UI bajo `app/api/routes/ui/*.py` + el nuevo `/settings`. Verificación discoverability al cierre.
- **Existing `<header>` patterns**: cada pantalla ya tiene su `<header>`/`<hgroup>` con H1 + descripción. R13 se hace **in-place** ajustando texto, sin partial nuevo (los call sites son únicos por pantalla, no hay reuso real).
- **APScheduler liveness**: `scheduler.running` flag NO basta — un job que crashea el thread deja `.running=True` falsamente positivo. Usar también `scheduler.get_job("biweekly_cycle_generation").next_run_time` — si es `None` o muy en el pasado, indicador en `warning`.

### Institutional Learnings

- **`docs/solutions/best-practices/fastapi-background-tasks-own-db-session-2026-05-02.md`**: las 3 reglas (bg abre su propia session, primitivos en `add_task`, rows polleables se insertan sync). Aplica al pasaje de `api_key`+`model_id` como primitivos al `_run_strategy_in_background`.
- **`docs/solutions/best-practices/sqlalchemy-mutabledict-json-columns-2026-05-02.md`**: NO aplica — `app_settings` usa columna `value: str` plana, no JSON.
- **`app/db/models/__init__.py` es load-bearing**: documentado en CLAUDE.md. `AppSettings` debe importarse o `alembic --autogenerate` produce migración vacía.

### External References

No se realizó research externo; los patrones internos están bien establecidos.

## Key Technical Decisions

- **`app_settings` como KV plano (no JSON)**: `name: str PK`, `value: str`, `updated_at`. Las keys son strings simples (`anthropic_api_key`, `default_model`). Evita la trampa MutableDict.
- **Sin tabla `app_settings_versions`**: rollback de la API key no aporta valor; el modelo se audita en `agent_run.metadata_json["model_snapshot"]`. Skip history.
- **Snapshot resuelto al entry del coordinator (no en el handler)**: `run_strategy_coordinator` recibe `db: Session`. Llama `resolve_runtime_settings(db, agent_name)` una vez al inicio (antes de construir agentes), guarda los valores como locales, y los pasa a cada `model_for(...)`. Esto evita propagar kwargs a través de 6 archivos (handler → strategy_runner → trigger UI → trigger JSON → cron → coordinator → builders → base.py). El snapshot guarantee se preserva: una vez resuelto al entry, `run_strategy_coordinator` no re-lee. Si Track B agrega futuras superficies que necesiten resolución desde el handler, se reconsidera.
- **Modificación contenida en 2 archivos (vs 7 originales)**: `app/agents/base.py` (model_for + resolve_runtime_settings) y `app/agents/content/strategy_coordinator.py` (resuelve al entry, pasa por kwargs a `build_grid_planner`/`build_copy_generator`). Los builders reciben los kwargs y los pasan a `model_for`. JSON trigger y cron NO necesitan cambios — el coordinator ya recibe `db`.
- **`api_key` y `model_override` como kwargs requeridos** (no default-None): garantiza que mypy detecte call sites no actualizados. La señal "olvidé pasar el snapshot" se vuelve un type error.
- **Status badge multi-domain con `kind=` requerido**: el partial recibe `{% include '_components/status_badge.html' with kind='piece'|'run'|'cycle'|'indexing', status=... %}` — sin default. Olvidos producen KeyError visible (no fallback silencioso a `kind='piece'`).
- **Color map corregido**: `borrador_ia` pasa de `success` (verde) a `gray`/neutro — distingue visualmente "AI draft pendiente de revisión" de `aprobado` (verde, finalizado). Coherente con la a11y rule "color secundario, label primario".
- **Panel "Estado" como partial sin endpoint propio**: contexto armado en el handler del dashboard. Sin polling. Reads: bool de SQLite o env (Track A: solo env; Track B: extiende a SQLite primero) + `scheduler.running` AND `next_run_time` no-None/no-pasado.
- **Empty-string sentinel en `app_settings` — comportamiento asimétrico por campo**:
  - `anthropic_api_key = ""` (explicit clear con `confirm_clear=1`): `resolve_runtime_settings` respeta la intent del operador — devuelve `""` y **NO cae al env**. Agno falla con auth error en runtime. Distingue de "no row" (NULL) que sí cae al env. Mantiene el mensaje "deshabilité la key".
  - `default_model = ""` (explicit clear): un modelo vacío no tiene semántica útil — no hay un "sin modelo". `resolve_runtime_settings` **sí cae al fallback** (env `DEFAULT_MODEL` → `constants.DEFAULT_MODEL`). La asimetría es intencional: una key vacía produce un error de auth claro; un modelo vacío produce un error de configuración opaco, que es peor UX. Por eso el modelo siempre tiene un fallback.
- **POST `/settings` async**: handler es `async def` para usar `AsyncAnthropic.models.list()` con timeout 5s. El resto de UI handlers son sync — `/settings` es la excepción justificada por la I/O externa.
- **Reveal toggle con `data-target`**: `<button data-target="api-key-input" onclick="...">` resiliente a cambios de markup. JS busca por id, no por DOM proximity.

## Open Questions

### Resolved During Planning

- **Schema de `app_settings`**: KV plano, sin history.
- **Endpoint de validación Anthropic**: `client.models.list()` (no consume tokens, devuelve 401 si key inválida).
- **Detección de "scheduler corriendo"**: `scheduler.running` AND `job.next_run_time` válido. Cubre el falso-positivo del thread crasheado.
- **Persistencia del snapshot**: `model_id` se guarda en `agent_run.metadata_json["model_snapshot"]` para auditoría; la key NO se guarda.
- **Snapshot resolution point**: entry del coordinator (no handler). Reduce surface a 2 archivos.
- **Empty-string semantics**: con `confirm_clear=1` se guarda `""` en SQLite y se respeta la intent (NO cae al env).
- **Sync vs async POST /settings**: async def + AsyncAnthropic con timeout 5s.
- **Status badge `kind`**: required, sin default.
- **R8 breadcrumbs**: no es trabajo de implementación — el patrón ya está. Solo Unit 7 sumará el de `/settings`.

### Deferred to Implementation

- **Confirmación de empty-string en POST /settings**: doble-submit con flag `confirm_clear=1` (server-side) vs inline JS confirm() (client-side). Decidir al implementar Unit 7. Inclinación: doble-submit para ser keyboard-accessible.
- **Ubicación exacta del label map de status_badge**: dentro del partial vs constante en `app/core/constants.py`. Decidir al implementar Unit 2 — primer instinto es dentro del partial para mantener cohesión.
- **`app_settings` KV vs single-row**: KV plano gana por extensibilidad pero un single-row con campos tipados (`anthropic_api_key`, `default_model`) sería más type-safe. Decidir al implementar Unit 5 según cuántas keys terminen siendo (2 = single-row OK; 3+ = KV).

## Output Structure

```
app/
├── api/
│   └── routes/
│       └── ui/
│           └── settings.py                     (new — async handlers)
├── agents/
│   ├── base.py                                 (modify — model_for kwargs + resolve_runtime_settings)
│   └── content/
│       ├── strategy_coordinator.py             (modify — resolve at entry, pass to builders)
│       ├── grid_planner.py                     (modify — accept api_key+model_override, propagate)
│       └── copy_generator.py                   (modify — accept api_key+model_override, propagate)
├── core/
│   └── constants.py                            (modify — SUPPORTED_MODELS list)
├── db/
│   ├── models/
│   │   ├── __init__.py                         (modify — register AppSettings)
│   │   └── app_settings.py                     (new)
│   └── repositories/
│       └── app_settings_repo.py                (new)
├── static/css/
│   └── app.css                                 (modify — badge text/color rules, panel styles)
└── templates/
    ├── _components/
    │   ├── status_badge.html                   (modify — multi-domain dispatch with required kind)
    │   ├── system_status_panel.html            (new)
    │   ├── breadcrumb.html                     (new — for /settings page)
    │   └── navbar.html                         (modify — add /settings link)
    ├── dashboard.html                          (modify — include system_status_panel)
    ├── settings/
    │   └── edit.html                           (new)
    ├── clients/
    │   ├── detail.html                         (modify — promote Brand Vault, replace inline status, H1+subtitle)
    │   ├── list.html                           (modify — replace inline status if applicable)
    │   └── brand_vault.html                    (modify — replace inline indexing status)
    ├── cycles/
    │   └── detail.html                         (modify — replace inline status, H1+subtitle)
    └── runs/
        ├── list.html                           (modify — replace inline status, H1+subtitle)
        └── timeline.html                       (modify — replace inline status, H1+subtitle)

migrations/versions/
└── <hash>_add_app_settings.py                  (new — down_revision = "3fc0b6d7eb50")
```

## High-Level Technical Design

> *Esto ilustra el approach intencionado y es directional guidance para review, no implementation specification.*

### Snapshot resolution at coordinator entry

```mermaid
sequenceDiagram
    participant Trigger as Handler / Cron
    participant SR as strategy_runner
    participant Run as agent_run_repo
    participant BG as BackgroundTask
    participant Coord as strategy_coordinator
    participant Settings as app_settings_repo
    participant Base as agents/base.py
    participant Claude as Claude(...)

    Trigger->>SR: create_agent_run_for_strategy(client_id, ...)
    SR->>Run: insert agent_run (status=running)
    SR-->>Trigger: run
    Trigger->>BG: add_task(run.id, ...)
    BG->>Coord: run_strategy_coordinator(db, ...)
    Note over Coord: Entry point — resolve once
    Coord->>Settings: resolve_runtime_settings(db, "grid_planner")
    Coord->>Settings: resolve_runtime_settings(db, "copy_generator")
    Note over Coord: Save model_id in metadata_json["model_snapshot"]
    Coord->>Run: update metadata_json
    Coord->>Base: build_grid_planner(api_key, model_override)
    Base->>Claude: Claude(id=model_id, api_key=api_key)
    loop per piece (with retries)
        Coord->>Base: build_copy_generator(api_key, model_override)
        Base->>Claude: Claude(id=model_id, api_key=api_key)
    end
```

### Status badge dispatch (R12)

```jinja2
{# _components/status_badge.html — kind is REQUIRED #}
{# kind: piece | run | cycle | indexing #}
{% set color_maps = {
    'piece':   {'borrador_ia': 'gray', 'aprobado': 'success', 'aprobado_con_override': 'warning',
                'requiere_revision_manual': 'warning', 'rechazado': 'error'},
    'run':     {'running': 'info', 'success': 'success', 'failed': 'error', 'stuck': 'warning'},
    'cycle':   {'draft': 'gray', 'completed': 'success', 'failed': 'error'},
    'indexing':{'ready': 'success', 'indexing': 'info', 'failed': 'error'},
    'system':  {'ok': 'success', 'warning': 'warning', 'unknown': 'gray'}
} %}
{% set label_maps = {
    'piece':   {'borrador_ia': 'Borrador IA', 'aprobado': 'Aprobado', ...},
    'run':     {'running': 'Corriendo', 'success': 'OK', 'failed': 'Falló', 'stuck': 'Stuck'},
    'system':  {'ok': 'OK', 'warning': 'Advertencia', 'unknown': 'Desconocido'},
    ...
} %}
{% set color = color_maps[kind].get(status, 'gray') %}
{% set label = label_maps[kind].get(status, status) %}
<span class="badge badge-{{ color }}">
  <span class="badge-dot" aria-hidden="true"></span>
  {{ label }}
</span>
```

CSS: `.badge` siempre visible (texto + dot). Color como capa redundante.

## Implementation Units

### Track A — UX quick wins

- [ ] **Unit 1: Brand Vault primary + navbar /settings + last_run prominence**

**Goal:** Resolver las dos quejas de discoverability más concretas: Brand Vault invisible y falta de link a Settings. Highest-leverage change de Track A.

**Requirements:** R9, R10, R20

**Dependencies:** None

**Files:**
- Modify: `app/templates/_components/navbar.html` (agregar `<li><a href="/settings">Settings</a></li>`)
- Modify: `app/templates/clients/detail.html` (líneas 20-25: Brand Vault primero como acción primaria — dropear `secondary`; "Editar" y "Runs" quedan secondary)

**Approach:**
- Brand Vault pasa a ser la acción primaria del header del cliente. Reordenar: `[Brand Vault] [Runs] [Editar]`.
- El link `/settings` en navbar puede 404 hasta Unit 7. Aceptable durante el desarrollo; al merge final ambas existen.

**Patterns to follow:**
- `app/templates/_components/navbar.html` actual.

**Test scenarios:**
- Test expectation: none — pure template change. Verificación visual.

**Verification:**
- Discoverability rule (R20): listar todas las rutas en `app/api/routes/ui/*.py` + `/settings`. Trazar el camino desde `/`. Cada ruta alcanzable en ≤2 clicks.
- El operador, al abrir `/clients/{slug}`, ve Brand Vault como primer botón del header.

---

- [ ] **Unit 2: status_badge multi-domain + reemplazar conditionals inline + CSS**

**Goal:** Extender `_components/status_badge.html` para soportar 4 vocabularies (piece/run/cycle/indexing) con `kind=` requerido, label map en español, texto siempre visible. Reemplazar las 6 conditionals inline scattered.

**Requirements:** R12, R17, R18

**Dependencies:** None

**Files:**
- Modify: `app/templates/_components/status_badge.html` (dispatch por `kind=`, label maps, sin default)
- Modify: `app/static/css/app.css` (clase `.badge` base + variants `.badge-success/.badge-warning/.badge-error/.badge-info/.badge-gray`)
- Modify: `app/templates/clients/detail.html` (línea 31-35: `kind='run'`)
- Modify: `app/templates/runs/list.html` (línea 36-40: `kind='run'`)
- Modify: `app/templates/runs/timeline.html` (línea 18: `kind='run'`)
- Modify: `app/templates/cycles/detail.html` (línea 16: `kind='cycle'`; línea 43: `kind='run'`)
- Modify: `app/templates/clients/brand_vault.html` (líneas 28-33, 76-81: `kind='indexing'`)

**Approach:**
- `kind` es required (sin default). Olvido = KeyError visible.
- Label map en español por consistencia con el existente (`brand_vault.html` ya usa "indexado"/"indexando…"/"falló"; mantener).
- Color map corregido: `borrador_ia` → `gray` (no `success`). Distingue de `aprobado` (verde).
- Agregar `kind='system'` para el panel de dashboard con vocabulario `ok/warning/unknown` → colores `success/warning/gray` y labels `OK/Advertencia/Desconocido`. Esto evita que Unit 4 pase status values fuera del vocabulario `run` y queden en gris con texto raw.
- CSS: `.badge` base con flex + dot + label. Las 5 variants solo cambian color. Texto siempre visible.
- `is_active` (boolean en `clients/list.html:41-45` y `clients/detail.html:17`) y `actual` (boolean en `prompts/edit.html:52`) NO son status enums — siguen como `<mark>` inline.

**Patterns to follow:**
- Pico color vocabulary actual (`<mark class="success">`, etc.) — extender el set, no reemplazarlo.

**Test scenarios:**
- Happy path: `{% include status_badge.html with kind='piece', status='aprobado' %}` renderiza badge verde con label "Aprobado" + dot + texto.
- Happy path: `kind='run', status='failed'` renderiza badge rojo con label "Falló".
- Happy path: `borrador_ia` renderiza con color `gray` (no `success`) — distinguible visualmente de `aprobado`.
- Edge case: `kind='piece', status='unknown_value'` cae a color `gray` + label igual al status raw (graceful fallback).
- Edge case: olvido de `kind` → KeyError en render (no fallback silencioso).

**Verification:**
- `grep -rn "run.status ==\|cycle.status ==\|indexing_status ==" app/templates/` devuelve cero matches después del cambio (excepto en el partial mismo).
- Inspección visual: cada vocabulary se distingue por color + label.

---

- [ ] **Unit 3: H1 + subtitle in-place (R13) + button hierarchy (R14)**

**Goal:** Que cada pantalla tenga un H1 único + subtítulo informativo. Distinguir botones primarios/secundarios consistentemente. **Sin partial nuevo** — los `<header>` existentes se editan in-place.

**Requirements:** R13, R14

**Dependencies:** None

**Files:**
- Modify: `app/templates/cycles/detail.html` (subtítulo: "{n} piezas — Cliente: {name} — Cycle {id}")
- Modify: `app/templates/runs/list.html` (subtítulo: "Cliente: {name} — N runs")
- Modify: `app/templates/runs/timeline.html` (subtítulo: "Run {id} — {agent_name} — Cliente: {name}")
- Modify: `app/templates/pieces/detail.html` (subtítulo: "Cycle {id} — {platform} — {pillar}")
- Modify: `app/static/css/app.css` (reglas para `.btn-primary` / `.btn-secondary` consistentes)

**Approach:**
- Cada pantalla ya tiene `<header>` o `<hgroup>`. Editar in-place el H1 y agregar/ajustar `<p class="muted">` subtítulo. Sin extraer partial.
- Botones: usar Pico defaults (`role="button"` para primario, `class="secondary"` para secundario). Si Pico defaults no alcanzan, agregar 1-2 reglas CSS.

**Patterns to follow:**
- `app/templates/cycles/detail.html:12-18` ya tiene `<hgroup>` — modelo para el resto.

**Test scenarios:**
- Test expectation: none — template + CSS adjustments only.

**Verification:**
- Cada pantalla tiene un H1 único y subtítulo informativo.
- Acciones primarias visualmente distinguibles de secundarias en al menos 3 pantallas (`/clients/{slug}`, `/cycles/{id}`, `/pieces/{id}`).

---

- [ ] **Unit 4: Dashboard "Estado" panel local-only**

**Goal:** Panel "Estado" arriba del fold del dashboard con 3 indicadores (key configurada, modelo activo, scheduler corriendo). Local-only — sin call a `/health/detailed`. **Lee del env como fallback en Track A; cuando Unit 5 (Track B) lande, esta misma unidad gana 2 líneas para leer también de SQLite.**

**Requirements:** R11

**Dependencies:** Unit 2 (badge partial)

**Files:**
- Create: `app/templates/_components/system_status_panel.html`
- Modify: `app/templates/dashboard.html` (incluir el panel arriba de la tabla)
- Modify: `app/api/routes/ui/dashboard.py` (handler arma el contexto)

**Approach:**
- Track A baseline (esta unidad):
  - "key configurada": `bool(settings.ANTHROPIC_API_KEY)` (env). Estado `ok` si presente, `warning` si vacía.
  - "modelo activo": `app/core/constants.py:DEFAULT_MODEL` (constante). Siempre `ok` (mostrar el value).
  - "scheduler corriendo": `scheduler.running AND scheduler.get_job("biweekly_cycle_generation").next_run_time is not None`. Esto cubre el falso-positivo del thread crasheado (`.running=True` con `next_run_time=None`). Estado `ok` / `warning` / `unknown`.
- Track B follow-up (escribir como nota en este mismo unit):
  - Cuando Unit 5+6 estén disponibles, modificar `dashboard.py` para usar `app_settings_repo.get(db, "anthropic_api_key")` con fallback a env. Una línea cambia. **No es una unit separada** — es un follow-up trivial.
- Tres estados explícitos por indicador renderizados con `_components/status_badge.html` con **`kind='system'`** (vocabulario `ok/warning/unknown` → colores `success/warning/gray`). **No usar `kind='run'`**: los status values `ok/warning/unknown` no pertenecen al vocabulario run y quedarían como texto raw en gris.
- Placement: fila única arriba de la tabla, dentro del fold a 1280px. En el empty-state del dashboard (sin clientes), el panel renderiza igual.

**Patterns to follow:**
- `_components/notion_sync_result.html` — partial con contexto pre-armado.

**Test scenarios:**
- Happy path: env tiene `ANTHROPIC_API_KEY`, scheduler corriendo + next_run_time válido → 3 indicadores `ok`.
- Edge case: `ANTHROPIC_API_KEY=""` → "key configurada" en `warning`, otros dos `ok`.
- Edge case: scheduler running pero `next_run_time` None (job no programado) → "scheduler" en `warning`.
- Edge case: scheduler no inicializado (request muy temprano post-startup) → "scheduler" en `unknown`.
- Edge case: handler maneja excepciones de `scheduler.get_job(...)` (job no registrado) graciosamente → `unknown`.
- Empty state: dashboard sin clientes muestra el panel arriba del article "Crear el primero".

**Verification:**
- Dashboard renderiza el panel sin llamar Notion ni `/health/detailed`. Verificable inspeccionando `dashboard.py` — sin imports de `NotionClient`.
- A 1280px sin scroll: panel + tabla (o empty state) visibles.

---

### Track B — Settings page

- [ ] **Unit 5: `app_settings` table + repo**

**Goal:** Crear tabla `app_settings` (KV plano, sin history) + modelo + repo + registrar en `app/db/models/__init__.py`.

**Requirements:** R1, R7

**Dependencies:** None

**Files:**
- Create: `migrations/versions/<hash>_add_app_settings.py` (con `down_revision = "3fc0b6d7eb50"`)
- Create: `app/db/models/app_settings.py` (`AppSettings` con `name: str PK`, `value: str`, `updated_at: DateTime`)
- Create: `app/db/repositories/app_settings_repo.py` (`get(db, name) -> str | None`, `upsert(db, name, value) -> None`, `get_all(db) -> dict[str, str]`)
- Modify: `app/db/models/__init__.py` (importar y exportar `AppSettings` — load-bearing)

**Approach:**
- Schema mínimo: `name` PK varchar(100), `value` text, `updated_at` server_default + onupdate.
- `upsert(db, name, value)` hace SELECT + INSERT-or-UPDATE en un solo commit (patrón mismo que `prompt_repo.upsert` pero sin history table).
- Sin tabla `_versions` — la rotación de API key no necesita audit log.

**Patterns to follow:**
- `app/db/models/prompt.py` y `app/db/repositories/prompt_repo.py`. Saltarse la lógica de history.

**Test scenarios:**
- Happy path: `upsert(db, "anthropic_api_key", "sk-ant-x")` inserta. Segunda llamada con valor distinto UPDATEa.
- Happy path: `get(db, "anthropic_api_key")` devuelve el valor o `None` si no existe.
- Edge case: `get(db, "missing_key")` devuelve `None`, no raise.
- Edge case: `upsert` con `value=""` persiste empty string (caller decide la semántica).

**Verification:**
- `alembic upgrade head` corre sin error.
- `mypy --strict app/db/` pasa.

---

- [ ] **Unit 6: `resolve_runtime_settings` + `model_for` con kwargs requeridos al entry del coordinator**

**Goal:** Centralizar precedencia (env > SQLite > constant) en una función pura. Modificar `model_for()` para requerir `api_key` y `model_override` por kwarg. Resolver una vez al entry del coordinator y propagar a builders.

**Requirements:** R5, R7

**Dependencies:** Unit 5

**Files:**
- Modify: `app/agents/base.py` (`resolve_runtime_settings(db, agent_name) -> tuple[str, str]`; `model_for(agent_name, *, api_key: str, model_override: str) -> Claude` — kwargs **requeridos**)
- Modify: `app/agents/content/strategy_coordinator.py` (resolver al entry, guardar `model_snapshot` en `agent_run.metadata_json`, pasar `api_key`+`model_override` a `build_grid_planner`/`build_copy_generator`)
- Modify: `app/agents/content/grid_planner.py` (`build_grid_planner(*, api_key, model_override)`, propagar)
- Modify: `app/agents/content/copy_generator.py` (`build_copy_generator(*, api_key, model_override)`, propagar)
- Modify: `app/core/constants.py` (`SUPPORTED_MODELS: list[str]`)

**Approach:**
- `resolve_runtime_settings(db, agent_name)` aplica precedencia:
  1. `model_id`: `os.getenv(f"AGENT_MODEL_{agent_name.upper()}")` → `app_settings_repo.get(db, "default_model")` → `os.getenv("DEFAULT_MODEL")` → `constants.DEFAULT_MODEL`.
  2. `api_key`: `app_settings_repo.get(db, "anthropic_api_key")` → `os.getenv("ANTHROPIC_API_KEY")` → `""`. **Distinción crítica**: si `app_settings` tiene un row con `value=""` (explicit clear), se respeta — devuelve `""` y NO cae al env. Si el row no existe (NULL), entonces sí cae al env.
- Si `app_settings` no existe (migración no aplicada), `app_settings_repo.get` debe envolverse en try/except `OperationalError` y devolver `None` para caer al env. Documenta el path de bootstrap.
- `model_for(agent_name, *, api_key, model_override)` — kwargs **requeridos** (sin default-None). Construye `Claude(id=model_override, api_key=api_key)`.
- En `strategy_coordinator.py`:
  ```python
  # Entry of run_strategy_coordinator, before building agents:
  api_key, grid_model = resolve_runtime_settings(db, "grid_planner")
  _, copy_model = resolve_runtime_settings(db, "copy_generator")
  agent_run_repo.set_model_snapshot(db, agent_run_id, {"grid_planner": grid_model, "copy_generator": copy_model, "resolved_at": utcnow_iso()})
  ```
- Retries del Copy Generator dentro de la misma pieza reusan los locales `api_key`/`copy_model` — no re-leen.
- **No se almacena la key** en `metadata_json["model_snapshot"]` — solo `model_id`.

**Patterns to follow:**
- `app/agents/base.py:14-22` para signature shape (manteniendo el legacy AGENT_MODEL_{NAME} env override en la cadena de precedencia).

**Execution note:** Test-first para `resolve_runtime_settings` — la precedencia tiene 3 niveles y la distinción "row con empty vs no row" es load-bearing y fácil de equivocarse.

**Test scenarios:**
- Happy path: `AGENT_MODEL_GRID_PLANNER=sonnet` env, SQLite vacío → resolve devuelve `("env_key", "sonnet")` para grid_planner.
- Happy path: SQLite tiene `default_model="haiku"`, sin AGENT_MODEL_*, sin DEFAULT_MODEL env → resolve devuelve `(env_key, "haiku")`.
- Edge case: `app_settings.default_model = ""` (explicit clear) → cae al fallback (env DEFAULT_MODEL o constant).
- Edge case: `app_settings.anthropic_api_key = "sk-test"`, env `ANTHROPIC_API_KEY="env-key"` → resolve devuelve `"sk-test"` (SQLite gana).
- Edge case: `app_settings.anthropic_api_key = ""` (explicit clear con confirm) → devuelve `""`. NO cae al env. Agno fallará con auth error en runtime — esperado.
- Edge case: `app_settings_repo.get` raisea `OperationalError` (migración no aplicada) → resolve cae al env como si no existiera el row.
- Integration: `model_for("grid_planner", api_key="sk-x", model_override="haiku")` construye `Claude(id="haiku", api_key="sk-x")`. Inspeccionar el objeto resultante.
- Integration: snapshot at run start — coordinator resuelve al entry, dos POSTs a `/settings` durante el run no afectan el run actual. Verificable: trigger run → mientras corre, cambiar modelo en `/settings` → run termina con el modelo viejo (visible en `metadata_json["model_snapshot"]` y en `agent_messages`).
- Integration: retries del Copy Generator dentro de un mismo run reusan el snapshot (no releen DB).

**Verification:**
- `mypy --strict app/agents/` pasa con kwargs requeridos. Olvidar pasar `api_key` en cualquier call site causa type error.
- Trigger end-to-end: `agent_run.metadata_json["model_snapshot"]` y `agent_messages` muestran el mismo modelo.

---

- [ ] **Unit 7: `/settings` page (GET + POST async, mask+reveal, HTMX partial)**

**Goal:** Página `/settings` con form de API key (mask + reveal toggle vía data-target id) + dropdown de modelo. POST async valida con `client.models.list()`, distingue 401 de 5xx, retiene typed value en error, muestra HTMX partial post-save success.

**Requirements:** R1, R2, R2b, R3, R4, R8 (breadcrumb)

**Dependencies:** Unit 5, Unit 6

**Files:**
- Create: `app/api/routes/ui/settings.py` (router con `async def settings_form` GET, `async def settings_save` POST)
- Create: `app/templates/settings/edit.html` (form completo; usado para GET inicial y post-save success via HTMX swap)
- Modify: `app/main.py` (montar el router)
- Modify: `app/api/routes/ui/__init__.py` (exportar)

**Approach:**
- **Handler async**: ambos endpoints son `async def` (necesario para `await AsyncAnthropic(...).models.list()`). Sigue el patrón de los pocos handlers async del proyecto (`app/api/routes/triggers.py:24`).
- GET `/settings`:
  - Lee `app_settings_repo.get_all(db)` + computa el modelo "actual" via `resolve_runtime_settings(db, "grid_planner")` (representativo).
  - Pasa al template:
    - `api_key_masked` (string `sk-ant-...{last4}` o `(no seteada)` o `(borrada explícitamente)`).
    - `api_key_value` (cleartext en `<input type="password" id="api-key-input">`).
    - `model_id_current` (resolved value).
    - `model_options` (de `SUPPORTED_MODELS`).
    - `last_save_at` (timestamp de `app_settings.updated_at` para `anthropic_api_key`).
- POST `/settings`:
  - Form fields: `anthropic_api_key`, `default_model`, `confirm_clear` (opcional).
  - **Siempre devuelve 200** (HTMX ignora non-2xx y no haría el swap; patrón igual que `_edit_form.html`). Los errores se envían con el template re-renderizado incluyendo `form_error` en contexto.
  - Si `anthropic_api_key` llega vacío y `confirm_clear != "1"` → 200 con `form_error="Confirmá borrar la key tildando la casilla"`, retiene typed value.
  - Si llega vacío con `confirm_clear=1` → guardar `""` en SQLite (explicit clear). No llamar a Anthropic.
  - Si la key cambió (no vacía y distinta de la guardada masked) → `await AsyncAnthropic(api_key=value).models.list()` con timeout 5s:
    - 200 de Anthropic → save key + model. Re-render con banner success.
    - 401 de Anthropic → **200 al cliente**, NO save, retiene typed value, `form_error="Key rechazada por Anthropic"`.
    - Network/Timeout/5xx de Anthropic → **200 al cliente**, save (acepta), `form_warning="Anthropic no responde, key guardada sin validar"`.
  - Si solo cambió el modelo → save directo, no Anthropic call.
  - Re-render con HTMX: `hx-target="#settings-form" hx-swap="outerHTML"`. Banner "Guardado YYYY-MM-DD HH:MM" + masked field re-render. La password input se reset a tipo `password` (operador puede tocar reveal de nuevo si quiere).
- Reveal toggle: `<button type="button" data-target="api-key-input" onclick="(function(b){var i=document.getElementById(b.dataset.target);i.type=i.type==='password'?'text':'password';})(this)">Mostrar</button>`. Resiliente a re-renders HTMX (el toggle se reset a hidden tras swap, pero es esperado).

**Patterns to follow:**
- **Siempre-200 con error en contexto**: `app/templates/pieces/_edit_form.html` + handler correspondiente. El form se re-renderiza con `form_error` en el contexto — nunca se devuelve 4xx (HTMX ignora non-2xx y no hace swap).
- Form re-render pattern: `app/api/routes/ui/clients.py` (form_error, field_errors, values).
- HTMX partial: `app/templates/clients/brand_vault.html`.
- Async handler: `app/api/routes/triggers.py:24` (existing JSON trigger ya es async).

**Execution note:** Test-first para el handler POST — la matriz 401/5xx/empty/confirm_clear es ramificada y vale escribir el test antes.

**Test scenarios:**
- Happy path GET: `/settings` renderiza con masked key (`sk-ant-...XXXX`) + dropdown poblado con `SUPPORTED_MODELS`.
- Happy path POST con key válida: 200 con HTMX partial success banner "Guardado YYYY-MM-DD HH:MM".
- Error path: 401 de Anthropic → 200 (no 422), save NO ocurre, form re-renderizado con `form_error` visible, typed value retenido.
- Error path: timeout / 5xx de Anthropic → 200, save SÍ ocurre, `form_warning` "Anthropic no responde" visible.
- Edge case: solo cambió el modelo (key igual a la guardada) → no se llama a Anthropic, save directo, 200.
- Edge case: empty `anthropic_api_key` sin `confirm_clear` → 200 con `form_error` "confirmá borrar la key" (no 422).
- Edge case: empty con `confirm_clear=1` → guarda `""` en SQLite. Verificable: `app_settings_repo.get(db, "anthropic_api_key")` devuelve `""`.
- Edge case: tras explicit clear, GET `/settings` renderiza `(borrada explícitamente)` y el siguiente trigger falla con auth error claro.
- Integration: tras un POST exitoso, una llamada a `resolve_runtime_settings()` devuelve los nuevos valores.
- Integration: GET `/settings` muestra breadcrumb "Dashboard > Settings" siguiendo el patrón de `app/templates/cycles/detail.html:4-10`.

**Verification:**
- `curl -X POST http://127.0.0.1:8000/settings -d "anthropic_api_key=sk-fake&default_model=claude-opus-4-7"` con key inválida → 200 con `form_error` "Key rechazada por Anthropic" en el HTML. Save NO ocurre (verificable consultando la DB).
- `curl` con key válida → 200 con banner success.
- Reveal toggle funciona en browser; tras HTMX swap el campo vuelve a password (esperado).
- R20 verification: `/settings` alcanzable desde navbar en 1 click.

---

## System-Wide Impact

- **Interaction graph:**
  - Trigger UI / Trigger JSON / Cron job → todos pasan por `run_strategy_coordinator(db, ...)`. La resolución del snapshot ocurre dentro del coordinator — ningún path externo se modifica. Esto reduce drásticamente la blast radius vs el approach original (handler-time resolution con kwargs propagados).
  - Polling endpoint → SIN cambios. El response dict no gana campos nuevos en este plan (R16b deferred).
  - Dashboard handler → lee `app_settings_repo` (Track B follow-up dentro de Unit 4) — primera ocurrencia de un endpoint UI que lee la nueva tabla. Lectura cheap.

- **Error propagation:**
  - `resolve_runtime_settings`: si DB no responde, raise — el coordinator lo captura y `mark_failed` con mensaje. UX: el polling muestra `failed` con error_message.
  - Si `app_settings` no existe (migración pendiente), el repo devuelve `None` (try/except `OperationalError`) y la resolución cae al env. Bootstrap path no se rompe.
  - `Claude(api_key="")` en runtime: Agno lanza auth exception. El coordinator la captura, `agent_run.status=failed` con mensaje. UX: el polling muestra el error textual.
  - POST `/settings` con key inválida: 422 con HTMX partial inline error.

- **State lifecycle risks:**
  - Snapshot en `metadata_json["model_snapshot"]` se escribe una sola vez al entry del coordinator. Si el coordinator crashea antes de ese write, `metadata_json` queda sin snapshot — auditable como "run que ni siquiera arrancó". El polling muestra `failed`.
  - `app_settings` row con `value=""` (explicit clear) persiste hasta el próximo save. El operador puede ver en `/settings` que la key está "borrada explícitamente" y re-saltearla.

- **API surface parity:**
  - JSON trigger (`POST /api/triggers/generate-cycle/{slug}`) y cron NO cambian de signature. Ambos llaman `run_strategy_coordinator(db, ...)` que ya recibe `db`. La resolución ocurre adentro.
  - Response de `GET /api/runs/{run_id}/status` SIN cambios (R16b deferred al trace tree work).

- **Integration coverage:**
  - End-to-end smoke (Track B): cambiar modelo en `/settings` a "haiku" → trigger un cycle desde `/clients/{slug}` → inspeccionar `agent_messages` (modelo correcto) y `agent_runs.metadata_json["model_snapshot"]` (snapshot correcto).
  - Snapshot integrity smoke: trigger run → mientras corre, cambiar modelo a otro valor → verificar que el run actual usa el viejo y un nuevo trigger usa el nuevo.
  - Bootstrap smoke: con DB nueva sin migrar, `/settings` GET puede 500; pero `/` y `/clients/*` siguen funcionando porque resolve cae al env.

- **Unchanged invariants:**
  - El comportamiento del coordinator (orden de pasos, retries, validators) NO cambia — solo se inyecta la resolución de settings al entry.
  - El bind 127.0.0.1, ALLOW_NON_LOOPBACK, falta de auth, falta de CSRF — todo sigue igual.
  - El editor de Brand Vault y todos sus paths — sin cambio.
  - El sync manual a Notion — sin cambio.
  - El polling endpoint y `_polling.html` — sin cambio (lo del current_step queda para el trace tree work).

## Risks & Dependencies

| Risk | Mitigation |
|------|------------|
| Cambiar `model_for()` a kwargs requeridos rompe call sites | Inventario exhaustivo: solo `app/agents/base.py:base_agent_kwargs`, llamado desde `build_grid_planner` y `build_copy_generator`. Unit 6 actualiza los 4 archivos. mypy con `--strict` atrapa olvidos por ser kwargs **requeridos** (no default-None). |
| Migración `app_settings` se aplica antes que el modelo se importe en `__init__.py` | Test sequence: editar `models/__init__.py` → `alembic revision --autogenerate` → revisar migración → `alembic upgrade head`. Si la migración sale vacía, el import faltó. |
| Reveal toggle queda hidden tras HTMX swap | Comportamiento esperado y documentado. Si el operador necesita ver de nuevo, tildea el botón. |
| `app_settings_repo.get` falla si la tabla no existe (dev pull sin alembic upgrade) | Wrap try/except `OperationalError` en el repo, devolver `None`. Documentar el bootstrap path. |
| SQLite busy-locks bajo writes concurrentes | Solo Unit 6 introduce un write extra (`set_model_snapshot` al entry del coordinator) — single write per run. No es per-piece como el current_step descartado. Sin cambio material en write rate. |
| Operador rotó la key mid-run y la vieja fue revocada en Anthropic | El run actual sigue con su snapshot; los próximos Copy Generator retries fallarán con auth error. UX: el polling muestra `failed` con mensaje. Aceptado. |
| Doble-source de config (env + SQLite) compounding cost | Documentado como deuda. Todos los flows pasan por `resolve_runtime_settings` — un solo lugar para razonar precedencia. Si en el futuro la complejidad pesa, se evalúa "migrar env a DB on first save y hacerlo único". |
| Unit 4 Track A panel queda con código que después Unit 6 modifica | Aceptable: el extension de Unit 4 → SQLite es 2 líneas. Documentado como follow-up dentro de Unit 4, no una unit separada. |

## Documentation / Operational Notes

- **CLAUDE.md updates** (al cierre):
  - Sección "Routes": agregar `/settings` (GET, POST).
  - Sección "Implementado today": mencionar página `/settings` y snapshot semantics.
  - Sección "Live SQLite tables": agregar `app_settings`.
  - Sección "Recent scope and schema modifications": agregar `app_settings`.
- **`brain/components/api.md`, `brain/components/web.md`, `brain/components/agents-content.md`**: actualizar con `/settings`, snapshot semantics, `resolve_runtime_settings`. Correr `/brain ingest` después.
- **Manual smoke checklist** (al cierre):
  1. `alembic upgrade head` aplica la migración nueva (`add_app_settings`).
  2. Visitar `/` → ver panel "Estado" con 3 indicadores. Sin clientes, panel sigue visible.
  3. Visitar `/settings` → cambiar modelo a "claude-haiku-4-5" → save → ver banner "Guardado".
  4. Visitar `/clients/nike` → click en "Brand Vault" (botón primario, prominente).
  5. Trigger un cycle desde `/clients/nike` → polling renderiza tokens/cost/pieces (R16a).
  6. Inspeccionar `agent_runs.metadata_json["model_snapshot"]` → confirma haiku.
  7. Inspeccionar `agent_messages` del run → modelo en cada AgentMessage es haiku.
  8. R20 verification: trazar manualmente cada ruta UI desde `/` y verificar ≤2 clicks.
  9. Probar explicit clear de key: `/settings` con key vacía + confirm → save → siguiente trigger falla con auth error claro.

## Sources & References

- **Origin document:** [docs/brainstorms/2026-05-02-ui-clarity-and-settings-requirements.md](../brainstorms/2026-05-02-ui-clarity-and-settings-requirements.md)
- **Adjacent brainstorm (subsumes R16b):** [docs/brainstorms/2026-05-02-agent-trace-tree-requirements.md](../brainstorms/2026-05-02-agent-trace-tree-requirements.md)
- **Institutional learnings:**
  - [docs/solutions/best-practices/fastapi-background-tasks-own-db-session-2026-05-02.md](../solutions/best-practices/fastapi-background-tasks-own-db-session-2026-05-02.md)
  - [docs/solutions/best-practices/sqlalchemy-mutabledict-json-columns-2026-05-02.md](../solutions/best-practices/sqlalchemy-mutabledict-json-columns-2026-05-02.md)
- **Related code (canonical patterns):**
  - `app/db/models/prompt.py` + `app/db/repositories/prompt_repo.py` (KV pattern, sin history)
  - `app/templates/_components/status_badge.html` (extender)
  - `app/api/routes/ui/triggers.py:24` (canonical async handler pattern)
  - `migrations/versions/eedc7aa6b20f_add_prompts_and_prompt_versions.py` (migration template)
  - `migrations/versions/3fc0b6d7eb50_add_notion_sync_columns_to_content_.py` (down_revision chain)
- **Related brain nodes:**
  - [[brain/components/web]] — UI structure
  - [[brain/components/api]] — routes + lifespan
  - [[brain/components/agents-content]] — coordinator + AgentTrace
  - [[brain/components/db]] — models + repositories
