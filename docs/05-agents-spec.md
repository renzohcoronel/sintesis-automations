# 05 - Especificación de Agentes

Definición concreta de cada agente: rol, tools, schemas de I/O, ubicación de prompts.

## Convenciones Globales

### Modelo

Todos los agentes usan `claude-opus-4-7` por default. Configurable por agente vía variable de entorno opcional `AGENT_MODEL_{AGENT_NAME}` para experimentar con modelos más baratos en tareas simples (ej: Haiku para validators).

### Estructura de cada agente Agno

```python
from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb

def build_agent(db: SqliteDb, client_slug: str) -> ClaudeAgent:
    return ClaudeAgent(
        name="agent_name",
        model="claude-opus-4-7",
        instructions=load_prompt("path/to/prompt.md"),
        tools=[...],
        input_schema=InputSchema,
        output_schema=OutputSchema,
        db=db,
        session_id=f"{client_slug}_{agent_name}",
    )
```

### Carga de prompts

Helper en `app/core/prompts.py`:

```python
from pathlib import Path

PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"

def load_prompt(relative_path: str, **vars: str) -> str:
    content = (PROMPTS_DIR / relative_path).read_text(encoding="utf-8")
    return content.format(**vars) if vars else content
```

## Agentes del Workflow de Reportes

### 1. Extraction Step

**No es un agente.** Es un step procedural del Workflow. Sin LLM.

- **Ubicación:** `app/agents/reporting/extraction_step.py`
- **Función:** `async def run_extraction(client_id: int, days: int = 14) -> ExtractionResult`
- **Lógica:**
  1. Carga cliente desde DB.
  2. Para cada plataforma activa, llama al service correspondiente.
  3. Inserta en `platform_metrics`.
  4. Calcula derivadas (Hook Rate, Hold Rate) y las inserta como métricas adicionales.
  5. Retorna `ExtractionResult(success: bool, metrics_count: int, errors: list[str])`.

### 2. Diagnosis Agent

- **Ubicación:** `app/agents/reporting/diagnosis_agent.py`
- **Prompt:** `prompts/reporting/diagnosis.md`
- **Rol:** generar diagnóstico cualitativo a partir de findings ya etiquetados por reglas.

**Input Schema:**
```python
class DiagnosisInput(BaseModel):
    client_slug: str
    period_start: date
    period_end: date
    rule_findings: list[DiagnosisFinding]  # ya pre-aplicado por código
    metrics_summary: dict  # KPIs del período vs baseline
    okrs: list[OKR]
    top_performers_raw: list[ContentPerformance]
    bottom_performers_raw: list[ContentPerformance]
```

**Output Schema:**
```python
class Diagnosis(BaseModel):
    summary: str  # 3-5 oraciones
    findings: list[DiagnosisFinding]  # enriquecidos con contexto cualitativo
    top_performers: list[ContentPerformance]  # con análisis "por qué funcionó"
    bottom_performers: list[ContentPerformance]  # con hipótesis de fallo
```

**Tools:**
- `get_brand_vault_context(query: str)` → consulta el vector store del cliente.
- `get_historical_baseline(metric: str, days: int)` → query a `platform_metrics`.

**Prompt Base (`prompts/reporting/diagnosis.md`):**
```markdown
Eres un Performance Analyst senior de una agencia de marketing digital.
Tu tarea es producir un diagnóstico cualitativo de la performance del cliente
en el período indicado.

Contexto que recibís:
- Findings ya etiquetados por reglas (no los cuestiones, enriquécelos).
- Resumen de métricas del período.
- OKRs activos del cliente.
- Top y bottom performers con sus métricas crudas.

Tu output debe:
1. Generar un summary ejecutivo en 3-5 oraciones, en español neutro.
2. Para cada finding, agregar contexto cualitativo: por qué importa para los OKRs,
   cómo se relaciona con el Brand Vault. NO inventes números.
3. Para cada top performer, articular hipótesis de por qué funcionó (formato, hook,
   timing, alineación con un pilar específico).
4. Para cada bottom performer, hipótesis de por qué falló.

Reglas duras:
- NUNCA inventes métricas que no estén en el input.
- NUNCA recomiendes acciones específicas (eso lo hace otro agente).
- Si no tenés contexto suficiente para una hipótesis, decilo explícitamente.
- Tono: profesional, directo, sin jerga vacía.

Usá la herramienta `get_brand_vault_context` cuando necesites entender la voz
o restricciones de la marca para contextualizar findings.
```

