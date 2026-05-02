# Agno Marketing

Sistema multi-agente con [Agno](https://www.agno.com/) sobre Claude `claude-opus-4-7` que genera la grilla quincenal de contenido para una agencia de marketing digital.

**Alcance actual:** generación de grilla de contenido. Brand Vault + OKRs + fechas comerciales + tendencias → 15-30 piezas listas en Notion como `borrador_ia` para aprobación humana.

## Setup local

```bash
uv sync --extra dev
cp .env.example .env                  # completar credenciales
mkdir -p data
uv run alembic upgrade head           # crear schema
uv run python -m scripts.seed_dev_data  # cliente Nike sintético
uv run uvicorn app.main:app --reload --host 127.0.0.1
```

`curl localhost:8000/health` debe retornar `{"status":"ok"}`.

> **⚠️ Bind a loopback obligatorio.** El bloque `__main__` de `app/main.py` fuerza `host=127.0.0.1`. Para exponer el server fuera de loopback hay que setear `ALLOW_NON_LOOPBACK=1` (escape hatch documentado: la UI custom no tiene auth y depende del bind como única defensa). La auth single-user llega en Fase 2.

## Endpoints

### JSON API

| Método | Path | Descripción |
|---|---|---|
| GET | `/health` | Health básico |
| GET | `/health/detailed` | Estado por integración (Notion, DB) |
| GET | `/api/clients/` | Lista clientes activos |
| GET | `/api/clients/{slug}` | Detalle de cliente |
| POST | `/api/clients/` | Crear cliente |
| POST | `/api/triggers/generate-cycle/{slug}` | Generar grilla quincenal |

### UI administrativa (Fase 1)

| Método | Path | Descripción |
|---|---|---|
| GET | `/` | Dashboard: clientes activos con conteos |
| GET | `/clients/{slug}` | Cycles del cliente + form de trigger manual |
| GET | `/clients/{slug}/cycles/{id}` | Tabla de piezas + runs recientes |
| GET | `/pieces/{id}` | Detalle de pieza (HITL) |
| POST | `/pieces/{id}/approve-override` | Aprobar pese a violaciones (razón 20–500 chars) |
| POST | `/pieces/{id}/edit` | Editar contenido y re-validar |
| POST | `/clients/{slug}/generate` | Disparar cycle (BackgroundTask + HTMX polling) |
| GET | `/api/runs/{run_id}/status?slug={slug}` | Polling partial del run |
| GET | `/runs/{run_id}/timeline` | Timeline de mensajes entre agentes |

La UI se sirve desde el mismo proceso `uvicorn`: Jinja2 + HTMX + Pico.css vendoreado en `app/static/vendor/`. **Sin auth, sin RBAC, sin CSRF**: la única defensa es el bind a `127.0.0.1` (forzado en `app/main.py:__main__`). El escape hatch es `ALLOW_NON_LOOPBACK=1`. Auth single-user llega en Fase 2.

## Cron schedules

| Job | Cuándo | Qué hace |
|---|---|---|
| `biweekly_cycle_generation` | Día 1 y 16, 07:00 | Genera grilla quincenal en Notion |

## Cómo agregar un cliente nuevo

1. Crear el Brand Vault en `brand_vaults/{slug}.md` siguiendo el Anexo A del protocolo.
2. Indexar el Brand Vault en LanceDB:
   ```bash
   uv run python -m scripts.index_brand_vault --client {slug}
   ```
3. Crear el cliente en la DB (vía API):
   ```bash
   curl -X POST localhost:8000/api/clients/ \
     -H "Content-Type: application/json" \
     -d '{
       "slug": "adidas",
       "name": "Adidas",
       "notion_page_id": "<id de la página de Notion del cliente>",
       "active_platforms": ["instagram","facebook"],
       "pillars": {"educativo":0.4,"venta":0.3,"comunidad":0.2,"autoridad":0.1}
     }'
   ```
4. Verificar: `curl localhost:8000/health/detailed`.

## Comandos útiles

```bash
uv run mypy app/                                 # type-check estricto
uv run ruff check app/ scripts/                  # lint
uv run alembic revision --autogenerate -m "..."  # nueva migración
uv run python -m scripts.index_brand_vault --client nike
```

## Arquitectura por capas

```
api/  →  agents/  →  tools/  →  services/ + validators/ + db/repositories/
                              ↓
                              schemas/ (DTOs entre capas)
```

Las capas se respetan estrictamente. Nadie las salta.

## Troubleshooting

- **`/health/detailed` reporta `degraded`**: Notion no tiene credenciales válidas. Revisar el campo `error` del check.
- **`alembic upgrade head` falla**: borrar `data/app.db` y `migrations/versions/__pycache__/` y reintentar.
- **`scripts.index_brand_vault` no encuentra `brand_vaults/{slug}.md`**: el Brand Vault no fue creado o el path no respeta el slug.

## Roadmap (no implementado)

Funcionalidad pendiente para iteraciones futuras. No está en el código:

### Workflow de Reportes
- **Extracción de métricas de plataformas** (Meta Ads + Instagram/Facebook Insights) a tabla `platform_metrics`. Cron diario 04:00.
- **Diagnóstico semanal** vía LLM aplicando la matriz de la Fase 6.1 del protocolo (Hook Rate, Hold Rate, CTR/Conversion, Engagement, Reach, Saves/Shares). Output: `Diagnosis` con `findings`, `top_performers`, `bottom_performers`. Cron lunes 06:00.
- **Generación de Creative Orders** (output del diagnóstico) que luego alimentan al Strategy Coordinator del próximo ciclo. Persistencia en Notion + tabla `creative_orders`.
- **Reporte mensual draft** en Markdown con la plantilla de Fase 7.1. Cron día 1 del mes 08:00.
- **Detección de anomalías** sobre métricas en tiempo real (CPL +50%, Reach -30% día/día, CTR -40%, comentarios negativos). Cron horario.
- **Métrica del loop de feedback** (`% de creative_orders aplicadas en ≤15 días`) como endpoint `/api/metrics/feedback-loop/{slug}`.

### Integraciones / canales
- **Sink humano para alertas** (Slack u otro): hoy las anomalías quedarían en stdout. Diseñar como interface intercambiable.
- **Publicación automática** (Metricool, Later) para evitar el paso manual desde Notion.
- **Webhooks de Notion** para reaccionar a aprobaciones humanas en tiempo real (hoy es pull por cron).
- **Generación de Slides / Canva** del reporte mensual.

### Plataformas
- **Cross-platform real**: el Grid Planner y Copy Generator ya soportan en sus prompts Instagram, Facebook, LinkedIn, TikTok, YouTube y X, pero el validador de creación de cliente (`app/schemas/client.py:_only_meta_platforms`) hoy acepta solo `{instagram, facebook}`. Para activar más plataformas: ampliar `ALLOWED_PLATFORMS` y agregar el cliente HTTP correspondiente en `app/services/`.

### Plataforma / operación
- **Tests unitarios** sobre `validators/` y `knowledge/` (las reglas duras y los parsers son los candidatos naturales).
- **CI/CD** con typecheck + lint + smoke test del bootstrap.
- **Vault de secretos** real (hoy `.env` plano).
- **RBAC y multi-tenancy estricto**.
- **Auditoría inmutable** (hoy se escribe a `agent_runs` pero la tabla es mutable).
- **Evals automatizados** de los agentes (correr corpus de inputs + comparar outputs vs golden set).
- **UI custom** (hoy se asume AgentOS UI default).

## Modificaciones recientes al schema y al alcance

Estado actual del proyecto, para que cualquiera que llegue al repo entienda qué hay y qué no:

- **Solo Meta en clientes:** `active_platforms` valida contra `{instagram, facebook}` en la creación. Plataformas adicionales se rechazan con 422.
- **Tablas vivas en SQLite:** `clients`, `okrs`, `content_cycles`, `agent_runs`. Una sola migración baseline, sin tablas de reporting.
- **Servicios externos:** solo Notion. No hay cliente Meta, ni Google Ads, ni GA4, ni Slack en `app/services/`.
- **Notificaciones:** no hay canal humano. Los `agent_runs` y los logs `structlog` (JSON a stdout) son el único registro.
- **Prompts versionados:** tres archivos en `prompts/content/` (`strategy_coordinator.md`, `grid_planner.md`, `copy_generator.md`). No hay prompts de reporting.
- **Sin tests unitarios:** la verificación es `mypy --strict` + `ruff` + `curl` + lectura de logs.
