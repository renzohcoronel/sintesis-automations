---
type: component
name: web
path: app/api/routes/ui
confidence: inferred
last_verified: 2026-05-02
depends_on: [components/db, components/validators, components/api, components/agents-content, components/schemas]
depended_by: []
owners: []
tags: [ui, htmx, jinja2, hitl]
---

# web

## Purpose

UI administrativa custom. FastAPI sirve HTML directamente con Jinja2 + HTMX + Pico.css; sustituye la promesa original de "AgentOS UI embebida" con vistas controladas. Capacidades actuales:

- **Read-only:** dashboard con panel de Estado del sistema (3 indicadores local-only), vistas de cycles/piezas, timeline de mensajes input/output.
- **HITL** sobre `requiere_revision_manual`: override + edit+revalidate.
- **Trigger manual** con BackgroundTask + polling con piezas-en-vivo.
- **CRUD de clientes** (sin auth, slug inmutable post-creación).
- **Editor de Brand Vault** con SQLite source-of-truth + reindex en background + audit log. **NO escribe a disco** — los `.md` en `brand_vaults/` son ficción versionada post-seed (mismo patrón que prompts; ver Quirk en [[components/knowledge]]).
- **Editor de prompts** con SQLite source-of-truth + history de versiones.
- **Trigger UI completa** con `commercial_dates_json` + página dedicada de runs por cliente.
- **Sync MANUAL** a Notion DB Grilla con botones por pieza y por cycle.
- **Banner de drift** de `validators_rules_hash` en piece detail.
- **Settings page** con API key + dropdown de modelo, validados contra Anthropic en save (`AsyncAnthropic.models.list()` con timeout 5s); distingue 401 de 5xx/timeout. Source-of-truth en SQLite (`app_settings`).
- **Status badges multi-domain** con texto-siempre-visible y color como canal redundante (a11y), `kind` requerido por dispatch.

**Sin auth (bind 127.0.0.1 hardcoded)**. **Sin SPA, sin Node, sin build de frontend.**

## Public API

Routers en `app/api/routes/ui/`:

- `dashboard.py:GET /` — lista clientes activos con conteos. Atajos a `/clients` y `/clients/new`.
- `clients.py` — CRUD completo + detalle:
  - `GET /clients` — listado completo (activos + inactivos) con toggle.
  - `GET /clients/new`, `POST /clients` — form de creación con dropdown de `ServicePlan` activo (el plan dicta plataformas + formatos).
  - `GET /clients/{slug}/edit`, `POST /clients/{slug}/edit` — slug inmutable; resto editable, incluido el plan asignado.
  - `POST /clients/{slug}/toggle-active` — activar/desactivar (sin borrado).
  - `GET /clients/{slug}` — detalle con banner del último run + cycles + form de trigger.
- `cycles.py:GET /clients/{slug}/cycles/{id}` — tabla de piezas + botón "Sincronizar cycle a Notion" + panel de runs recientes.
- `pieces.py:GET /pieces/{id}`, `POST /pieces/{id}/approve-override`, `POST /pieces/{id}/edit`. Banner de drift de `validators_rules_hash` cuando aplica. Botón de sync individual a Notion.
- `runs.py:GET /clients/{slug}/runs` — listado completo de runs por cliente con duración, tokens, costo, link al cycle. La vista de timeline detallada por step se removió: el detalle granular del workflow vive ahora en las tablas Agno (`agno_sessions`).
- `triggers.py:POST /clients/{slug}/generate` (HTML/HTMX, recibe `weekly_trends_json` + `commercial_dates_json` + `cycle_focus` validados con Pydantic / texto libre) y `GET /api/runs/{run_id}/status?slug=...` (HTML partial polling con piezas-en-vivo, tokens, costo). El BackgroundTask invoca `run_workflow_for_run` que a su vez ejecuta el `agno.workflow.Workflow` (`build_content_workflow()`).
- `brand_vault.py:GET/POST /clients/{slug}/brand-vault` — editor textarea con persistencia a tabla `brand_vaults` (source-of-truth) + reindex de LanceDB en BackgroundTask leyendo desde DB + historial de ediciones (`brand_vault_edits`) con status. Cada save bumpea `version` y deja un snapshot en `brand_vault_versions`.
- `prompts.py:GET /prompts`, `GET/POST /prompts/{name:path}/edit` — listado + editor con history de versiones. Usa `:path` converter para nombres con slashes (ej. `content/copy_generator.md`).
- `service_plans.py:GET /service-plans`, `GET /service-plans/new`, `POST /service-plans`, `GET/POST /service-plans/{slug}/edit` — CRUD de planes. El form acepta `format_mix` como JSON; se valida contra `VALID_PLATFORMS`/`VALID_FORMATS`. `is_active` toggle se maneja inline en el form (no hay endpoint separado).
- `notion_sync.py:POST /pieces/{id}/sync-notion`, `POST /clients/{slug}/cycles/{id}/sync-notion` — sync MANUAL; create si no hay `notion_page_id`, update si ya existe.
- `settings.py:GET /settings`, `POST /settings` — async handlers. GET renderiza form con masked key + dropdown de `SUPPORTED_MODELS`. POST valida con `AsyncAnthropic.models.list()` (timeout 5s); **siempre devuelve 200** (HTMX ignora non-2xx), errores van en `form_error`/`form_warning` del contexto. Soporta explicit-clear de la key con `confirm_clear=1` (persiste empty string en SQLite).

