# 02 - Integraciones Externas

Especificación de cada integración: auth, endpoints relevantes, rate limits, manejo de errores.

Alcance vigente: **Notion + Meta**. Las alertas operativas se emiten como
eventos structlog a stdout (sin canal humano).

## Notion

Hub central según el protocolo. Todo lo que el cliente y el equipo ven vive en Notion.

### Auth

- Integración interna de Notion (no OAuth público).
- Token único en `.env`: `NOTION_TOKEN`.
- Cada DB que se quiere usar debe estar compartida explícitamente con la integración desde la UI de Notion.

### Bases de Datos requeridas

Estas bases ya existen en el workspace de la agencia. Se necesitan los IDs en `.env`:

| Base de Datos | Variable .env | Uso |
|---|---|---|
| Clientes | `NOTION_DB_CLIENTS` | Lista maestra de clientes con estado, OKRs, plataformas activas |
| Grilla de Contenido | `NOTION_DB_CONTENT_GRID` | Una entrada por pieza de contenido planificada |
| Tracker de Campañas Paid | `NOTION_DB_PAID_TRACKER` | Campañas activas con KPIs |
| Log de Feedback Loop | `NOTION_DB_FEEDBACK_LOG` | Diagnóstico → orden → resultado |
| Órdenes Creativas | `NOTION_DB_CREATIVE_ORDERS` | Output del Workflow de Reportes |
| Tendencias Semanales | `NOTION_DB_TRENDS` | Briefing manual del Content Manager |
| Fechas Comerciales por Cliente | `NOTION_DB_COMMERCIAL_DATES` | Lanzamientos, fechas clave |

### Schemas de las DBs

Ver `03-data-model.md` sección "Notion Schemas".

### Rate Limits

- 3 requests/segundo. Implementar `asyncio.Semaphore(3)` en el cliente.
- 429 → backoff exponencial con jitter, máximo 5 reintentos.

### Operaciones que el sistema realiza

- **Read:** lista de clientes activos, OKRs del cliente, grilla actual, órdenes creativas pendientes, tendencias de la semana, fechas comerciales.
- **Write:** crear página en Grilla con estado `Borrador IA`, crear orden creativa, actualizar estado de orden a `applied`, escribir reporte como página hija del cliente.

### Cliente recomendado

`notion-client` oficial (sync) o implementación async custom con `httpx`. Para el prototipo, `notion-client` está bien.

## Meta (Facebook + Instagram + Ads)

### Auth

- Token de larga duración (60 días) por cliente, generado vía Meta Business Suite.
- En `.env`: `META_ACCESS_TOKEN_{CLIENT_SLUG}`.
- Cada cliente requiere también su `META_AD_ACCOUNT_ID_{CLIENT_SLUG}` (formato `act_XXXXXXXXX`).
- IG Business Account ID: `META_IG_ACCOUNT_ID_{CLIENT_SLUG}`.
- FB Page ID: `META_FB_PAGE_ID_{CLIENT_SLUG}`.

### Permisos requeridos del token

```
pages_read_engagement
pages_show_list
instagram_basic
instagram_manage_insights
ads_read
ads_management (solo si se va a optimizar campañas, no en prototipo)
business_management
read_insights
```

### Endpoints relevantes

#### Insights orgánicos de Instagram

- `GET /{ig-user-id}/media` — lista de posts.
- `GET /{ig-media-id}/insights?metric=impressions,reach,engagement,saved,video_views` — métricas por post.
- `GET /{ig-user-id}/insights?metric=follower_count,reach&period=day` — métricas de cuenta.

#### Insights de Facebook

- `GET /{page-id}/posts` — posts de la página.
- `GET /{post-id}/insights?metric=post_impressions,post_engaged_users,post_clicks` — métricas por post.

#### Meta Ads Insights

- `GET /act_{ad-account-id}/insights?fields=spend,impressions,clicks,ctr,cpc,cpm,actions&date_preset=last_14d&level=ad`
- Para campañas: `level=campaign`. Para ad sets: `level=adset`.

#### Hook Rate y Hold Rate (videos/Reels)

- `video_views` (default 3 segundos para IG).
- `video_avg_time_watched`.
- Hook Rate = `video_views / impressions`.
- Hold Rate = `video_avg_time_watched / video_length`.
- Estos se calculan en el sistema, no son métricas nativas.

### Rate Limits

- Meta usa rate limit por app y por usuario, calculado dinámicamente.
- Header `X-Business-Use-Case-Usage` indica % usado.
- Si supera 75%, hacer backoff agresivo.
- 100% → error 4 (rate limit) → esperar mínimo 1 hora.

### Cliente recomendado

`facebook-business` SDK oficial (Python). Más verboso pero maneja paginación y rate limits.

Alternativa: cliente custom con `httpx` async, más control pero más código.

Para el prototipo: SDK oficial.

### Manejo de errores

- Token expirado (error 190) → emitir `logger.warning("meta_token_expired", client_slug=...)`, marcar cliente con `last_extraction_error` en DB.
- Rate limit (error 4 o 17) → backoff exponencial.
- Permission denied (error 200) → log + skip.

## Resumen de Variables `.env`

Estructura recomendada del archivo `.env`:

```env
# Agno / Claude
ANTHROPIC_API_KEY=sk-ant-...

# App
APP_ENV=development
DATABASE_URL=sqlite:///./data/app.db
LOG_LEVEL=INFO

# Notion (global, una sola integración)
NOTION_TOKEN=secret_...
NOTION_DB_CLIENTS=...
NOTION_DB_CONTENT_GRID=...
NOTION_DB_PAID_TRACKER=...
NOTION_DB_FEEDBACK_LOG=...
NOTION_DB_CREATIVE_ORDERS=...
NOTION_DB_TRENDS=...
NOTION_DB_COMMERCIAL_DATES=...

# Por cliente: NIKE
META_ACCESS_TOKEN_NIKE=EAA...
META_AD_ACCOUNT_ID_NIKE=act_123456
META_IG_ACCOUNT_ID_NIKE=17841...
META_FB_PAGE_ID_NIKE=123456789

# Por cliente: ADIDAS (replicar)
META_ACCESS_TOKEN_ADIDAS=...
# etc.
```

## Límites de Caracteres por Plataforma

Tabla a usar como constantes en código (`app/core/constants.py`):

| Plataforma | Caption | Hashtags |
|---|---|---|
| Instagram (post) | 2200 | 30 |
| Instagram (reel) | 2200 | 30 |
| Instagram (story) | 0 (texto sobre imagen) | N/A |
| Facebook | 63206 | sin límite estricto |
| LinkedIn (post) | 3000 | 5 recomendado |
| TikTok | 2200 | 8 recomendado |
| X (Twitter) | 280 | 3 recomendado |
| YouTube (description) | 5000 | 15 |

> Las plataformas no-Meta de la tabla quedan como referencia para el Team
> de Calendarización (que sigue siendo cross-platform por D7 del recorte).
