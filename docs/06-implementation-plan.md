# 06 - Plan de Implementación

Orden de construcción incremental con criterios de aceptación por hito. Pensado para que Claude Code pueda ejecutar fase por fase y validar antes de avanzar.

> **Estado actual:** Hitos 0-10 completados. Posteriormente se aplicó el
> recorte de alcance: solo Meta (Instagram + Facebook), sin verificación
> automatizada de código, alertas operativas a structlog/stdout.

## Filosofía

- Cada hito termina en algo ejecutable y testeable.
- No se avanza al siguiente hito hasta que el actual cumple sus criterios.
- Los hitos están ordenados por dependencias técnicas, no por valor de negocio.
- El cliente real (con datos reales) entra recién en el Hito 6.

## Hito 0 — Bootstrap del Proyecto

**Objetivo:** que `uv run uvicorn app.main:app` levante sin errores con `/health` respondiendo 200.

**Tareas:**
1. Crear estructura de carpetas según `04-project-structure.md`.
2. `pyproject.toml` con todas las deps.
3. `.env.example` con todas las variables documentadas.
4. `.gitignore` que excluya: `.env`, `data/`, `secrets/`, `reports/`, `__pycache__/`, `.venv/`.
5. `app/config.py` con `Settings` cargando vars básicas.
6. `app/core/logging.py` con setup de structlog.
7. `app/core/exceptions.py` con las excepciones custom.
8. `app/main.py` con FastAPI app mínima + ruta `/health`.
9. `app/db/base.py`, `app/db/session.py` con setup SQLAlchemy.
10. Alembic init y primera migration vacía.
11. Configurar `ruff` y `mypy` en `pyproject.toml`.

**Criterios de aceptación:**
- [ ] `uvicorn app.main:app` levanta sin errores.
- [ ] `curl localhost:8000/health` retorna `{"status": "ok"}`.
- [ ] `mypy app/` pasa sin errores.
- [ ] `ruff check app/` pasa sin warnings.

## Hito 1 — Modelo de Datos y Migraciones

**Objetivo:** todas las tablas creadas y poblables con datos sintéticos.

**Tareas:**
1. Crear todos los modelos SQLAlchemy en `app/db/models/` según `03-data-model.md`.
2. Generar migration con `alembic revision --autogenerate -m "initial schema"`.
3. Aplicar migration: `alembic upgrade head`.
4. Crear `app/db/repositories/` con CRUDs básicos:
   - `client_repo.py`: get_by_slug, list_active, create.
   - `metric_repo.py`: bulk_insert, get_by_period, get_baseline.
   - `creative_order_repo.py`: create, list_pending, mark_applied.
   - `agent_run_repo.py`: create, mark_finished, mark_failed.
5. Crear schemas Pydantic en `app/schemas/`.
6. Script `scripts/seed_dev_data.py` que inserta:
   - Cliente "nike" con plataformas ig+fb.
   - 3 OKRs activos para Nike.
   - 30 días de métricas sintéticas para los pilares.

**Criterios de aceptación:**
- [ ] `alembic upgrade head` ejecuta sin errores.
- [ ] `python -m scripts.seed_dev_data` puebla la DB.
- [ ] Inspección con `sqlite3 data/app.db ".tables"` muestra todas las tablas esperadas.

## Hito 2 — Validators (Reglas Duras)

**Objetivo:** todas las funciones puras de validación implementadas y testeadas. Sin LLM aún.

**Tareas:**
1. `app/validators/format_validator.py`: validación de límites por plataforma + naming convention.
2. `app/validators/brand_compliance.py`: validación contra reglas extraídas del Brand Vault.
3. `app/validators/naming_parser.py`: parser de naming convention (descomposición y validación).
4. `app/validators/anomaly_detector.py`: detección de anomalías con reglas duras.
5. `app/knowledge/brand_vault_parser.py`: parser de Markdown del Brand Vault → estructura tipada.

**Criterios de aceptación:**
- [ ] El Brand Vault de ejemplo parsea sin errores y produce las estructuras esperadas.

## Hito 3 — Services (Clientes de APIs Externas)

**Objetivo:** todos los services implementados con mock + integración con sandboxes/datos reales (sin agentes todavía).

