---
date: 2026-05-02
topic: ui-clarity-and-settings
---

# UI clarity + settings (API key + modelo)

## Problem Frame

La UI administrativa (Fase 1 + Fase 2) ya cubre el flow completo (clientes, cycles, piezas, HITL, runs, brand vault, prompts, sync Notion), pero al operador le cuesta:

- Entender de un vistazo el estado del sistema (jerarquía visual, status badges, navegación).
- Encontrar funcionalidades que sí existen (ej. el editor de Brand Vault — el operador asumió que no existía porque el link es un botón secundario poco visible desde el detalle del cliente).
- Distinguir información primaria de secundaria en pantallas densas (detalle de pieza, polling, timeline).

Además, la API key de Anthropic y el modelo se configuran solo por `.env` (`ANTHROPIC_API_KEY`, `DEFAULT_MODEL` en `app/core/constants.py:22`). Para rotar la key o cambiar de modelo hay que editar archivos y reiniciar el server — operacionalmente molesto, especialmente para experimentación rápida con modelos (Opus vs Sonnet vs Haiku).

Stakeholder afectado: el operador único (era pre-auth). El sistema sigue siendo single-tenant a nivel de ejecución; multi-tenant a nivel de datos (clientes).

**Por qué este sprint y no roadmap:** el roadmap (CLAUDE.md) lista Reporting workflow, anomaly detection, Notion auto-publish — todos requieren primero que el operador pueda iterar fluido sobre el flow actual. El cuello de botella hoy es operacional (no encuentra features, no puede experimentar con modelos), no de capacidad de generación.

## Tracks

El alcance se divide en dos tracks que pueden shipearse independientemente:

- **Track A — UX quick wins** (R8-R20): discoverability, jerarquía visual, badges, dashboard panel. Bajo riesgo, no toca el coordinator. Objetivo: 1-2 días.
- **Track B — Settings page** (R1-R7): /settings con API key + modelo, hot-reload, fallback. Toca `app/agents/base.py` y agrega tabla `app_settings`. Objetivo: 2-3 días.

Recomendación: shippear Track A primero — cierra ~70% del dolor del operador con riesgo cero.

## Requirements

**Track B — Configuración global (nueva página `/settings`)**

- R1. La UI expone una página `/settings` (read+write) con dos campos: API key de Anthropic y modelo por defecto.
- R2. La API key se persiste en SQLite. Al guardar, se valida con un health-check contra Anthropic. Distinguir 401 (auth fail → rechaza save, muestra error inline, retiene el valor tipeado) de network/5xx (acepta save con warning visible). Endpoint de validación: `client.models.list()` (no consume tokens).
- R3. La API key se muestra enmascarada por defecto (`sk-ant-...XXXX` con últimos 4 chars); toggle "mostrar" la revela en claro en el form. Sin auto-hide (sin auth, no agrega seguridad real; mejora UX al editar).
- R4. El selector de modelo es un dropdown sourced desde `app/core/constants.py:SUPPORTED_MODELS` (lista mantenida en código). Una sola elección global; los overrides por agente vía env (`AGENT_MODEL_{NAME}`) siguen funcionando para casos avanzados pero no se exponen en la UI.
- R5. **Snapshot semantics**: cambios aplican a runs *iniciados después* del save. Runs in-flight conservan el snapshot de key/modelo tomado al start del run — no hay re-lectura mid-cycle (preserva la auditabilidad de `agent_runs.tokens_used` / `cost_usd`). Implementación: `app/agents/base.py:model_for()` lee de SQLite y pasa `api_key=` explícito a `Claude(...)` (Agno solo lee env en construcción, así que el override por kwarg es la única forma).
- R7. **Merge de fuentes**: precedencia `AGENT_MODEL_{NAME}` env > `app_settings` SQLite > `ANTHROPIC_API_KEY` / `DEFAULT_MODEL` env. Empty-string en el form = explicit "borrar este valor, usar fallback" con confirmación inline; NULL/missing row también triggea fallback. Save con form vacío sin confirmar = error.
- R6. *(eliminado — el on-demand recheck duplica el save+validate sin valor adicional)*

**Track B — UX del save**

