# Acotar el sistema a Meta + reemplazar Slack por logs

**Fecha:** 2026-04-30 (refinado 2026-05-01)
**Autor:** Renzo Coronel (con asistencia de Claude)
**Estado:** Requerimientos listos para planning
**Tipo:** Recorte de alcance

## Contexto

El prototipo actual (hitos 0-10 completos, ver `docs/06-implementation-plan.md`)
integra cinco proveedores externos: Meta (orgánico + Ads), Google Ads, GA4,
Notion y Slack. Tres de ellos (Google Ads, GA4 y Slack) no son necesarios
para la operación inicial de la agencia, pero su presencia en el código:

- Suma dependencias pesadas (`google-ads`, `google-analytics-data`) y sus
  transitivas (`google-auth`, `protobuf`, `grpcio`). `httpx` y
  `facebook-business` se mantienen porque los usan Notion y Meta
  respectivamente.
- Obliga a mantener credenciales por cliente que hoy no existen y rompen
  `health/detailed` con `degraded`.
- Acopla la lógica de anomalías a un transporte concreto (Slack webhook),
  cuando el proveedor de notificaciones final todavía no está decidido.

**Posicionamiento post-recorte:** el sistema queda como herramienta
interna de la agencia para extracción, diagnóstico y reporting de Meta
(Instagram + Facebook), más calendarización de contenido cross-platform
en Notion. No es (todavía) una plataforma de marketing automation
cross-channel; las alertas operativas viven en stdout/structlog hasta
que se elija un proveedor real de notificaciones.

El objetivo del recorte: dejar el sistema **honesto sobre lo que
realmente hace hoy** sin código de plataformas no-usadas ni transportes
muertos.

## Goals

1. El sistema solo extrae, diagnostica y reporta sobre **Meta (Instagram +
   Facebook)**. Cualquier otra red queda fuera del alcance del prototipo.
2. Las notificaciones (anomalías, fallas) se emiten como **eventos
   estructurados de structlog a stdout**. Sin abstracción adicional.
   Cuando se elija un proveedor real, se introducirá el contrato en ese
   momento, con dos implementaciones reales como guía.
3. Eliminar el código y las dependencias de Google Ads, GA4 y Slack. No
   dejar archivos huérfanos ni env vars muertos.
4. Mantener intactos los flujos de Notion, el Workflow de Reportes y el
   Team de Calendarización, más allá de los puntos de contacto que
   cambian por los puntos 1-3.
5. **Eliminar el directorio `tests/` completo y `pytest`/`pytest-asyncio`/
   `pytest-cov` de `[project.optional-dependencies] dev`.** Este proyecto
   no tendrá tests unitarios.

## Non-goals

- **No** elegimos proveedor de notificaciones. La decisión se difiere; al
  no haber abstracción, no estamos comprometiendo el contrato.
- **No** introducimos `Notifier`/`Protocol`/`ABC` para notificaciones.
  YAGNI con un solo consumidor y cero implementaciones concretas
  alternativas.
- **No** abstraemos Notion ni Meta detrás de una interfaz genérica.
- **No** tocamos el modelo de agentes, prompts ni la matriz de
  diagnóstico. Aceptamos que algunas reglas de la matriz pierden señal
  sin GA4 (ej: "CTR alto + Conversion baja"); el equipo lo asume y lo
  marca en `docs/01-requirements.md`.
- **No** introducimos cola, persistencia de eventos, retries ni
  dead-letter para notificaciones. Fire-and-forget a stdout.
- **No** removemos `linkedin/tiktok/youtube/x` del *contenido textual*
  de los docs históricos; solo del código y del enum runtime.
- **No** narrow-eamos el `Platform = Literal[...]` en
  `app/core/types.py`. La asimetría con `active_platforms` es
  intencional (ver D7).

## Decisiones tomadas en el brainstorm

