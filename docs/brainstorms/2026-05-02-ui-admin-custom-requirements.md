# UI administrativa custom (Jinja2 + HTMX) sobre el monolito FastAPI

**Fecha:** 2026-05-02
**Autor:** Renzo Coronel (con asistencia de Claude)
**Estado:** Requirements listos para planning
**Tipo:** Feature nueva — superficie de administración

## Contexto

Hoy el sistema corre como una API FastAPI sin frontend propio. El equipo de la
agencia interactúa con él de tres maneras:

- `curl` contra `/api/clients/*` y `/api/triggers/generate-cycle/{slug}` para
  smoke tests.
- Edición directa de archivos en `brand_vaults/{slug}.md` y `prompts/content/*.md`.
- Lectura de logs `structlog` y de la tabla `agent_runs` para auditar runs.

Esto bloquea el uso por gente no-técnica, hace tedioso operar múltiples clientes
y desincentiva tocar prompts. El bloqueante operativo más pesado: cuando el cron
biweekly genera piezas que fallan validación 2 veces y caen en
`requires_manual_review`, la única vía para aprobar/corregirlas es SQL directo.

La UI custom resuelve ese bloqueante primero (Fase 1) y después amplía a CRUD,
editor de prompts, brand vault editor y trigger UI completa (Fase 2). Todo
server-rendered con Jinja2 + HTMX en el mismo proceso FastAPI.

## Decisiones load-bearing

| # | Decisión | Elegido | Implicancia |
|---|---|---|---|
| 1 | Estructura del orquestador | **Procedural se mantiene.** No se migra a Agno `Team` ni a `Workflow`. | El retry-with-feedback per pieza queda en código Python como hoy. Cuando se sumen 3+ agentes nuevos del roadmap, reevaluar (ver "Aceptado como deuda"). |
| 2 | Stack frontend | **Jinja2 + HTMX + Pico.css** (vendoreados local en `app/static/`). | Server-rendered en el mismo proceso FastAPI. Sin Node, sin build, sin SPA. |
| 3 | `ContentPiece` persistido | **Sí, prerequisito del MVP.** | Nuevo modelo SQLAlchemy + migración + repositorio + refactor del coordinator para escribir cada pieza al cerrar su loop (commit per pieza, no batch al final). |
| 4 | Tendencias / community signals | **No tabla `trends`. Campo opcional `weekly_trends_json` en el form de F1.R4** validado contra schema Pydantic. | El trigger HTTP parsea y valida el JSON antes de pasarlo a `run_strategy_coordinator.weekly_trends`. Sin CRUD, sin migración. |
| 5 | Visualización de mensajes entre agentes | **Vista custom propia en Jinja, alimentada por una tabla `agent_messages` que el coordinator escribe en cada `Agent.arun()`.** AgentOS UI / agent-ui no se usa. | Persistimos input/output por step + métricas (`RunResponse.metrics` → tokens/cost). Cero dependencia de SaaS externos, cero build de Next.js, cero Docker compose. La UI muestra timeline de cada run con tokens/costo por agente. |
| 6 | MVP de Fase 1 | **R1 (persistencia ContentPiece) + R2 (persistencia AgentMessage + vista de timeline) + R3 (HITL aprobar/editar) + R4 (trigger mínimo).** Sin auth. R5 (CRUD clientes), R6 (Brand Vault editor), R7 (prompts editor SQLite), R8 (trigger UI completo), R9 (auth) van a Fase 2. | Ataca el bloqueante operativo (HITL del cron biweekly) y entrega la auditoría que reemplaza a AgentOS UI. |
| 7 | Source of truth de prompts (Fase 2) | **SQLite como source of truth.** Nueva tabla `prompts(name PK, content TEXT, version INT, updated_at)`. `load_prompt(name, db)` lee de DB. Función `seed_prompts_if_empty()` corre al startup: si la tabla está vacía, importa los `.md` actuales. Después del primer arranque, los `.md` en git son ficción versionada — los cambios se hacen vía UI. | Drift dev/prod imposible para ediciones via UI. El trade-off conocido: editar el `.md` en git tras el seed inicial no tiene efecto; quien necesite cambiarlo desde código debe truncar la tabla `prompts` y re-seed. |
| 8 | Override de validación humana | **Estado explícito `aprobado_con_override` con razón obligatoria.** `PieceStatus` se amplía con este valor. `manual_override_reason TEXT NOT NULL` (mín 20 chars, máx 500), `overridden_violations JSONB`, y `validators_rules_hash` (hash de brand_rules + naming + platform_limits al momento del override) en `ContentPiece`. La hard rule de CLAUDE.md se actualiza a *"Every ContentPiece pasa validators o tiene override registrado con razón y rules_hash"*. | Aprobar una pieza inválida queda permitido pero auditado. El `rules_hash` permite detectar override stale cuando las reglas cambian: si el hash actual difiere del de la pieza, la UI muestra warning. |
| 9 | Mapeo a Notion (Fase 2) | **Agregar `aprobado_con_override` al ENUM de `PieceStatus` y a Notion DB Grilla.** | Mapeo 1:1 entre código y Notion. Coordinación con el dueño de la Notion DB requerida antes de cablear el sync. |
| 10 | Sync a Notion | **MVP local-only.** El cron biweekly hoy no escribe a Notion (helper existe, no cableado). El MVP entrega HITL sobre SQLite. El sync efectivo a Notion es Fase 2. | Documenta honestamente que el MVP no resuelve el flujo end-to-end del equipo (que opera en Notion); resuelve la deuda interna de "no se puede aprobar piezas inválidas sin SQL directo". |
| 11 | Exposición de red MVP | **Bind obligatorio a `127.0.0.1`.** Hard requirement. | Sin auth, la única protección es no escuchar fuera de loopback. `app/main.py` lo fuerza, no se delega al usuario. Cualquier exposición externa requiere implementar Fase 2 auth primero. |
| 12 | Flujo de "Editar manualmente" | **Solo campos LLM-generados son editables**: `copy`, `cta`, `hashtags`, `design_notes`. Los campos estructurales (`date`, `platform`, `pillar`, `format`, `theme`) NO se editan desde la UI. | Errores estructurales del Grid Planner requieren regenerar el cycle. Esto es non-goal explícito; no inflar la UI con un editor de skeletons. |

