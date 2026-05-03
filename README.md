# Agno Marketing

Sistema multi-agente con [Agno](https://www.agno.com/) sobre Claude `claude-opus-4-7` que genera la grilla quincenal de contenido para una agencia de marketing digital.

**Alcance actual:** generación de grilla de contenido. Brand Vault + OKRs + plan contratado (`ServicePlan`) + fechas comerciales + tendencias → grilla calendarizada según `format_mix` del plan, lista en Notion como `borrador_ia` para aprobación humana.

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
| GET | `/clients/{slug}/runs` | Listado de runs por cliente |
| GET | `/service-plans` | Listado de planes contratados |
| GET | `/service-plans/new`, POST `/service-plans` | Crear un plan |
| GET/POST | `/service-plans/{slug}/edit` | Editar un plan |

La UI se sirve desde el mismo proceso `uvicorn`: Jinja2 + HTMX + Pico.css vendoreado en `app/static/vendor/`. **Sin auth, sin RBAC, sin CSRF**: la única defensa es el bind a `127.0.0.1` (forzado en `app/main.py:__main__`). El escape hatch es `ALLOW_NON_LOOPBACK=1`. Auth single-user llega en Fase 2.

## Disparo de la generación de grilla

No hay scheduler. La generación se dispara manualmente desde la UI:

- Botón **"Generar grilla a todos los clientes activos"** en el dashboard (`/`) — itera todos los clientes activos y dispara un run por cada uno (saltea los que tengan run en curso ≤30 min).
- Trigger per-cliente desde `/clients/{slug}` (con weekly_trends, commercial_dates, cycle_focus, cycle_pillars opcionales).
- API: `POST /api/triggers/generate-cycle/{slug}`.

## Cómo agregar un cliente nuevo

1. Asegurarse de tener un `ServicePlan` activo. Si no hay, crear uno desde la UI en `/service-plans/new` (define `format_mix` `{plataforma: {formato: cantidad}}` y si incluye copy o no).
2. Crear el Brand Vault en `brand_vaults/{slug}.md` siguiendo el Anexo A del protocolo.
3. Indexar el Brand Vault en LanceDB:
   ```bash
   uv run python -m scripts.index_brand_vault --client {slug}
   ```
4. Crear el cliente en la DB (vía API), referenciando el `service_plan_id`:
   ```bash
   curl -X POST localhost:8000/api/clients/ \
     -H "Content-Type: application/json" \
     -d '{
       "slug": "adidas",
       "name": "Adidas",
       "notion_page_id": "<id de la página de Notion del cliente>",
       "service_plan_id": 1
     }'
   ```
5. Verificar: `curl localhost:8000/health/detailed`.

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
- **Cross-platform real**: el `Platform` literal ya admite Instagram, Facebook, LinkedIn, TikTok, YouTube y X. Cualquier `ServicePlan` creado desde `/service-plans` puede usarlas en su `format_mix`. Para activar publicación/extracción contra una plataforma nueva, agregar el cliente HTTP correspondiente en `app/services/`.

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

- **`ServicePlan` como contrato comercial:** cada cliente tiene un `service_plan_id` (NOT NULL). El plan dicta plataformas + formatos + cantidad por ciclo (matriz `format_mix`) y si incluye Copy Generator (`includes_copy`). Las columnas legacy `clients.active_platforms` y `clients.pillars` se removieron en la migración `a1b2c3d4e5f6` — la noción de "distribución estratégica por pilares" se reintroducirá como input por ciclo (`cycle_focus`, pendiente).
- **Tablas vivas en SQLite (nuestras):** `clients`, `service_plans`, `okrs`, `content_cycles`, `content_pieces`, `agent_runs`, `brand_vaults`, `brand_vault_versions`, `brand_vault_edits`, `prompts`, `prompt_versions`, `app_settings`. **Agno-managed** (en el mismo file): `agno_sessions`, `agno_schema_versions`. Sin tablas de reporting.
- **Pipeline:** `agno.workflow.Workflow` declarativo (`app/workflows/content_workflow.py`) con 5 agentes Agno (Context Analyst → Ideator → Calendarizer → Copy Batch Generator → Copy Generator retry) + executors Python (`app/workflows/executors.py`) + Loop/Condition nativos. El copy se produce primero en un batch coherente (1 LLM call con toda la quincena) y solo las piezas que fallan validación entran al Loop `retry_failed_pieces` granular per-pieza. Reemplaza al ex orquestador procedural `strategy_coordinator.py` y al hand-rolled `RunContext`/`run_steps`/`agent_messages`.
- **Servicios externos:** solo Notion. No hay cliente Meta, ni Google Ads, ni GA4, ni Slack en `app/services/`.
- **Notificaciones:** no hay canal humano. Los `agent_runs` y los logs `structlog` (JSON a stdout) son el único registro.
- **Prompts versionados:** cinco archivos en `prompts/content/` (`context_analyst.md`, `ideator.md`, `calendarizer.md`, `copy_batch_generator.md`, `copy_generator.md`). No hay prompts de reporting. La seed (`seed_prompts_if_empty`) es **aditiva**: importa de disco solo los `.md` que aún no estén en DB, así agregar un agente nuevo es: agregás el archivo + reiniciás.
- **Sin tests unitarios:** la verificación es `mypy --strict` + `ruff` + `curl` + lectura de logs.