**Tareas:**
1. `services/notion/client.py` + `databases.py`: wrapper de notion-client con métodos para cada DB.
2. `services/meta/client.py` + `insights.py` + `ads.py` + `metrics_calculator.py`.
3. Cada service tiene un método `health_check()` que valida que sus credenciales funcionan.
4. `/health/detailed` corre todos los `health_check`.

**Criterios de aceptación:**
- [ ] `curl localhost:8000/health/detailed` reporta OK para cada servicio.
- [ ] Errores de auth se reportan claramente (qué variable falta, qué endpoint falló).
- [ ] Rate limits manejados (al menos backoff implementado).

## Hito 4 — Knowledge Base (LanceDB + Brand Vaults)

**Objetivo:** indexar Brand Vaults y poder hacer retrieval semántico.

**Tareas:**
1. `app/knowledge/vault_indexer.py`: lee Brand Vault Markdown, lo parsea, chunks por sección, genera embeddings, persiste en LanceDB.
2. `app/knowledge/retriever.py`: dado un client_slug y una query, retorna top_k chunks relevantes.
3. CLI: `scripts/index_brand_vault.py --client nike` que indexa el Brand Vault del cliente.

**Criterios de aceptación:**
- [ ] Indexar Nike toma < 30 segundos.
- [ ] Una query de prueba ("¿cómo es el tono?") retorna chunks de la sección Voz y Tono.
- [ ] Re-indexar es idempotente (no duplica).

## Hito 5 — Workflow de Reportes (sin LLM)

**Objetivo:** correr la extracción + detección de anomalías end-to-end con datos reales, sin agentes LLM aún.

**Tareas:**
1. `app/agents/reporting/extraction_step.py`: función async que extrae datos de Meta para un cliente.
2. `app/agents/reporting/anomaly_step.py`: función que aplica reglas y emite eventos `anomaly_alert` a structlog.
3. `app/jobs/extraction_job.py`: scheduler diario.
4. `app/jobs/anomaly_job.py`: scheduler horario.
5. `app/jobs/scheduler.py`: setup APScheduler.
6. Endpoint manual `/api/triggers/extract/{client_slug}` para disparar a mano.

**Criterios de aceptación:**
- [ ] Trigger manual extrae datos de Nike y los persiste en `platform_metrics`.
- [ ] Si una métrica anómala se inyecta a mano (vía SQL), el anomaly_job emite `event=anomaly_alert` a stdout.
- [ ] Logs estructurados con `agent_run` correctamente registrado.

## Hito 6 — Diagnosis Agent (primer agente con LLM)

**Objetivo:** el primer agente Agno funcional que produce un diagnóstico real.

**Tareas:**
1. `app/agents/reporting/diagnosis_agent.py`: agente Agno con tools y prompt.
2. `prompts/reporting/diagnosis.md`: prompt completo según `05-agents-spec.md`.
3. `app/tools/brand_vault_tools.py`: tool `get_brand_vault_context`.
4. `app/tools/metrics_tools.py`: tool `get_historical_baseline`.
5. Endpoint `/api/triggers/diagnose/{client_slug}` que ejecuta el agente.
6. Validación: el output cumple el schema `Diagnosis`.

**Criterios de aceptación:**
- [ ] Trigger manual produce un Diagnosis válido para Nike con datos reales del cliente.
- [ ] El diagnóstico se ve en AgentOS UI con tracing completo.
- [ ] El Diagnosis se persiste como página en Notion (DB de Feedback Log).
- [ ] Costo de la corrida loggeado en `agent_runs`.

## Hito 7 — Workflow Completo de Reportes

**Objetivo:** workflow Agno completo: extracción → diagnóstico → órdenes creativas → reporte mensual.

**Tareas:**
1. `app/agents/reporting/creative_orders_agent.py` + prompt.
2. `app/agents/reporting/monthly_report_agent.py` + prompt.
3. `app/agents/reporting/workflow.py`: composición Workflow de Agno.
4. `app/jobs/diagnosis_job.py`: cron lunes 6 AM.
5. `app/jobs/monthly_report_job.py`: cron día 1 del mes.
6. Validación de schemas en cada output.
7. Persistencia de creative_orders en Notion + DB local.

**Criterios de aceptación:**
- [ ] Trigger manual del workflow corre las 4 etapas sin errores.
- [ ] Las creative_orders aparecen en Notion con todos los campos.
- [ ] El reporte mensual se genera como `.md` con la estructura obligatoria.
- [ ] El workflow completo se ve en AgentOS UI con cada paso trazado.