- R2b. Post-save success: HTMX partial reemplaza el form con banner "Guardado YYYY-MM-DD HH:MM" + timestamp del último health-check + key re-enmascarada. Post-save failure: form retiene valores tipeados, error inline debajo del campo afectado.

**Track A — Discoverability y navegación**

- R8. Extender el patrón breadcrumb existente (ya implementado en `clients/detail.html`) a todas las pantallas con jerarquía: `Dashboard > Cliente > Cycle > Pieza`, `Dashboard > Prompts > {nombre}`, `Dashboard > Settings`.
- R9. La navbar global incluye links visibles a: Dashboard (`/`), Clientes (`/clients` — listado completo, ya existe en `clients.py`), Prompts (`/prompts`), Settings (`/settings`). El link a "Brand Vault" es contextual — aparece en el detalle del cliente.
- R10. El detalle del cliente (`/clients/{slug}`) promueve visualmente el link al editor de Brand Vault (hoy es un `role=button class=secondary` poco visible en `detail.html:23` — convertir en acción primaria), agrega link a la lista de runs (`/clients/{slug}/runs`), y muestra el último run con su status arriba del fold.
- R11. **Dashboard "Estado" panel** local-only: lee solo SQLite (`app_settings` para "key configurada" y "modelo activo") + APScheduler in-process state ("scheduler corriendo"). Tres estados explícitos por indicador: ok / warning / unknown. **NO llama servicios externos** — no reusa `/health/detailed` (Notion sync bloquearía el dashboard render). Placement: fila única al tope del dashboard, arriba de la tabla de clientes.
- R20. **Discoverability rule** (success criterion + checklist): cada ruta UI debe ser alcanzable desde la navbar o pantalla padre en ≤2 clicks. Verificación manual al cierre de la feature: listar todas las rutas en `app/api/routes/ui/*.py` y trazar el camino desde `/`.

**Track A — Jerarquía visual y consistencia**

- R12. Extender el partial `_components/status_badge.html` (ya cubre `PieceStatus` con verde/amarillo/rojo/gris) para incluir run statuses (`running`, `success`, `failed`) usando el mismo color map (verde=success, amarillo=pending/manual, rojo=failed, gris=neutral, azul=running). Reemplazar conditionals inline en `runs/list.html` y `clients/detail.html` por inclusión del partial extendido. **Cada badge mantiene texto label visible siempre — el color es secundario/redundante, no primario** (a11y: red-green colorblindness).
- R13. Cada pantalla tiene un H1 único + subtítulo opcional con contexto (ej. "Cycle 2026-05-01 — 24 piezas — Cliente: Nike"). Hoy varias pantallas tienen títulos ambiguos.
- R14. Las acciones primarias (trigger, save, sync) se distinguen visualmente de las secundarias (edit, ver detalle) con tratamiento de botón consistente.
- R15. *(eliminado — Pico ya aplica zebra-striping por default en tablas; si no aparece, es 1 CSS rule, no un requisito)*
- R16. **Polling — split en sub-requisitos**:
  - **R16a (already done)**: `_polling.html` ya renderiza `tokens_used`, `cost_usd`, `pieces_generated` desde el endpoint en `triggers.py:246-254`. No requiere trabajo.
  - **R16b — eliminado / subsumido por `2026-05-02-agent-trace-tree-requirements.md` R17**. La idea original (columna `current_step` en `agent_runs` + escrituras del coordinator) queda absorbida por la lógica del Step Tracer del trace tree, que deriva el paso actual del último `loop_iter` running en `run_steps`. Si R16b se ejecutara primero, crearía una columna que después habría que des-cablear. La acción del operador ahora es ejecutar el trace tree antes de Track A de este doc.

**Track A — Estilo y stack**

- R17. El rediseño se hace incrementalmente sobre Pico.css 2.0.6 + CSS custom en `app/static/css/app.css`. No se introduce Tailwind, Daisy UI, ni build step de frontend.
- R18. **Inventario de partials compartidos** (no es "refactor-first" como gate):
  - **Existentes a extender**: `_components/{navbar, status_badge, notion_sync_result}.html`.
  - **Nuevos a crear durante el rediseño**: `_components/breadcrumb.html` (R8), `_components/system_status_panel.html` (R11), eventualmente `_components/page_header.html` (R13) si emerge patrón claro.
  - Los nuevos se introducen en la primera pantalla que los necesite, no como prerequisito.

