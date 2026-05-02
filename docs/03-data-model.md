# 03 - Modelo de Datos

Esquemas de la base de datos local (SQLite/SQLAlchemy), schemas esperados de Notion y formato del Brand Vault.

> **Nota (2026-05):** alcance vigente Meta-only:
> - `clients.active_platforms` se valida en aplicación a `{instagram, facebook}` (validador Pydantic en `app/schemas/client.py`).
> - `anomaly_alerts.notified` indica si la anomalía ya emitió evento a structlog.
> - `platform_metrics` mantiene su esquema genérico; `_build_monthly_input` solo agrega filas con `platform == 'meta_ads'`.

## Base de Datos Local (SQLite)

Toda la persistencia local vive en `data/app.db`. SQLAlchemy 2.0+ con tipado moderno (`Mapped`, `mapped_column`).

### Tabla `clients`

```python
class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(50), unique=True, index=True)  # "nike"
    name: Mapped[str] = mapped_column(String(200))
    notion_page_id: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(default=True)
    active_platforms: Mapped[list[str]] = mapped_column(JSON)  # ["instagram", "facebook"]
    pillars: Mapped[dict] = mapped_column(JSON)  # {"educativo": 0.4, "venta": 0.3, ...}
    last_extraction_at: Mapped[datetime | None]
    last_extraction_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
```

### Tabla `okrs`

```python
class OKR(Base):
    __tablename__ = "okrs"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    objective: Mapped[str] = mapped_column(Text)
    key_result: Mapped[str] = mapped_column(Text)
    target_value: Mapped[float | None]
    current_value: Mapped[float | None]
    unit: Mapped[str] = mapped_column(String(50))  # "leads", "engagement_rate", "%"
    quarter: Mapped[str] = mapped_column(String(10))  # "2026-Q2"
    is_active: Mapped[bool] = mapped_column(default=True)
```

### Tabla `platform_metrics`

Datos crudos extraídos de plataformas. Una fila por métrica/post/día.

```python
class PlatformMetric(Base):
    __tablename__ = "platform_metrics"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    platform: Mapped[str] = mapped_column(String(30), index=True)  # "instagram", "meta_ads"
    entity_type: Mapped[str] = mapped_column(String(30))  # "post", "campaign", "account"
    entity_id: Mapped[str] = mapped_column(String(100), index=True)  # post ID, campaign ID
    metric_name: Mapped[str] = mapped_column(String(50), index=True)
    metric_value: Mapped[float]
    date: Mapped[date] = mapped_column(index=True)
    metadata_json: Mapped[dict] = mapped_column(JSON)  # info adicional (caption, format, pillar, etc.)
    extracted_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)

    __table_args__ = (
        Index("ix_metric_lookup", "client_id", "platform", "metric_name", "date"),
    )
```

### Tabla `creative_orders`

```python
class CreativeOrder(Base):
    __tablename__ = "creative_orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    notion_page_id: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text)
    priority: Mapped[str] = mapped_column(String(10))  # "high", "medium", "low"
    applies_to_pillar: Mapped[str | None] = mapped_column(String(50))
    due_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(30), default="pending")  # pending, applied, expired
    generated_by_run_id: Mapped[int | None] = mapped_column(ForeignKey("agent_runs.id"))
    applied_in_cycle_id: Mapped[int | None] = mapped_column(ForeignKey("content_cycles.id"))
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
```

### Tabla `content_cycles`

Un ciclo quincenal por cliente.

```python
class ContentCycle(Base):
    __tablename__ = "content_cycles"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    cycle_start: Mapped[date]
    cycle_end: Mapped[date]
    status: Mapped[str] = mapped_column(String(30))  # draft, approved, published, archived
    notion_page_id: Mapped[str] = mapped_column(String(100))
    generated_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    approved_at: Mapped[datetime | None]
    approved_by: Mapped[str | None] = mapped_column(String(100))
```

### Tabla `agent_runs`

Auditoría de toda corrida de agente.

