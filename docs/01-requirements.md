# 01 - Requerimientos Funcionales

Especificación detallada de qué debe hacer cada agente, qué consume y qué produce.

> **Nota:** las plataformas activas en producción son **solo Instagram +
> Facebook**. Las menciones a otras plataformas en este documento son
> referencia para el Team de Calendarización (que es cross-platform). Las
> alertas de anomalías se emiten como eventos `anomaly_alert` a
> structlog/stdout (sin sink humano).

## Workflow de Reportes

Sistema secuencial que corre por cliente. Está implementado como `Workflow` de Agno, no como `Team`, porque las etapas son determinísticas y deben ejecutarse en orden.

### Frecuencias de ejecución

| Tarea | Cron | Notas |
|---|---|---|
| Extracción de datos de plataformas | Diaria 4 AM | Ingesta a tabla `platform_metrics` |
| Diagnóstico semanal | Lunes 6 AM | Output a Notion como página |
| Reporte mensual draft | Día 1 del mes 8 AM | Output a Markdown |
| Detección de anomalías | Cada hora | Solo dispara si hay desvío relevante |

### Etapas del Workflow

#### Etapa 1 — Extracción

- **Responsabilidad:** Obtener datos crudos de Meta (orgánico + Ads) para todos los clientes activos.
- **Input:** lista de clientes activos desde tabla `clients`, ventana temporal (últimos N días).
- **Output:** filas insertadas en `platform_metrics` con `client_id`, `platform`, `metric_name`, `metric_value`, `date`, `metadata` (JSON).
- **No usa LLM.** Es código puro que llama APIs.
- **Errores:** si falla la API de un cliente, se loguea y se continúa con el resto. El cliente afectado queda marcado con `last_extraction_error` en su registro.

#### Etapa 2 — Diagnóstico

- **Responsabilidad:** Aplicar la matriz de la Fase 6.1 del protocolo y generar diagnóstico estructurado.
- **Input:** `client_id`, métricas de los últimos 14 días (vs. los 14 anteriores como baseline), Brand Vault del cliente, OKRs activos.
- **Output:** objeto `Diagnosis` con:
  - `summary`: resumen ejecutivo (3-5 oraciones).
  - `findings`: lista de hallazgos. Cada uno con `metric`, `observation`, `severity` (low/medium/high), `suggested_action`.
  - `top_performers`: top 3 piezas con análisis de por qué funcionaron.
  - `bottom_performers`: bottom 3 con hipótesis de por qué fallaron.
- **Usa LLM:** sí, con la matriz como reglas pre-aplicadas en código y el LLM completando análisis cualitativo.

##### Matriz de Diagnóstico (codificar como reglas)

| Trigger | Diagnóstico | Acción Sugerida |
|---|---|---|
| Hook Rate < 30% | El inicio no captura atención | Cambiar gancho visual o frase inicial en primeros 1-3 seg |
| Hold Rate < 40% | El video pierde audiencia | Edición más dinámica, guion más corto, pattern interrupts |
| CTR alto (>2%) + Conversion baja (<1%) | El anuncio atrae pero el destino falla | Ajustar CTA, revisar landing, alinear promesa con oferta |
| Engagement carrusel < benchmark cliente -20% | El contenido no invita a deslizar | Mejorar hook visual del slide 1, agregar open loop |
| Reach en caída >15% semana sobre semana | Posible penalización o contenido repetitivo | Diversificar formatos, revisar frecuencia de hashtags |
| Saves > Shares × 3 | Contenido útil pero no compartible | Agregar opinión, controversia o formato más visual/meme |

Las reglas se aplican primero. El LLM recibe los `findings` ya etiquetados y los enriquece con contexto del Brand Vault.

#### Etapa 3 — Generación de Órdenes Creativas

- **Responsabilidad:** Traducir el diagnóstico en tareas concretas para el próximo ciclo quincenal.
- **Input:** `Diagnosis` de la etapa 2, OKRs activos del cliente.
- **Output:** lista de `CreativeOrder` con:
  - `title`: título corto.
  - `description`: instrucción concreta para el Content Manager / Team de Calendarización.
  - `priority`: high/medium/low.
  - `applies_to_pillar`: pilar de contenido afectado (puede ser `all`).
  - `due_date`: fecha sugerida (alineada al próximo ciclo).