| # | Decisión | Razón |
|---|---|---|
| D1 | Borrar `app/services/google/` y deps `google-ads`, `google-analytics-data`. | Menor carrying cost. Se reintroduce limpio el día que se necesite. |
| D2 | Borrar `app/services/slack/` y reemplazar los 3 call-sites por `logger.warning("anomaly_alert", ...)` directo (structlog). | YAGNI: un solo consumidor, sin proveedores alternativos concretos. La abstracción se introduce el día que aparezca un segundo backend real. |
| D3 | El cron `hourly_anomaly_pass` sigue activo y emite eventos `event=anomaly_alert` a structlog. Se hace visible el riesgo de silencio operativo: WARN al startup + banner en `/health/detailed` + nota en bold en README y `.env.example`. | Mantiene la funcionalidad lista; el operador queda informado de que hoy no hay canal humano. |
| D4 | `active_platforms` queda restringido por validador Pydantic a `{"instagram", "facebook"}`. | Hace explícito el alcance; cualquier valor inválido falla al crear el cliente. |
| D5 | Notion y el Team de Calendarización se mantienen sin cambios funcionales. | Solo recortamos lo que el usuario pidió. |
| D6 | Eliminar el directorio `tests/` completo. Remover `pytest`, `pytest-asyncio`, `pytest-cov` de `pyproject.toml` y la sección `[tool.pytest.ini_options]`. | El proyecto no tendrá tests unitarios — la verificación es manual + observación en producción. |
| D7 | El `Platform = Literal[...]` en `app/core/types.py` no se toca; `ContentPiece.platform` puede seguir siendo `linkedin/tiktok/youtube/x`. La asimetría con `active_platforms` (Meta-only) es intencional: extracción/diagnóstico solo soportan Meta, pero el Team de Calendarización puede generar piezas para cualquier plataforma activa del cliente. | Recortar el Literal rompería el flujo del Team sin justificación funcional. |

## Cambios concretos (alto nivel — el "cómo" se detalla en `/ce:plan`)

### Código a eliminar

- `app/services/google/` (carpeta completa).
- `app/services/slack/` (carpeta completa).
- `tests/` (directorio completo, ver D6).
- Imports y referencias en (verificado contra el código actual):
  - `app/config.py` — settings de Google Ads, GA4, Slack
    (`GOOGLE_ADS_*`, `GA4_*`, `SLACK_*`, helper `client_slack_webhook`).
  - `app/api/routes/health.py` — usa
    `from app.services.slack.client import SlackClient` y llama
    `slack.health_check()`. Se elimina ese check; se reemplaza por el
    banner descrito en "Visibilidad del riesgo de silencio operativo".
  - `app/api/routes/triggers.py` — `POST /api/triggers/anomaly/{slug}`
    usa `async with SlackClient() as slack`. Se reemplaza por una
    llamada directa al agent (sin parámetro de transporte).
  - `app/agents/reporting/extraction_step.py` (extractores Google/GA4).
  - `app/agents/reporting/anomaly_step.py` — la firma actual es
    `run_anomaly_pass(db, client, slack: SlackClient, ...)`. Se cambia
    a `run_anomaly_pass(db, client, ...)` (sin parámetro de transporte)
    y se reemplaza `slack.send_anomaly_alert(...)` por
    `logger.warning("anomaly_alert", client_slug=..., metric=...,
    value=..., baseline=..., deviation_pct=...)`. Se actualiza la
    escritura del campo de columna (ver "Migración de schema").
  - `app/agents/reporting/workflow.py` — `_build_monthly_input` agrega
    `paid_totals` filtrando `m.platform in {'meta_ads', 'google_ads'}`
    y suma `cost_micros / 1_000_000` (métrica exclusiva de Google Ads).
    Se simplifica a `m.platform == 'meta_ads'` y se elimina la
    conversión `cost_micros`.
  - `app/jobs/anomaly_job.py` y `app/jobs/extraction_job.py` —
    eliminar instanciación de `SlackClient` y de los clientes Google;
    el agent se llama sin transporte.
  - `app/db/models/anomaly_alert.py` — la columna `notified_to_slack:
    Mapped[bool]` (NOT NULL) existe y la escriben `anomaly_step.py`
    líneas 61 y 75. Se renombra a `notified` vía Alembic
    `op.batch_alter_table` (SQLite). Ver "Migración de schema".
  - `scripts/seed_dev_data.py` — la lista `PLATFORMS = ['instagram',
    'facebook', 'tiktok']` se reduce a `['instagram', 'facebook']`.