Templates en `app/templates/`:

- `base.html`, `_components/{navbar,status_badge,notion_sync_result,system_status_panel}.html`.
- `dashboard.html` (con panel Estado).
- `clients/{detail,list,form,brand_vault,_trigger_form}.html`.
- `cycles/detail.html`.
- `pieces/{detail,_edit_form,_override_form}.html`.
- `runs/{_polling,list}.html`.
- `prompts/{list,edit}.html`.
- `settings/{edit,_form}.html` — `_form.html` se devuelve stand-alone para HTMX swap (`hx-target="#settings-form"`).

Assets vendoreados en `app/static/vendor/`: `pico.min.css` (Pico 2.0.6), `htmx.min.js` (HTMX 1.9.12). CSS custom en `app/static/css/app.css`: `.warning`, `.error`, `.success`, `.muted`, badge multi-domain (`.badge` + `.badge-{success,warning,error,info,gray}`), `.system-status-panel`.

Schemas Pydantic agregados para Fase 2: `app/schemas/commercial_date.py:CommercialDate`, `app/schemas/client.py:ClientUpdate`, `app/schemas/client.py:SLUG_PATTERN`.

## Dependencies

- **Internal:** `app/api/deps.py:templates` (singleton con `Environment(autoescape=True)`), `content_piece_repo`, `agent_run_repo`, `brand_vault_edit_repo`, `brand_vault_repo`, `prompt_repo`, `client_repo`, `service_plan_repo`, `validate_brand_compliance`, `validate_format`, `compute_rules_hash`, `app.api.services.strategy_runner.{create_agent_run_for_strategy, run_workflow_for_run}` (vía BackgroundTask), `app/knowledge/brand_vault_loader.{load_brand_rules}`, `app/api/services/{brand_vault_editor,notion_sync}.py`.
- **External:** `jinja2 >= 3.1`, `python-multipart >= 0.0.9` (declarados en `pyproject.toml`).
- **Infra:** servidos por el mismo proceso uvicorn que la API JSON; no hay build de frontend.

## Quirks

### Bind a 127.0.0.1 hardcoded — la UI no tiene auth

`app/main.py:__main__` invoca `uvicorn.run(app, host="127.0.0.1", port=8000)`. Hay un escape hatch via `ALLOW_NON_LOOPBACK=1` que toma `BIND_HOST` del env, pensado para Fase 2 cuando llegue auth. Mientras tanto, la única defensa es el bind. No conviene exponerlo más allá de loopback.

Provenance: `app/main.py` (commit `f811efe`).

### `Jinja2Templates` requiere `Environment(autoescape=True)` explícito

Por default Starlette aplica autoescape solo a `.html|.htm|.xml|.xhtml`. El singleton en `app/api/deps.py` construye un `Environment(loader=FileSystemLoader("app/templates"), autoescape=True)` y lo pasa a `Jinja2Templates(env=...)`. Esto evita que un template recién agregado con extensión distinta omita el escape. Ningún template usa `| safe`.

Provenance: `app/api/deps.py`.

### `app/db/models/__init__.py` es load-bearing

Si un nuevo modelo no se importa allí, `alembic revision --autogenerate` produce migraciones vacías. Las migraciones `a1b2c3d4e5f6_add_service_plans_and_drop_legacy_client_columns` y `b2c3d4e5f6a7_drop_legacy_tracing_tables` se generaron después de modificar los exports en ese módulo.

Provenance: `migrations/env.py:12`, `app/db/models/__init__.py`.

### El BackgroundTask abre su propia sesión

`app/api/deps.py:get_db` cierra la sesión al exit del handler. El BackgroundTask del trigger UI abre `SessionLocal()` propio (`app/api/routes/ui/triggers.py:_run_strategy_in_background`). El `agent_run` row se crea sincrónicamente en el handler para evitar races con el primer poll a 2s.

Provenance: `app/api/routes/ui/triggers.py`.

### Concurrencia con cutoff temporal

El check 409 mira solo runs `running` con `started_at > NOW() - 30min`. Esto previene locks permanentes por crashes silenciosos. Runs huérfanos viejos quedan visibles en la UI pero no bloquean nuevos triggers.

Provenance: `app/api/routes/ui/triggers.py:_has_active_run`.

### IDOR defense-in-depth en polling

`GET /api/runs/{run_id}/status` valida `?slug=` contra `run.client.slug` y devuelve 404 si no matchea. La UI siempre lo pasa; sin slug también responde, pero la guard es para Fase 2 cuando el endpoint pueda ser linkeable desde fuera.

Provenance: `app/api/routes/ui/triggers.py:run_status`.