- **Persistencia:** crear página en Notion (DB de Órdenes Creativas) y guardar referencia en SQLite tabla `creative_orders`.
- **Usa LLM:** sí, para razonamiento sobre qué orden tiene más sentido.

#### Etapa 4 — Draft del Reporte Mensual

- **Responsabilidad:** Generar Markdown estructurado con la plantilla de Fase 7.1.
- **Input:** datos consolidados del mes, diagnóstico, top performers, OKRs y % de cumplimiento.
- **Output:** archivo `.md` en `reports/{client_id}/{YYYY-MM}.md` con secciones:
  - Resumen de RRSS (crecimiento, alcance, engagement).
  - Performance Paid (inversión, CPL, ROAS, CTR, conversiones).
  - Contenido Destacado (top 3 con análisis).
  - Insights y Aprendizajes.
  - Plan del Mes Siguiente.
- **Solo se ejecuta el día 1 de cada mes.**
- **Usa LLM:** sí, para narrativa y "por qué funcionó X pieza".

#### Etapa 5 — Detección de Anomalías (corre independiente)

- **Responsabilidad:** Detectar desvíos significativos en tiempo real.
- **Lógica:**
  - CPL aumenta >50% vs. promedio últimos 7 días.
  - Reach cae >30% día sobre día.
  - CTR de campaña paid baja >40% vs. baseline de la campaña.
  - Spike de comentarios negativos (requiere análisis de sentiment, opcional en prototipo).
- **Output:** evento `anomaly_alert` emitido a structlog (stdout) con `client_slug`, `metric_name`, `metric_value`, `baseline_value`, `deviation_pct`, `message`. Persistencia en `anomaly_alerts` con `notified=True`.
- **Sin LLM.** Reglas duras + threshold por cliente configurable.

## Team de Calendarización

Sistema colaborativo que se ejecuta cuando se inicia un nuevo ciclo quincenal por cliente. Implementado como `Team` de Agno con un líder que delega a sub-agentes.

### Trigger

- Manual desde AgentOS UI (el Content Manager dispara "Generar grilla del próximo ciclo para cliente X").
- O por cron quincenal (cada 15 días, día 1 y día 16 del mes).

### Composición del Team

#### Team Leader: Strategy Coordinator

- **Rol:** orquestar a los sub-agentes y mantener coherencia con OKRs.
- **Inputs:** Brand Vault, OKRs activos, briefing de tendencias semanal (manual al inicio), órdenes creativas pendientes del Workflow de Reportes, calendario de fechas comerciales del cliente.
- **Output final del Team:** grilla de 15 días en Notion DB de Grilla, en estado `Borrador IA`, con todas las piezas pobladas.
- **Decide:** la distribución por pilares según OKRs y la priorización de órdenes creativas.

#### Sub-agente 1: Grid Planner

- **Rol:** definir el calendario de 15 días con plataforma, fecha, pilar y formato.
- **Input del líder:** OKRs, restricciones de calendario, órdenes creativas, % por pilar definido en Brand Vault.
- **Output:** lista de 15-30 entradas (depende del cliente) con `date`, `platform`, `pillar`, `format`, `theme` (idea general). Sin copy todavía.
- **Reglas duras:**
  - Distribución por pilares respeta el % del Brand Vault (ej: 40% Educativo, 30% Venta, 20% Comunidad, 10% Autoridad).
  - No publicar en plataformas que el cliente no tiene activas.
  - Respetar fechas comerciales del cliente (ej: lanzamiento el día 10, contenido teaser días 7-9).

#### Sub-agente 2: Copy Generator