```python
class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    agent_name: Mapped[str] = mapped_column(String(100), index=True)
    client_id: Mapped[int | None] = mapped_column(ForeignKey("clients.id"), index=True)
    status: Mapped[str] = mapped_column(String(20))  # running, success, failed
    started_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    finished_at: Mapped[datetime | None]
    input_hash: Mapped[str] = mapped_column(String(64))  # SHA256 del input
    output_hash: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    tokens_used: Mapped[int | None]
    cost_usd: Mapped[float | None]
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
```

### Tabla `anomaly_alerts`

Para no spam-ear Slack con la misma alerta.

```python
class AnomalyAlert(Base):
    __tablename__ = "anomaly_alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[int] = mapped_column(ForeignKey("clients.id"), index=True)
    metric_name: Mapped[str] = mapped_column(String(100))
    detected_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
    metric_value: Mapped[float]
    baseline_value: Mapped[float]
    deviation_pct: Mapped[float]
    notified: Mapped[bool] = mapped_column(default=False)
    resolved_at: Mapped[datetime | None]
```

## Vector Store: LanceDB

Almacena Brand Vaults como knowledge base por cliente para retrieval semántico.

### Estructura

- Una tabla por cliente: `brand_vault_{client_slug}`.
- Documentos chunked por sección del Brand Vault (Identidad, Voz, Persona, Pilares, SEO, Restricciones, OKRs).
- Embeddings con el modelo configurado en Agno (default `text-embedding-3-small` o equivalente).

### Schema de cada chunk

```python
{
    "chunk_id": str,
    "client_slug": str,
    "section": str,  # "voice_tone", "user_persona", etc.
    "content": str,
    "metadata": {
        "source_file": "brand_vaults/nike.md",
        "indexed_at": datetime,
        "version": "v1.0",
    },
    "vector": list[float],  # embedding
}
```

### Operaciones

- **Indexación:** al actualizar el Brand Vault (manual o trimestral), re-indexar la tabla del cliente.
- **Retrieval:** los agentes consultan la tabla del cliente con queries semánticas (ej: "cómo es el tono al hablar de productos premium").

## Notion Schemas

Schemas esperados de las DBs de Notion. Si no coinciden, el sistema falla al boot con mensaje claro.

### DB Clientes

| Property | Type | Notas |
|---|---|---|
| Name | Title | Nombre del cliente |
| Slug | Rich text | "nike", "adidas". Match con `.env` |
| Active | Checkbox | Cliente activo |
| Platforms | Multi-select | instagram, facebook, linkedin, tiktok, youtube, x |
| Quarter OKRs | Relation → OKRs | OKRs activos |

### DB Grilla de Contenido

| Property | Type | Notas |
|---|---|---|
| Title | Title | Naming convention `YYYYMMDD_CLIENTE_PILAR_FORMATO` |
| Client | Relation → Clientes | |
| Date | Date | Fecha de publicación |
| Platform | Select | |
| Pillar | Select | educativo, venta, comunidad, autoridad |
| Format | Select | post, reel, story, carrusel, live |
| Copy | Rich text | Texto principal |
| Hashtags | Rich text | |
| CTA | Rich text | |
| Design Notes | Rich text | |
| Status | Select | borrador_ia, en_revision, aprobado, programado, publicado, requiere_revision_manual |
| Cycle | Relation → Ciclos | |

### DB Órdenes Creativas

| Property | Type | Notas |
|---|---|---|
| Title | Title | |
| Client | Relation | |
| Description | Rich text | |
| Priority | Select | high, medium, low |
| Pillar | Select | Pilar afectado, o "all" |
| Due Date | Date | |
| Status | Select | pending, applied, expired |
| Generated From | URL o Relation | Link al diagnóstico que la generó |

### DB Tendencias Semanales

| Property | Type | Notas |
|---|---|---|
| Title | Title | Descripción de la tendencia |
| Week Of | Date | Lunes de la semana |
| Type | Select | audio, formato, noticia_sector, plataforma |
| Description | Rich text | |
| Suggested For | Multi-select → Clientes | Para qué clientes aplica |
| Status | Select | new, evaluated, applied, discarded |

### DB Fechas Comerciales

| Property | Type | Notas |
|---|---|---|
| Title | Title | "Lanzamiento línea verano" |
| Client | Relation | |
| Date | Date | Fecha del evento |
| Type | Select | lanzamiento, fecha_clave, promocion, evento |
| Notes | Rich text | |