### Visibilidad del riesgo de silencio operativo

Como `event=anomaly_alert` solo va a stdout/structlog, agregamos tres
puntos de visibilidad para que nadie asuma que el sistema "alerta":

1. **Startup WARN.** En `app/main.py` (lifespan), un
   `logger.warning("notifications_sink", channel="stdout",
   note="No human-reachable notifier configured.")` al iniciar.
2. **Banner en `/health/detailed`.** Campo nuevo en el payload:
   `"notifications": {"sink": "stdout", "warning": "no human channel"}`.
3. **README + `.env.example`.** Bloque destacado: las alertas de
   anomalías actualmente solo se loguean a stdout; nadie las verá hasta
   que se conecte un sink real. Mencionar dónde hay que tocar para
   reemplazarlo (las llamadas `logger.warning("anomaly_alert", ...)`).

### Dependencias a remover de `pyproject.toml`

- Sección `[project.dependencies]`:
  - `google-ads`
  - `google-analytics-data`
- Sección `[project.optional-dependencies] dev`:
  - `pytest`
  - `pytest-asyncio`
  - `pytest-cov`
- Overrides de mypy: entradas `google.ads.*` y `google.analytics.*` en
  `[[tool.mypy.overrides]]`.
- Sección `[tool.pytest.ini_options]` completa.

Tras `uv sync --extra dev`, `uv pip list` no debe contener:
`google-ads`, `google-analytics-data`, `google-auth-oauthlib`,
`google-api-core`, `pytest`, `pytest-asyncio`, `pytest-cov`.
**No se remueven:** `httpx` (usado por Notion y Meta), `facebook-business`,
`structlog`.

### Migración de schema

Migración Alembic con dos pasos verificados contra el código actual:

1. **Renombrar `anomaly_alerts.notified_to_slack` → `notified`.** La
   columna existe (`Boolean NOT NULL`, default `False`, creada en
   `migrations/versions/aac7e85345a0_initial_schema.py`) y la escriben
   `app/agents/reporting/anomaly_step.py:61` y `:75`. SQLite no soporta
   `ALTER COLUMN`, así que se usa
   `op.batch_alter_table('anomaly_alerts')` con
   `batch_op.alter_column('notified_to_slack', new_column_name='notified')`.
   Las dos escrituras en `anomaly_step.py` se actualizan al nuevo
   nombre.

2. **Backfill de `clients.active_platforms`.** La columna es JSON sin
   constraint a nivel DB. La seed actual escribe `['instagram',
   'facebook', 'tiktok']` y puede haber filas con valores fuera del
   nuevo allow-list. La migración lee cada fila, filtra
   `active_platforms` a `{'instagram', 'facebook'}`, loguea las
   plataformas descartadas y escribe el resultado. Sin este backfill,
   las filas existentes pasan validación al leer pero rompen al
   actualizar.

   Política para `platform_metrics` con `platform` fuera del allow-list
   (filas históricas con `'google_ads'`, `'ga4'`, `'tiktok'`, etc.):
   se conservan como histórico, pero `_build_monthly_input` ignora
   cualquier `platform` distinta de `'meta_ads'` para que las
   agregaciones no mezclen datos legacy.

`platform_metrics` no requiere cambios de columnas (el modelo es
genérico `platform/metric_name`).

`clients.active_platforms` se valida a nivel aplicación con un
validator Pydantic en `app/schemas/client.py`; no hay constraint DB
porque SQLite no soporta CHECK contra una lista de strings de un JSON.

### `.env.example`

- Quitar `GOOGLE_ADS_*`, `GA4_*`, `SLACK_*`. Mantener `META_*`,
  `NOTION_*`, `ANTHROPIC_API_KEY`.
- Agregar nota destacada: las alertas de anomalías hoy van solo a
  stdout. No hay canal humano configurado.

### Documentación

- Actualizar `README.md`:
  - Tabla de variables por cliente (solo Meta).
  - Sección "Cómo agregar un cliente nuevo".
  - Sección "Cron schedules" (la frase "notifica a Slack" pasa a
    "emite evento `anomaly_alert` a structlog").
  - Bloque destacado: "El proyecto no tiene tests unitarios. La
    validación es manual + observación en producción."
  - Troubleshooting (sacar referencias a Google Ads y Slack).