## Goals

### Fase 1
1. **Que el equipo pueda aprobar o editar piezas que fallaron validación desde el navegador** — bloqueante operativo del ciclo biweekly.
2. **Visualizar mensajes entre agentes y métricas (tokens/costo) por run** desde la UI custom — sustituye la promesa original de AgentOS UI con una vista controlada por nosotros.

### Fase 2
3. **Permitir el ciclo completo desde el browser sin curl**: crear cliente, cargar Brand Vault, editar prompts, disparar workflow.
4. **Sync a Notion** para que las aprobaciones tengan efecto end-to-end.
5. **Auth single-user** antes de cualquier exposición fuera de loopback.

### Transversales
6. **No introducir build steps de frontend.** Mismo proceso `uvicorn app.main:app`.
7. **Mantener `mypy --strict` y `ruff` verdes en `app/`.** Nota: `mypy` cubre solo `.py`; los templates Jinja2 no están cubiertos por type-check, así que mismatches contexto/template son runtime errors. Mitigación: lógica mínima en templates, todo el armado en el handler.
8. **Persistir ediciones con auditoría temporal.** Cada cambio relevante deja `qué + cuándo` en una tabla. La trazabilidad de "quién" queda fuera por la decisión #11 (sin auth en MVP); cuando se introduzca auth multi-user en el futuro, la columna `edited_by` se popula correctamente.

## Non-goals