### DB Tracker de Campañas Paid

| Property | Type | Notas |
|---|---|---|
| Name | Title | Naming `MES_CLIENTE_OBJETIVO_GANCHO` |
| Client | Relation | |
| Platform | Select | meta_ads |
| Objective | Select | awareness, traffic, leads, conversions |
| Budget | Number | |
| Status | Select | draft, active, paused, ended |
| Start Date | Date | |
| End Date | Date | |
| External ID | Rich text | Campaign ID en la plataforma |

## Estructura del Brand Vault

Archivo Markdown por cliente en `brand_vaults/{client_slug}.md`. El formato sigue el Anexo A del protocolo:

```markdown
# Brand Vault: {Nombre Cliente}

> Versión: 1.0 | Última actualización: 2026-04-15

## 1. Identidad de Marca

- **Sector/Industria:**
- **Misión:**
- **Visión:**
- **Valores fundamentales:**
- **Propuesta de valor única:**
- **Diferencial competitivo:**

## 2. Voz y Tono

- **Personalidad de marca:** [3-5 adjetivos]
- **Nivel de formalidad (1-10):**
- **Usa humor:** [sí/no, qué tipo]
- **Tecnicismos:** [nivel de complejidad]
- **Palabras/frases que SÍ usa:**
- **Palabras/frases PROHIBIDAS:**
- **Ejemplos de copys representativos:**

## 3. User Persona Principal

- **Nombre ficticio:**
- **Edad y género:**
- **Ubicación:**
- **Pain points (top 3):**
- **Aspiraciones:**
- **Dónde consume contenido:**
- **Objeciones de compra:**

## 4. Pilares de Contenido

- **Educativo (40%):** [descripción]
- **Venta (30%):** [descripción]
- **Comunidad (20%):** [descripción]
- **Autoridad (10%):** [descripción]

## 5. Diccionario SEO

- **Keywords principales:**
- **Keywords secundarias:**
- **Hashtags core (siempre usar):**
- **Hashtags rotativos por pilar:**
- **Hashtags PROHIBIDOS:**

## 6. Restricciones y Compliance

- **Temas que NO se tocan:**
- **Competidores que NO se mencionan:**
- **Regulaciones del sector:**
- **Política de respuesta a comentarios negativos:**

## 7. Objetivos Actuales (trimestre Q2 2026)

- **OKR 1:**
- **OKR 2:**
- **OKR 3:**
```

### Parsing

El Brand Vault se parsea con un parser de Markdown estructurado. Las secciones marcadas como **PROHIBIDAS** o **NO se tocan** se extraen como listas y se cargan en memoria como reglas duras del Brand Compliance Validator (NO se le entregan al LLM como prompt para que las "respete", se le aplican como filtro determinístico).

Las secciones narrativas (voz, persona, pilares) sí se indexan en el vector store y se le entregan al LLM como contexto.

## Pydantic Models (DTOs entre capas)

Definir en `app/schemas/`. Ejemplos clave:

```python
class DiagnosisFinding(BaseModel):
    metric: str
    observation: str
    severity: Literal["low", "medium", "high"]
    suggested_action: str

class Diagnosis(BaseModel):
    client_id: int
    period_start: date
    period_end: date
    summary: str
    findings: list[DiagnosisFinding]
    top_performers: list["ContentPerformance"]
    bottom_performers: list["ContentPerformance"]

class CreativeOrderInput(BaseModel):
    title: str = Field(max_length=300)
    description: str
    priority: Literal["high", "medium", "low"]
    applies_to_pillar: str | None = None
    due_date: date

class ContentPiece(BaseModel):
    date: date
    platform: Literal["instagram", "facebook", "linkedin", "tiktok", "youtube", "x"]
    pillar: str
    format: Literal["post", "reel", "story", "carrusel", "live"]
    theme: str
    copy: str | None = None
    hashtags: list[str] = []
    cta: str | None = None
    design_notes: str | None = None

class ValidationResult(BaseModel):
    is_valid: bool
    violations: list[str] = []
```