## Hito 8 — Team de Calendarización

**Objetivo:** Team Agno completo generando grilla quincenal validada.

**Tareas:**
1. `app/agents/content/grid_planner.py` + prompt.
2. `app/agents/content/copy_generator.py` + prompt.
3. `app/agents/content/strategy_coordinator.py` + prompt.
4. `app/agents/content/team.py`: composición Team Agno.
5. Wrapping de validators (`brand_compliance`, `format_validator`) como tools del Coordinator.
6. Algoritmo de retry con feedback en el Coordinator.
7. `app/jobs/cycle_generation_job.py`: cron quincenal.
8. Endpoint manual `/api/triggers/generate-cycle/{client_slug}`.
9. Persistencia de la grilla completa en Notion DB de Grilla.

**Criterios de aceptación:**
- [ ] Trigger manual genera grilla de 15 días para Nike.
- [ ] Distribución por pilares respeta ±10% del target del Brand Vault.
- [ ] Todas las piezas válidas tienen estado `borrador_ia` en Notion.
- [ ] Las que fallan validación 2 veces quedan como `requiere_revision_manual`.
- [ ] Cada pieza respeta límites de plataforma.
- [ ] Evento `cycle_generated` emitido a structlog cuando termina.

## Hito 9 — Loop de Feedback

**Objetivo:** las creative_orders del Workflow de Reportes se consumen automáticamente por el Team de Calendarización.

**Tareas:**
1. Modificar `strategy_coordinator.py` para cargar `creative_orders` con status `pending`.
2. Modificar `creative_orders_agent.py` para no duplicar órdenes pendientes.
3. Cuando una orden se incorpora a un ciclo, marcar `status=applied` y `applied_in_cycle_id`.
4. Métrica de éxito del loop: % de órdenes aplicadas en ≤ 15 días.
5. Endpoint `/api/metrics/feedback-loop/{client_slug}` que reporta esa métrica.

**Criterios de aceptación:**
- [ ] Generar diagnóstico → genera 3 creative_orders pending.
- [ ] Generar ciclo → consume las 3 órdenes y las marca como applied.
- [ ] Endpoint reporta 100% de aplicación.

## Hito 10 — Hardening del Prototipo

**Objetivo:** que el prototipo sea operable día a día por el equipo.

**Tareas:**
1. Logging completo: cada agent_run con input_hash, output_hash, tokens, costo.
2. Endpoints CRUD básicos para `clients` desde la API.
3. Documentación de `README.md` final con: cómo levantar, cómo agregar un cliente nuevo, cómo agregar un Brand Vault, troubleshooting.
4. Página de health detallada `/health/detailed` que reporta estado de cada integración.
5. Validar que todos los `agent_runs` se ven en AgentOS UI con metadata útil.

**Criterios de aceptación:**
- [ ] Un nuevo cliente se puede agregar siguiendo el README sin tocar código (excepto agregar vars al `.env`).
- [ ] El equipo puede ver costo total del mes por cliente vía endpoint.
- [ ] Si una integración cae, `/health/detailed` lo reporta y AgentOS UI sigue funcionando.

## Notas para Claude Code

### Cómo abordar cada hito

Cuando construyas un hito:

1. Lee primero los documentos referenciados en el hito.
2. Lista los archivos a crear/modificar antes de empezar.
3. Construí en orden: schemas → repositorios → services → validators → tools → agentes → endpoints → jobs.
4. Después de cada archivo significativo, corré `mypy` y `ruff` y resolvé issues.
5. Después de cada hito, corré los tests del hito.
6. Si un test falla por una decisión de diseño que no estaba en la spec, parar y consultar antes de improvisar.

### Manejo de ambigüedades

Si encontrás algo no especificado:

- Si es un detalle menor (orden de campos en un dict, nombre de variable interna), decidí siguiendo las convenciones existentes.
- Si es una decisión arquitectural (cómo manejar un caso edge, qué pasa si un servicio externo está caído), parar y preguntar.
- Nunca inventar funcionalidad no especificada. Es mejor un sistema con menos features pero coherente, que uno con features extra que rompen el diseño.

### Después del Hito 10

El prototipo está listo. Lo que sigue (CI/CD, deployment, multi-tenancy estricto, evals automatizados) lo gestiona el desarrollador a su ritmo y NO es parte de esta especificación.