### 3. Creative Orders Agent

- **Ubicación:** `app/agents/reporting/creative_orders_agent.py`
- **Prompt:** `prompts/reporting/creative_orders.md`
- **Rol:** convertir el diagnóstico en órdenes accionables.

**Input Schema:**
```python
class CreativeOrdersInput(BaseModel):
    client_slug: str
    diagnosis: Diagnosis
    okrs: list[OKR]
    next_cycle_start: date
```

**Output Schema:**
```python
class CreativeOrdersOutput(BaseModel):
    orders: list[CreativeOrderInput]  # min 2, max 6
    reasoning: str  # por qué se priorizaron estas órdenes
```

**Tools:**
- `get_brand_vault_context(query: str)`.
- `get_pending_orders(client_slug: str)` → para no duplicar órdenes existentes.

**Reglas duras post-LLM (en código):**
- Cada orden debe tener título ≤ 100 chars (truncar si excede).
- `due_date` no puede ser anterior a `next_cycle_start`.
- Si el LLM genera más de 6 órdenes, quedarse con las top 6 por priority + impacto declarado.

### 4. Monthly Report Agent

- **Ubicación:** `app/agents/reporting/monthly_report_agent.py`
- **Prompt:** `prompts/reporting/monthly_report.md`
- **Rol:** generar Markdown del reporte mensual con la plantilla de Fase 7.1.

**Input Schema:**
```python
class MonthlyReportInput(BaseModel):
    client_slug: str
    year: int
    month: int
    monthly_metrics: dict  # KPIs consolidados del mes
    okrs_progress: list[OKRProgress]
    top_3_pieces: list[ContentPerformance]
    paid_summary: PaidSummary
    insights_from_diagnoses: list[str]  # síntesis de diagnósticos del mes
```

**Output Schema:**
```python
class MonthlyReportOutput(BaseModel):
    markdown_content: str  # el reporte completo
    file_path: str  # ej: reports/nike/2026-04.md
```

**Estructura obligatoria del Markdown** (validar que el output del LLM tenga estos H2):
- `## Resumen Ejecutivo`
- `## Performance Orgánica`
- `## Performance Paid`
- `## Contenido Destacado`
- `## Insights y Aprendizajes`
- `## Plan del Mes Siguiente`

Si falta alguno, retry. Si en el segundo retry sigue mal, marcar como `requires_manual_review`.

### 5. Anomaly Step

**No es un agente.** Función pura.

- **Ubicación:** `app/agents/reporting/anomaly_step.py`
- **Lógica en `app/validators/anomaly_detector.py`:**

```python
ANOMALY_RULES = [
    # (metric, threshold, comparison, severity, message_template)
    ("cpl", 0.50, "increase_pct", "high", "CPL aumentó {value}% vs últimos 7 días"),
    ("reach", 0.30, "decrease_dod", "high", "Reach cayó {value}% día sobre día"),
    ("ctr_paid", 0.40, "decrease_pct_baseline", "medium", "CTR campaña {entity_id} cayó {value}%"),
]

def detect_anomalies(client_id: int, metrics: list[PlatformMetric]) -> list[AnomalyAlert]:
    ...
```

- Después de detectar, consultar `anomaly_alerts` para no repetir alertas no resueltas.
- Cada alerta dispara un mensaje a Slack con `slack_tools.send_alert(client_slug, alert)`.

