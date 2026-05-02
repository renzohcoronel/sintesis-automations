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

UI administrativa custom (Fase 1 del plan `docs/plans/2026-05-02-001-feat-ui-admin-fase1-plan.md`). FastAPI sirve HTML directamente con Jinja2 + HTMX + Pico.css; sustituye la promesa original de "AgentOS UI embebida" con vistas controladas:

- Dashboard de clientes con conteos por status.
- Vistas de cycles + tabla de piezas + detalle por pieza.
- Acciones HITL sobre piezas en `requiere_revision_manual`: aprobar con override (razón ≥20 chars) y editar+revalidar.
- Trigger manual de cycle (BackgroundTask) + polling cada 2s del estado del run.
- Timeline de mensajes input/output de cada agente con tokens y costo.

## Public API

Routers en `app/api/routes/ui/`:

- `dashboard.py:GET /` — lista clientes activos con conteos.
- `clients.py:GET /clients/{slug}` — cycles del cliente + form de trigger manual.
- `cycles.py:GET /clients/{slug}/cycles/{id}` — tabla de piezas + panel de runs recientes.
- `pieces.py:GET /pieces/{id}`, `POST /pieces/{id}/approve-override`, `POST /pieces/{id}/edit`.
- `runs.py:GET /runs/{run_id}/timeline` — timeline de `agent_messages`.
- `triggers.py:POST /clients/{slug}/generate` (HTML/HTMX) y `GET /api/runs/{run_id}/status?slug=...` (HTML partial polling).

Templates en `app/templates/`:

- `base.html`, `_components/{navbar,status_badge}.html`.
- `dashboard.html`, `clients/detail.html`, `cycles/detail.html`.
- `pieces/{detail,_edit_form,_override_form}.html`.
- `runs/{timeline,_polling}.html`.

Assets vendoreados en `app/static/vendor/`: `pico.min.css` (Pico 2.0.6), `htmx.min.js` (HTMX 1.9.12). CSS custom en `app/static/css/app.css`.

## Dependencies

- **Internal:** `app/api/deps.py:templates` (singleton con `Environment(autoescape=True)`), `content_piece_repo`, `agent_message_repo`, `agent_run_repo`, `client_repo`, `validate_brand_compliance`, `validate_format`, `create_agent_run_for_strategy`, `run_strategy_coordinator` (vía BackgroundTask).
- **External:** `jinja2 >= 3.1`, `python-multipart >= 0.0.9` (declarados en `pyproject.toml`).
- **Infra:** servidos por el mismo proceso uvicorn que la API JSON; no hay build de frontend.

## Quirks

### Bind a 127.0.0.1 hardcoded — la UI no tiene auth

`app/main.py:__main__` invoca `uvicorn.run(app, host="127.0.0.1", port=8000)`. Hay un escape hatch via `ALLOW_NON_LOOPBACK=1` que toma `BIND_HOST` del env, pensado para Fase 2 cuando llegue auth. Mientras tanto, la única defensa es el bind. No conviene exponerlo más allá de loopback.

Provenance: `app/main.py`, plan `docs/plans/2026-05-02-001-feat-ui-admin-fase1-plan.md` decisión #11.

### `Jinja2Templates` requiere `Environment(autoescape=True)` explícito

Por default Starlette aplica autoescape solo a `.html|.htm|.xml|.xhtml`. El singleton en `app/api/deps.py` construye un `Environment(loader=FileSystemLoader("app/templates"), autoescape=True)` y lo pasa a `Jinja2Templates(env=...)`. Esto evita que un template recién agregado con extensión distinta omita el escape. Ningún template usa `| safe`.

Provenance: `app/api/deps.py`.

### `app/db/models/__init__.py` es load-bearing

Si un nuevo modelo no se importa allí, `alembic revision --autogenerate` produce migraciones vacías. La migración `724f6c025ce0_add_content_pieces_and_agent_messages.py` se generó después de exponer `ContentPiece` y `AgentMessage` en ese módulo.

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

## Sources

- Plan: `docs/plans/2026-05-02-001-feat-ui-admin-fase1-plan.md`
- Brainstorm: `docs/brainstorms/2026-05-02-ui-admin-custom-requirements.md`
- Routers: `app/api/routes/ui/{dashboard,clients,cycles,pieces,runs,triggers}.py`
- Templates: `app/templates/`
- Assets: `app/static/vendor/{pico.min.css,htmx.min.js}`
- Schemas: `app/schemas/{piece_actions,weekly_trend}.py`