- **No usar AgentOS UI / agent-ui.** Ni embebida ni linkeada externamente. La auditoría visual la cubre nuestra propia vista de timeline (decisión #5).
- **No HITL real entre agentes.** Sin pausa/resume del workflow entre Grid Planner y Copy Generator.
- **No migrar el orquestador a Agno `Team`/`Workflow`.** Trade-off aceptado.
- **No publicar a Notion / Metricool / Later** desde la UI en Fase 1. Sync a Notion es Fase 2.
- **No editor visual de prompts con preview de LLM** ni A/B testing.
- **No editor de campos estructurales de pieza** (`date`, `platform`, `pillar`, `format`, `theme`). Errores estructurales se resuelven regenerando el cycle.
- **No SPA.**
- **No multi-user / RBAC.** Cuando se agregue auth, será un único usuario por env var.
- **No bulk import de tendencias.** Las tendencias se ingresan ad-hoc en el form de trigger.
- **No cancelación** de un workflow en curso (no implementada en el orquestador).

## Aceptado como deuda

- **Auditoría sin "quién" en MVP.** Sin auth, no se puede atribuir cambios a personas. La columna `edited_by` queda nullable y se popula cuando llegue auth.
- **No migrar a Agno `Team`/`Workflow`.** Cierra streaming/tracing nativo per-agente para futuros agentes del roadmap (Weekly diagnosis, Creative Orders, Anomaly). **Trigger de revisión**: cuando se agregue el 3er agente nuevo al roadmap, abrir un brainstorm de migración.
- **MVP sin auth, bind 127.0.0.1.** Si la UI debe correr en un host accesible por más de una persona, **Fase 2 auth se implementa antes de mover el bind a `0.0.0.0`** o exponer el puerto.
- **Drift dev/prod en prompts (Fase 2).** Tras el seed inicial, los `.md` en git no se aplican automáticamente; el dev que quiera aplicar un cambio desde código debe re-seedear. Documentado.
- **Override stale ante cambio de reglas (decisión #8).** El `validators_rules_hash` detecta el caso pero no auto-revalida: requiere acción humana para resolver pieces con override stale.
- **Actualización de CLAUDE.md.** La hard rule de Brand Compliance se debe actualizar para reflejar el flujo de override (decisión #8). Tracked en "Próximos pasos".

---

## Fase 1 — MVP (~5-7 días)

### F1.R1. Persistencia de `ContentPiece`

Nuevo modelo SQLAlchemy:

```
ContentPiece(
    id PK,
    cycle_id FK -> content_cycles.id,
    date, platform, pillar, format, theme,
    copy, cta, hashtags JSON, design_notes,
    status ENUM("borrador_ia", "requires_manual_review", "aprobado_con_override"),
    violations JSONB,                      # último intento de validación
    manual_override_reason TEXT NULL,      # NOT NULL si status = aprobado_con_override
    overridden_violations JSONB NULL,
    validators_rules_hash CHAR(64) NULL,   # hash sha256 de rules al validar/overridear
    created_at, updated_at
)
```

- Migración Alembic incremental.
- `app/db/repositories/content_piece_repo.py` con `create`, `get_by_cycle`, `get_by_id`, `approve_with_override`, `update_fields_and_revalidate`.
- Refactor de `app/agents/content/strategy_coordinator.py`:
  - Persistir cada pieza al cerrar su loop (commit per pieza, no batch). Si el run crashea, las pieces ya generadas quedan persistidas asociadas a un cycle con `status="failed"`.
  - Calcular `validators_rules_hash` al validar y persistir junto con `violations`.
- `PieceStatus` (`app/core/types.py`) se amplía con `aprobado_con_override`.

### F1.R2. Persistencia de mensajes entre agentes + vista timeline

Nueva tabla `agent_messages`:

```
AgentMessage(
    id PK,
    agent_run_id FK -> agent_runs.id,
    sequence_number INT,                   # orden dentro del run
    role ENUM("input", "output"),
    agent_name VARCHAR(64),                # "grid_planner", "copy_generator", etc.
    content JSON,                          # payload completo
    tokens_in INT NULL,
    tokens_out INT NULL,
    cost_usd NUMERIC NULL,
    created_at
)
```

- Refactor mínimo del coordinator: cada llamada a `Agent.arun()` captura input + output + `RunResponse.metrics` y los persiste vía `agent_message_repo.append`.
- Las columnas `agent_runs.tokens_used` y `cost_usd` (que hoy no se populan) se llenan agregando los `agent_messages` del run.
- **Vista timeline en Jinja**: para un cycle, muestra una secuencia ordenada de mensajes (Strategy Coordinator → Grid Planner → por cada pieza: Copy Generator → validators → retries). Tokens y costo por agente y total. Render conservador: el `content` JSON se imprime con `<pre>`, sin syntax highlighting custom.
- **Hard rule operacional**: `pre.violations`, `copy`, `cta`, `manual_override_reason` y todo campo derivado de input de usuario o LLM **se renderiza con `autoescape=True`**. `Jinja2Templates` se inicializa con `autoescape=True` explícitamente; ningún template usa `| safe`.

### F1.R3. HITL — aprobar y editar piezas

#### F1.R3a. Lista de cycles + tabla de piezas (read-only)

- Vista por cliente: lista de cycles del cliente (fecha, conteo de piezas, conteo `requires_manual_review`, conteo `aprobado_con_override`, status).
- Vista de cycle: tabla de piezas con filtros por status. Cada pieza linkea a su detalle.
- **Empty states**:
  - Dashboard sin cycles: mensaje "Aún no se generó ninguna grilla para este cliente" + botón "Generar grilla ahora" (F1.R4).
  - Cycle sin piezas en `requires_manual_review`: tabla muestra todas las piezas en `borrador_ia` (estado feliz) sin call-to-action.

#### F1.R3b. Detalle de pieza + acciones HITL

- **Vista de pieza** (cualquier status): muestra `copy`, `cta`, `hashtags`, `design_notes`, status, `violations` (si hay), `manual_override_reason` (si hay), warning si `validators_rules_hash` difiere del actual.
- **Si `status == requires_manual_review`**:
  - Botón **"Aprobar con override"** → form con textarea `manual_override_reason` (obligatorio, mín 20 / máx 500 chars, plain text). Al guardar:
    - `status` → `aprobado_con_override`
    - persiste `manual_override_reason`, `overridden_violations` (snapshot de `violations` actuales), `validators_rules_hash` (hash actual)
    - emite evento structlog `piece_approved_with_override` (sin loguear el contenido del campo `manual_override_reason` — solo `piece_id`, `cycle_id`, `client_slug`, `len(reason)`)
  - Botón **"Editar manualmente"** → form con campos editables: `copy`, `cta`, `hashtags`, `design_notes` solamente. Al guardar:
    - persiste los nuevos valores en `ContentPiece`
    - re-ejecuta `validate_brand_compliance` + `validate_format` con las reglas actuales
    - actualiza `violations` y `validators_rules_hash` con el resultado nuevo
    - **Si pasa**: `status` → `borrador_ia`. Redirige a la vista de pieza con success banner.
    - **Si sigue fallando**: la vista muestra las violaciones nuevas e ofrece (a) seguir editando — el contenido del form se mantiene, no se resetea — o (b) "Aprobar con override" sobre la versión editada (que persiste el snapshot actualizado).
- **Si `status == aprobado_con_override`**: solo lectura. No hay path en la UI para revertir a `borrador_ia` ni para re-overridear (decisión: una pieza aprobada queda aprobada). El warning de `rules_hash` desactualizado se muestra pero no se actúa desde la UI; un dev resuelve por SQL si hace falta.
- **Si `status == borrador_ia`**: solo lectura desde la UI. No hay path para re-abrir piezas que ya pasaron validators.

**Máquina de estados** (transiciones permitidas):

| Origen | Acción | Destino |
|---|---|---|
| (run del coordinator) | Pieza generada y validada por validators (pasa) | `borrador_ia` |
| (run del coordinator) | Pieza generada y validada por validators (falla 2 retries) | `requires_manual_review` |
| `requires_manual_review` | Aprobar con override + razón ≥20 chars | `aprobado_con_override` |
| `requires_manual_review` | Editar manualmente + revalidación pasa | `borrador_ia` |
| `requires_manual_review` | Editar manualmente + revalidación falla | `requires_manual_review` (con `violations` actualizadas) |
| `requires_manual_review` | Editar manualmente + override sobre la edición | `aprobado_con_override` |
| `borrador_ia`, `aprobado_con_override` | (cualquiera) | (sin transiciones desde la UI) |

### F1.R4. Trigger manual de workflow (mínimo)

- Botón "Generar grilla ahora" en la vista del cliente.
- Form con un único campo opcional: textarea `weekly_trends_json`.
  - **Schema validado** (Pydantic) antes de invocar el coordinator:
    ```python
    class WeeklyTrend(BaseModel):
        keyword: str
        description: str
        source_url: str | None = None
    # weekly_trends: list[WeeklyTrend]  →  serialized to list[dict] for run_strategy_coordinator
    ```
  - Si el textarea está vacío, se pasa `weekly_trends=[]`.
  - Si tiene contenido pero no parsea como JSON válido o no respeta el schema, devolver 422 con mensaje claro y NO disparar el run.
- El endpoint `POST /clients/{slug}/generate` **devuelve `run_id`** (PK de `agent_runs`) en su response. La vista entra en modo polling con ese `run_id` específico (no "el último por started_at").
- **Polling**:
  - HTMX `hx-trigger=load delay:2s` consultando `GET /api/runs/{run_id}/status`.
  - Estados terminales: `success`, `failed`, `error` → detiene el polling.
  - Timeout: 10 min (300 polls de 2s). Tras eso, la UI muestra "Run posiblemente colgado" con botón "Ver detalle del run" (link a la vista timeline) y "Cancelar polling" (deja el run corriendo en background pero detiene el spinner).
  - Si ya hay un run en curso para ese cliente cuando se aprieta el botón: respuesta 409 con mensaje "Hay un run en curso para este cliente, espere a que termine".
- Al status terminal `success`, redirige a la vista del cycle nuevo.

### Layout y rutas Fase 1

```
GET  /                               → dashboard global (lista clientes con conteos)
GET  /clients/{slug}                 → cycles del cliente + estado del último run
GET  /clients/{slug}/cycles/{id}     → cycle detail con tabla de piezas
GET  /pieces/{id}                    → detalle pieza + acciones HITL si aplica
POST /pieces/{id}/approve-override   → aprobar con override
POST /pieces/{id}/edit               → editar y revalidar
POST /clients/{slug}/generate        → trigger workflow (devuelve run_id)
GET  /api/runs/{run_id}/status       → polling JSON ({status, agent_name_actual?, progress?})
GET  /runs/{run_id}/timeline         → vista de mensajes entre agentes (F1.R2)
```

### Tablas nuevas Fase 1

- `content_pieces` (F1.R1).
- `agent_messages` (F1.R2).

Una sola migración Alembic incremental.

### Dependencias Python a agregar Fase 1

- `jinja2` — render server-side.
- `python-multipart` — form parsing.
- HTMX y Pico.css se vendoran a `app/static/` (no CDN).

### Hardening Fase 1

- **Bind a `127.0.0.1`** forzado en `app/main.py` (decisión load-bearing #11). El `Makefile` o las instrucciones de README documentan que cambiar el host requiere implementar auth primero.
- **`Jinja2Templates(autoescape=True)`** explícito en la inicialización. Ningún template usa `| safe`.
- **Validación de IDs**: `slug` (cliente) y `name` (prompts en Fase 2) validados con allowlist `^[a-z0-9-]+$` en Pydantic. `Path.resolve()` con verificación de containment cuando se acceda a archivos por slug.
- **CSRF**: en MVP sin cookies no aplica el vector clásico. Pero los handlers POST verifican `Origin`/`Referer` contra el host esperado (`127.0.0.1:8000`) como protección barata adicional. Cuando llegue la session cookie en Fase 2, se agrega CSRF token + `SameSite=Strict`.
- **Logging**: `manual_override_reason` y contenido de `agent_messages.content` no se loguean a stdout. Solo IDs, status y métricas.
- **No subprocess shell** en ningún path (Fase 1 no toca filesystem dinámicamente, pero la regla aplica desde el principio para que Fase 2 la herede).

### Estilos y UX Fase 1

- Pico.css y HTMX vendoreados en `app/static/` (servidos por `StaticFiles`). Sin custom CSS más allá de overrides puntuales.
- Uso conservador de HTMX: `hx-post` en forms, `hx-swap=outerHTML` para confirmaciones inline, `hx-trigger=load delay:2s` para polling.
- Sin JS custom.
- **Estados por requirement**: cada form (override, edit, trigger) tiene loading (botón disabled + spinner inline), error (banner rojo con mensaje del 422), success (banner verde + redirect o swap).
- **Navegación**: header con nav global (Dashboard | <cliente actual>). Breadcrumb en vistas anidadas (`Dashboard / Cliente / Cycle / Pieza`).
- **Responsive y a11y**: desktop-first; HTML semántico via Pico.

## Success criteria Fase 1

1. Una pieza en `requires_manual_review` se aprueba con override (razón obligatoria) desde el browser y queda como `aprobado_con_override` en SQLite.
2. Una pieza se edita manualmente, los validators se re-ejecutan, y si pasa queda como `borrador_ia`. Si falla, muestra las violaciones nuevas sin perder el contenido editado.
3. La vista timeline muestra los mensajes input/output de cada agente del run con tokens y costo.
4. El trigger manual devuelve `run_id` y el polling detecta success/failed/timeout correctamente.
5. El servidor escucha solo en `127.0.0.1`. Intento de cambiar a `0.0.0.0` está documentado como bloqueado por hard requirement.
6. `mypy --strict app/` y `ruff check app/` siguen verdes.

---

## Fase 2 — UI completa (planificación separada)

**Prerequisito de Fase 2**: definir 2-3 user journeys concretos (qué persona, qué frecuencia, qué evento dispara el uso) antes de re-priorizar internamente. La sección actual lista los entregables pero su orden interno se decide en el brainstorm de Fase 2.

### F2.R5. CRUD de clientes
Listar / crear / editar / activar-desactivar. Form respeta `app/schemas/client.py`. Sin borrado físico.

### F2.R6. Brand Vault editor
- Editor de `brand_vaults/{slug}.md` con textarea grande y/o upload `.md` (max 500 KB).
- Al guardar: escribe a disco + dispara reindex en LanceDB **como llamada Python directa** (sin shell). Reindex en background con estados `indexing → ready → failed`.
- Auditoría: tabla `brand_vault_edits` (id, client_id, edited_at, edited_by NULLABLE, content_hash).
- **Concurrencia mid-run**: snapshot al inicio del run; ediciones durante un run en curso afectan al siguiente run, no al actual.

### F2.R7. Editor de prompts (SQLite source-of-truth)
- Tabla `prompts(name PK, content TEXT, version INT, updated_at)`.
- `app/core/prompts.py:load_prompt(name, db)` lee de DB. Sin cache; lectura por call.
- **Seed inicial**: función `seed_prompts_if_empty()` en startup que importa los `prompts/content/*.md` si la tabla está vacía. Después, los `.md` en git son ficción versionada.
- Editor textarea + opcional `prompt_versions(name, version, content, edited_at)` append-only para historial.
- Banner UX: *"Los prompts viven en la DB. Cambios en `prompts/content/*.md` después del primer arranque no se aplican automáticamente."*
- Concurrencia mid-run: snapshot al inicio del run.

### F2.R8. Trigger UI completa
Reemplaza F1.R4. Vista dedicada de cycles, polling más rico, posible cancel cuando el orquestador lo soporte.

### F2.R9. Auth
- Mecanismo: por definir (basic auth simple vs session cookie con `itsdangerous` vs OAuth proxy externo).
- Single user por env var (`UI_USERNAME`, `UI_PASSWORD`).
- CSRF: si session cookie, `SameSite=Strict; HttpOnly; Secure` + token CSRF en `hx-post`.
- Rate limiting: `slowapi` o equivalente, max 5 intentos/min por IP.
- El endpoint `POST /api/triggers/generate-cycle/{slug}` (público hoy) queda con API key separada (`X-API-Key`) para no romper scripts/CI existentes.
- **Antes de mover el bind a `0.0.0.0` o exponer fuera de loopback, esta R debe estar implementada.**

### F2.R10. Sync a Notion DB Grilla
- Cablear `NotionDatabases.create_content_piece` en el coordinator: cada pieza del cycle se crea en Notion al final del run.
- Aprobaciones/ediciones desde la UI custom se reflejan en Notion vía `update`.
- Mapping de status: `borrador_ia`, `requires_manual_review`, `aprobado_con_override` (nuevo valor a agregar en Notion DB) — coordinación previa con dueño de la Notion DB.

### Tablas nuevas Fase 2
- `prompts`, `prompt_versions` (opcional), `brand_vault_edits`.

---

## Layer rules

- Las rutas HTML viven en `app/api/routes/ui/` (un módulo por entidad).
- Las rutas HTML llaman repositorios o servicios igual que las rutas JSON; no contienen lógica de negocio.
- La revalidación de Brand Compliance / Format vive en `app/validators/` y se reutiliza tanto en el coordinator como en el handler de "Editar manualmente". Si requiere acceso al brand vault, se expone helper público en lugar de cruzar a la función privada de `strategy_coordinator`.
- Las rutas existentes en `app/api/routes/` (JSON) se mantienen en Fase 1 sin cambios; Fase 2 puede unificarlas o dejarlas como API máquina separada (decisión del brainstorm de F2).

## Open questions para planning

1. **Granularidad de `agent_messages.content`**: ¿se persiste el JSON completo del request a Anthropic, solo los `messages[]`, o un summary estructurado? Decidir en planning con foco en costo de almacenamiento + utilidad de auditoría.
2. **Granularidad transaccional del commit per pieza**: ¿una transacción por pieza, o batch de N piezas? Default propuesto: una transacción por pieza para que crashes parciales no pierdan trabajo.
3. **Respuesta a polling 409 (run en curso)**: ¿el botón "Generar grilla ahora" se deshabilita preventivamente si la UI sabe que hay un run, o se permite el click y el server responde 409? Default propuesto: se deshabilita.
4. **Qué versión de Pico.css y HTMX se vendora**: pin específico, decisión de planning.

## Próximos pasos

- Pasar este doc a `/ce:plan` para diseñar la implementación de **Fase 1**.
- **Actualizar `CLAUDE.md`**: la hard rule de Brand Compliance se reescribe a *"Every ContentPiece pasa validators o tiene override registrado con razón y rules_hash"* + agregar las nuevas tablas (`content_pieces`, `agent_messages`) a la sección "Live SQLite tables" + agregar `aprobado_con_override` a la lista de `PieceStatus`.
- Operar 1-2 ciclos completos del cron biweekly con el MVP (aprobar/editar piezas reales) antes de planificar Fase 2.
- Fase 2 arranca con un brainstorm separado de user journeys (open question prerequisito).