## Agentes del Team de Calendarización

### Team Leader: Strategy Coordinator

- **Ubicación:** `app/agents/content/strategy_coordinator.py`
- **Prompt:** `prompts/content/strategy_coordinator.md`

**Input Schema:**
```python
class StrategyInput(BaseModel):
    client_slug: str
    cycle_start: date
    cycle_end: date
    okrs: list[OKR]
    pending_creative_orders: list[CreativeOrder]
    weekly_trends: list[Trend]
    commercial_dates: list[CommercialDate]
    pillar_distribution: dict[str, float]
```

**Output Schema:**
```python
class CycleOutput(BaseModel):
    cycle_id: int
    pieces: list[ContentPiece]  # 15-30 piezas completas y validadas
    notion_page_url: str
    requires_manual_review: list[ContentPiece]  # las que fallaron validación 2 veces
```

**Tools:**
- `get_brand_vault_context(query: str)`.
- `delegate_to_grid_planner(input: GridPlannerInput) -> list[ContentPiece]`.
- `delegate_to_copy_generator(piece: ContentPiece) -> ContentPiece`.
- `delegate_to_brand_compliance(piece: ContentPiece) -> ValidationResult`.
- `delegate_to_format_validator(piece: ContentPiece) -> ValidationResult`.
- `persist_cycle_to_notion(cycle: CycleOutput) -> str` → URL de la página Notion.

**Algoritmo del Coordinator (pseudocódigo):**

```
1. validar inputs
2. piezas_skeleton = delegate_to_grid_planner(...)
3. piezas_completas = []
4. para cada pieza en piezas_skeleton:
     pieza_con_copy = delegate_to_copy_generator(pieza)
     intentos = 0
     while intentos < 2:
       brand_result = delegate_to_brand_compliance(pieza_con_copy)
       format_result = delegate_to_format_validator(pieza_con_copy)
       if brand_result.is_valid and format_result.is_valid:
         piezas_completas.append(pieza_con_copy)
         break
       feedback = combinar(brand_result.violations, format_result.violations)
       pieza_con_copy = delegate_to_copy_generator(pieza, feedback=feedback)
       intentos += 1
     else:
       marcar_para_revision_manual(pieza_con_copy)
5. persist_cycle_to_notion(piezas_completas + piezas_revision_manual)
6. return CycleOutput
```

### Sub-agente: Grid Planner

- **Ubicación:** `app/agents/content/grid_planner.py`
- **Prompt:** `prompts/content/grid_planner.md`

**Input Schema:**
```python
class GridPlannerInput(BaseModel):
    client_slug: str
    cycle_start: date
    cycle_end: date
    active_platforms: list[str]
    pillar_distribution: dict[str, float]
    okrs: list[OKR]
    creative_orders: list[CreativeOrder]
    commercial_dates: list[CommercialDate]
    weekly_trends: list[Trend]
```

**Output Schema:** `list[ContentPiece]` con `copy=None`, `hashtags=[]`, `cta=None`. Solo el esqueleto.

**Reglas duras post-LLM:**
- Verificar que la distribución por pilares ±10% del target.
- Verificar que no hay piezas en plataformas no activas.
- Verificar que las fechas están dentro del ciclo.

### Sub-agente: Copy Generator

- **Ubicación:** `app/agents/content/copy_generator.py`
- **Prompt:** `prompts/content/copy_generator.md`

**Input Schema:**
```python
class CopyInput(BaseModel):
    client_slug: str
    piece: ContentPiece  # con theme definido pero sin copy
    creative_order_context: CreativeOrder | None  # si la pieza implementa una orden
    feedback_from_validators: list[str] = []  # en retry
```

**Output Schema:** `ContentPiece` completo (copy, hashtags, cta, design_notes).

**Tools:**
- `get_brand_vault_context(query: str)` → para voz, ejemplos de copys representativos.
- `get_allowed_hashtags(client_slug: str, pillar: str)` → lista permitida del Brand Vault.