## Success Criteria

- **Checklist concreto del dashboard** (reemplaza el "30 segundos"): el dashboard renderiza arriba del fold, en una sola pantalla sin scroll a 1280px:
  - Tabla de clientes con cycles + manual_review_count.
  - Panel "Estado" con 3 indicadores (key configurada, modelo activo, scheduler corriendo) con badge de color + label.
  - Link visible a `/clients` (listado completo) y a `/settings`.
- Track B: rotar la API key o cambiar el modelo no requiere editar `.env` ni reiniciar el server. Verificable: cambiar modelo en `/settings`, ejecutar trigger, verificar en `agent_messages` que el nuevo modelo se usó.
- Track A: cada ruta UI listada en `app/api/routes/ui/*.py` es alcanzable desde la navbar o desde su pantalla padre en ≤2 clicks (verificación manual al cierre).
- Status badges: cada badge tiene texto label visible + color como canal redundante (verificable inspeccionando el partial extendido).

## Scope Boundaries

- **No** se introduce auth ni RBAC. Sigue valiendo el bind a `127.0.0.1`. Settings sigue accesible sin login.
- **No** se cifra la API key en SQLite (mismo modelo de seguridad que `.env`).
- **No** se permite configurar API key por cliente ni modelo por agente desde la UI.
- **No** se reemplaza Pico.css. Sin Tailwind, sin Node, sin build.
- **No** se agregan capacidades de edición al Brand Vault que no existan hoy. Solo discoverability.
- **No** entra dark mode.
- **Desktop-only**, sin responsive breakpoints. El bind 127.0.0.1 implica browser local; no se diseñan vistas mobile.
- **No** se refactoriza el coordinator más allá de R5 (lectura de settings). El touch del coordinator para visibilidad del paso actual se hace en el brainstorm de trace tree, no acá.

## Key Decisions

- **Pico.css incremental sobre rediseño completo**: el costo de migrar 11 templates a Tailwind no se justifica para un single-operator tool. Pico + CSS custom + componentes compartidos es suficiente.
- **Tracks A y B independientes**: Track A se shippea primero (riesgo cero, máximo retorno de discoverability); Track B sigue como feature scoped aparte.
- **API key + modelo en SQLite con fallback a `.env`**: permite editar desde UI sin romper deployments existentes.
- **Snapshot at run start, no mid-run reload**: preserva auditabilidad de `agent_runs.tokens_used` / `cost_usd` (un cycle no mezcla outputs de dos modelos).
- **Modelo global, no por-agente**: el override por env (`AGENT_MODEL_{NAME}`) ya cubre el caso avanzado.
- **Color es canal redundante**: texto label siempre visible en badges (a11y).

## Dependencies / Assumptions

- Asume que el patrón de persistencia KV de la tabla `prompts` se puede extender o replicar para `app_settings` sin fricción.
- Asume que `app/db/models/__init__.py` se actualiza con el nuevo modelo `AppSettings` (es load-bearing — sin esto Alembic genera migración vacía).
- Asume que `client.models.list()` del SDK Anthropic es la opción más barata para validar la key (no consume tokens). Validar en planning.

## Outstanding Questions

### Resolve Before Planning

_(ninguna)_

### Deferred to Planning

- [Affects R5][Technical] Esquema de la tabla `app_settings`: single-row config vs key/value (tipo `prompts`). El KV es más extensible si en futuro se agregan más settings.
- _(R16b eliminado — ver R16b en Requirements; la pregunta de patrón ya no aplica.)_
- [Affects R18][Technical] Inventariar los templates actuales y mapearlos contra los componentes compartidos a crear. Trabajo de planning.
- [Affects R11][Technical] Detección de "scheduler corriendo": APScheduler `scheduler.running` flag vs heartbeat persistido. APScheduler in-process es suficiente porque dashboard y scheduler corren en el mismo proceso uvicorn.

## Next Steps

-> `/ce:plan` for structured implementation planning