### `:path` converter para prompts con slashes (Fase 2)

`name:path` en `GET/POST /prompts/{name:path}/edit` permite que el `name` del prompt contenga `/` (ej. `content/copy_generator.md`) sin URL-encoding. FastAPI/Starlette acepta el converter `:path` que matchea cualquier segmento incluido `/`. Sin esto el name tendría que codificarse con `%2F`, generando URLs feas.

Provenance: `app/api/routes/ui/prompts.py:edit_prompt_form`.

### Notion sync NUNCA es automático (Fase 2)

Decisión arquitectónica del usuario: el coordinator no toca Notion. El sync ocurre solo cuando el operador hace click en uno de los dos botones de la UI (`POST /pieces/{id}/sync-notion` o `POST /clients/{slug}/cycles/{id}/sync-notion`). El servicio `app/api/services/notion_sync.py` decide create-vs-update según `piece.notion_page_id`.

Provenance: `app/api/services/notion_sync.py`, `app/api/routes/ui/notion_sync.py`.

### htmx-handlers-must-return-200-on-validation-errors

**Symptom:** Un POST UI con error de validación devuelve 4xx; el operador no ve ningún feedback en el browser, el form queda silencioso. Parece que el handler "no hizo nada" cuando en realidad sí ejecutó el branch del error.
**Root cause:** HTMX por defecto **no hace swap del DOM en respuestas non-2xx**. Devolver 422 con un partial de error en el body es invisible — el partial nunca se renderiza. No hay `hx-on:htmx:response-error` en ningún template del proyecto, así que la convención es que el server resuelva todo en 2xx.
**Workaround:** Devolver **200 con el partial re-renderizado** que incluye `form_error`/`form_warning` en el contexto. Para errores de validación retener los valores tipeados (`api_key_typed`, `model_typed`) para no perder el input del usuario.
**Prevention:** Cualquier handler UI nuevo que devuelva un partial para HTMX swap debe seguir el patrón "siempre 200". Patrones canónicos: `app/templates/pieces/_edit_form.html` + handler en `app/api/routes/ui/pieces.py`, y `app/templates/settings/_form.html` + handler en `app/api/routes/ui/settings.py`. Si en el futuro se quiere distinguir errores en el cliente con `hx-on:htmx:response-error`, hacerlo cross-cutting (no por endpoint).
**Source:** `app/api/routes/ui/settings.py:settings_save`, `app/api/routes/ui/pieces.py`.

### status-badge-requires-explicit-kind

**Symptom:** Un nuevo template incluye `{% with status=foo %}{% include "_components/status_badge.html" %}{% endwith %}` (sin `kind`) y la página revienta con `KeyError: 'kind'` o `UndefinedError` en runtime.
**Root cause:** El partial de badge multi-domain (`app/templates/_components/status_badge.html`) hace dispatch por `kind` (vocabularios `piece|run|cycle|indexing|system`). El `[kind]` lookup en el dict reviente con `KeyError` si no se pasa. Decisión consciente: **no hay default a `'piece'`** porque eso esconde olvidos y genera badges con colores semánticamente incorrectos.
**Workaround:** Pasar `kind` siempre. El status correcto al kind correcto: `kind='piece'` para `PieceStatus`, `kind='run'` para `AgentRun.status`, `kind='cycle'` para `ContentCycle.status`, `kind='indexing'` para `BrandVaultEdit.indexing_status`, `kind='system'` para los 3 indicadores del panel del dashboard (`ok|warning|unknown`).
**Prevention:** El partial mismo documenta los vocabularios soportados en su comment header. Status fuera del mapa cae a color `gray` y label = status raw (graceful fallback dentro del kind correcto). Si hace falta un nuevo vocabulario, agregar otro `kind` al dispatch — no reusar uno existente con valores extraños.
**Source:** `app/templates/_components/status_badge.html`.

## Sources

- Routers: `app/api/routes/ui/{dashboard,clients,cycles,pieces,runs,triggers,brand_vault,prompts,notion_sync,settings}.py`
- Servicios: `app/api/services/{brand_vault_editor,notion_sync,strategy_runner}.py`
- Templates: `app/templates/{base,dashboard}.html`, `app/templates/clients/{detail,list,form,brand_vault,_trigger_form}.html`, `app/templates/cycles/detail.html`, `app/templates/pieces/{detail,_edit_form,_override_form}.html`, `app/templates/runs/{timeline,_polling,list}.html`, `app/templates/prompts/{list,edit}.html`, `app/templates/settings/{edit,_form}.html`, `app/templates/_components/{navbar,status_badge,notion_sync_result,system_status_panel}.html`
- Assets: `app/static/vendor/{pico.min.css,htmx.min.js}`, `app/static/css/app.css`
- Schemas: `app/schemas/{piece_actions,weekly_trend,commercial_date,client}.py`
- Validators: `app/validators/rules_hash.py`
- Learnings compound: `docs/solutions/best-practices/{fastapi-background-tasks-own-db-session,sqlalchemy-mutabledict-json-columns}-2026-05-02.md`