### Sub-agente: Brand Compliance Validator

**No es un agente LLM. Es función pura.**

- **Ubicación:** `app/validators/brand_compliance.py`

```python
def validate_brand_compliance(
    piece: ContentPiece,
    brand_rules: BrandRules,  # extraído del Brand Vault parser
) -> ValidationResult:
    violations = []
    text = f"{piece.copy} {piece.cta} {' '.join(piece.hashtags)}"
    text_lower = text.lower()

    for word in brand_rules.prohibited_words:
        if word.lower() in text_lower:
            violations.append(f"Palabra prohibida usada: '{word}'")

    for competitor in brand_rules.competitors_not_mentioned:
        if competitor.lower() in text_lower:
            violations.append(f"Competidor mencionado: '{competitor}'")

    for topic in brand_rules.topics_avoided:
        # heurística: si todas las palabras del topic aparecen en el texto
        if all(t.lower() in text_lower for t in topic.split()):
            violations.append(f"Tema vetado mencionado: '{topic}'")

    for hashtag in piece.hashtags:
        if hashtag.lower() not in [h.lower() for h in brand_rules.allowed_hashtags]:
            violations.append(f"Hashtag no permitido: {hashtag}")

    return ValidationResult(is_valid=len(violations) == 0, violations=violations)
```

### Sub-agente: Format Validator

**No es un agente LLM. Es función pura.**

- **Ubicación:** `app/validators/format_validator.py`

```python
PLATFORM_LIMITS = {
    "instagram": {"copy_max": 2200, "hashtags_max": 30},
    "facebook": {"copy_max": 63206, "hashtags_max": 100},
    "linkedin": {"copy_max": 3000, "hashtags_max": 5},
    "tiktok": {"copy_max": 2200, "hashtags_max": 8},
    "x": {"copy_max": 280, "hashtags_max": 3},
    "youtube": {"copy_max": 5000, "hashtags_max": 15},
}

def validate_format(piece: ContentPiece) -> ValidationResult:
    violations = []
    limits = PLATFORM_LIMITS[piece.platform]

    if piece.copy and len(piece.copy) > limits["copy_max"]:
        violations.append(f"Copy excede {limits['copy_max']} chars (tiene {len(piece.copy)})")

    if len(piece.hashtags) > limits["hashtags_max"]:
        violations.append(f"Hashtags exceden {limits['hashtags_max']} (tiene {len(piece.hashtags)})")

    # naming convention check
    expected_prefix = piece.date.strftime("%Y%m%d")
    # ... validación de naming

    return ValidationResult(is_valid=len(violations) == 0, violations=violations)
```

## Tools Compartidos

Los tools que viven en `app/tools/` son funciones que los agentes Agno pueden invocar. Cada tool envuelve una llamada a un service o validator y le da una signature limpia para el LLM.

Ejemplo (`app/tools/brand_vault_tools.py`):

```python
from agno.tools import tool
from app.knowledge.retriever import retrieve_from_vault

@tool
def get_brand_vault_context(client_slug: str, query: str, top_k: int = 3) -> list[dict]:
    """Recupera secciones relevantes del Brand Vault del cliente.

    Args:
        client_slug: identificador del cliente.
        query: pregunta o tema sobre el que buscar contexto.
        top_k: cuántos chunks devolver.

    Returns:
        Lista de chunks con `content`, `section`, `score`.
    """
    return retrieve_from_vault(client_slug, query, top_k)
```

## Persistencia de Sesiones

Cada agente debe persistir su sesión con `session_id` consistente:

- Reporting workflow: `f"reporting_{client_slug}_{period_start}"`.
- Content team: `f"content_{client_slug}_cycle_{cycle_id}"`.

Esto permite ver en AgentOS UI todas las corridas de un cliente agrupadas y reproducirlas si hace falta.