- Actualizar `docs/02-integrations.md` y `docs/03-data-model.md` para
  reflejar el alcance Meta-only.
- Anotar en `docs/01-requirements.md` que las plataformas activas hoy
  son solo IG/FB y que ciertas reglas de la matriz de diagnóstico
  ("CTR alto + Conversion baja", anomalías de CPL absoluto) no
  producen señal sin GA4; el resto sí. Quedan como referencia para
  cuando vuelva la fuente.

### Qué preservamos para abaratar la reintroducción de Google/GA4

Para no encarecer la decisión cuando aparezca el primer cliente que
necesite atribución cross-channel, mantenemos:

- El esquema genérico `platform_metrics(platform, metric_name,
  metric_value, ...)`. Reintroducir Google solo requiere insertar filas
  nuevas; no hay migración de tabla.
- La forma del Workflow de Reportes (extracción → diagnóstico →
  órdenes → draft) y la matriz de diagnóstico íntegra. Las reglas que
  requieren GA4 vuelven a producir señal automáticamente cuando vuelva
  la fuente.
- El patrón de credenciales por cliente (`META_*_{SLUG_UPPER}`) y la
  sección de health-check de integraciones. Reintroducir Google es:
  agregar deps, reescribir `app/services/google/`, reactivar env vars
  y agregar el check.

Lo que **no** preservamos: los clientes Python específicos
(`ads_client.py`, `ga4_client.py`) ni la rama de `_extract_meta` para
Google. El cliente nuevo se reescribe contra la API vigente del
momento.

## Criterios de aceptación

1. Tras `uv sync --extra dev`, `uv pip list` no contiene `google-ads`,
   `google-analytics-data`, `google-auth-oauthlib`, `google-api-core`,
   `pytest`, `pytest-asyncio`, ni `pytest-cov`. `uv run mypy app/` pasa
   sin overrides para módulos eliminados.
2. `grep -r --include='*.py' -E 'from app\.services\.(google|slack)|google_ads|GA4|GoogleAds|SlackClient|SLACK_WEBHOOK|cost_micros' app/`
   no devuelve resultados. La única mención permitida de `slack` queda
   en `migrations/` y en `docs/` (notas históricas).
3. `uv run alembic upgrade head` aplica limpio en una DB nueva **y**
   sobre una DB seedeada con la versión anterior (con `'tiktok'` en
   `active_platforms` y `notified_to_slack` en `anomaly_alerts`); el
   backfill normaliza filas y loguea las plataformas descartadas.
4. `curl localhost:8000/health/detailed` no menciona `google` ni
   `slack`; `meta` y `notion` siguen reportando; aparece
   `notifications: {"sink": "stdout", "warning": "no human channel"}`.
5. `POST /api/clients/` con `active_platforms: ["instagram", "tiktok"]`
   falla con 422. Una DB con clientes pre-existentes con `'tiktok'` en
   su `active_platforms` puede leerse vía `GET /api/clients/` tras la
   migración.
6. Disparar `POST /api/triggers/anomaly/{slug}` con datos que generan
   alerta produce un log estructurado (`event=anomaly_alert`) en
   stdout, escribe `notified=True` en la tabla, y no hay rastros de
   Slack en el código ejecutado. El Workflow de Reportes (`POST
   /api/triggers/workflow/{slug}`) ejecuta sin referenciar Google
   Ads/GA4; filas históricas con `platform='google_ads'` no contaminan
   los `paid_totals`.

## Preguntas abiertas (para resolver en planning)

1. ¿Cómo se refactoriza la inyección del agent en los jobs de
   APScheduler? Hoy `run_anomaly_job` instancia `SlackClient`
   localmente; al sacarlo, el job queda como llamada directa al agent.
   Verificar si hay otro estado que se inyecte (DB session, etc.).
2. ¿`META_FB_PAGE_ID_*` y `META_IG_ACCOUNT_ID_*` se mantienen
   independientes o se consolidan? (Probablemente quedan como están;
   confirmar en planning.)