- **Rol:** redactar el copy final por pieza.
- **Input:** entrada del Grid Planner + Brand Vault (voz, tono, palabras permitidas/prohibidas).
- **Output por pieza:** `copy` (texto principal), `cta`, `hashtags` (lista), `design_notes` (instrucciones para el equipo de diseño).
- **Reglas duras:**
  - Respeta límites de caracteres por plataforma (ver tabla en `02-integrations.md`).
  - Hashtags solo de la lista permitida del Brand Vault.
  - Cantidad de hashtags según plataforma: IG ≤ 30, LinkedIn ≤ 5, TikTok ≤ 8, X ≤ 3.

#### Sub-agente 3: Brand Compliance Validator

- **Rol:** validar que cada pieza respete las restricciones del Brand Vault.
- **Input:** salida del Copy Generator.
- **Output:** `ValidationResult` con `is_valid` (bool), `violations` (lista). Si hay violaciones, devuelve la pieza al Copy Generator con feedback específico.
- **Reglas duras (no usa LLM):**
  - No usa palabras de la lista `prohibited_words`.
  - No menciona competidores de `competitors_not_mentioned`.
  - No toca temas de `topics_avoided`.
  - Tono coincide con `formality_level` ±2 puntos (heurística simple sobre uso de "tú/vos/usted", largo de oraciones).

#### Sub-agente 4: Format Validator

- **Rol:** validar especificaciones técnicas por plataforma.
- **Input:** pieza completa.
- **Output:** `FormatValidation` con violaciones si las hay.
- **Reglas duras:**
  - Naming convention correcta (`YYYYMMDD_CLIENTE_PILAR_FORMATO`).
  - Largo de copy dentro del límite.
  - URLs válidas (regex + fetch HEAD opcional).
  - Hashtags sin caracteres inválidos.

### Flujo del Team

1. Strategy Coordinator recibe trigger con `client_id` y `cycle_start_date`.
2. Carga contexto: Brand Vault (vector store), OKRs (DB), órdenes creativas pendientes (Notion), tendencias (Notion DB de tendencias semanales).
3. Llama a Grid Planner → recibe estructura de 15 días.
4. Para cada entrada, llama a Copy Generator → recibe copy completo.
5. Para cada copy, llama a Brand Compliance Validator + Format Validator en paralelo.
6. Si hay violaciones, retry máximo 2 veces con feedback. Si después de 2 reintentos sigue inválida, marca como `Requiere Revisión Manual` y deja nota.
7. Persiste toda la grilla en Notion DB de Grilla con estado `Borrador IA`.
8. Emite evento `cycle_generated` a structlog con el link a la grilla en Notion.

## Loop entre Sistemas

- Las `creative_orders` generadas por el Workflow de Reportes (etapa 3) se consumen por el Strategy Coordinator del Team de Calendarización en su siguiente ejecución.
- Una orden se marca como `applied` cuando se incorporó a una grilla.
- Métrica de éxito del loop: % de órdenes que se aplicaron en ≤ 15 días desde su generación.

## Reglas Duras Globales (No Negociables)

Estas reglas se implementan en código Python puro, NO en prompts:

1. Ningún agente publica contenido sin aprobación humana registrada en Notion.
2. Ningún agente modifica presupuesto de paid media sin aprobación del Director Estratégico.
3. Toda salida del agente que entra a un sistema externo (Notion) pasa primero por validación de schema (Pydantic).
4. Toda corrida deja registro: `agent_runs` table con `client_id`, `agent_name`, `started_at`, `finished_at`, `input_hash`, `output_hash`, `status`.
5. Si un agente falla 3 veces consecutivas para un cliente, se desactiva automáticamente para ese cliente y emite evento `client_deactivated` a structlog.

## Inputs por Cliente que el Sistema Necesita

Cada cliente debe tener configurado:

- Brand Vault completo (Markdown según Anexo A del protocolo).
- OKRs activos del trimestre (3 máximo).
- Credenciales API (Meta, Google, etc.) en `.env` con prefijo del cliente.
- Calendario de fechas comerciales (Notion DB).
- IDs de cuentas de Notion (página de cliente, grilla, órdenes creativas).
- Pilares de contenido con % de distribución.
- Plataformas activas (subset de: instagram, facebook, linkedin, tiktok, youtube, x).
