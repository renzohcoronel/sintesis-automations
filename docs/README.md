# Agencia Marketing - Sistema Multi-Agente con Agno

Sistema de agentes de IA para automatizar la calendarización de contenido y el reporting de performance en una agencia de marketing digital.

## Contexto del Proyecto

La agencia opera bajo un protocolo de flujo de trabajo de 9 fases. Este sistema automatiza dos de esas fases mediante agentes de IA construidos con [Agno](https://www.agno.com/):

- **Fase 6 + 7 (Reporting):** Workflow secuencial que extrae datos de plataformas, diagnostica performance, genera órdenes creativas y produce el draft del reporte mensual.
- **Fase 4 (Calendarización):** Team de agentes que planifica grilla quincenal, redacta copies, valida contra el Brand Vault y deja todo listo en Notion para aprobación humana.

Ambos sistemas se retroalimentan: las órdenes creativas del Workflow de Reportes alimentan al Team de Calendarización del siguiente ciclo.

## Stack Técnico

- **Agno** (>=2.0) como framework de agentes y runtime (AgentOS).
- **Claude** (`claude-opus-4-7`) como modelo principal.
- **FastAPI** servido por AgentOS.
- **SQLite** + **SQLAlchemy** para persistencia (cambio a Postgres en producción).
- **LanceDB** local como vector store para Brand Vaults.
- **Python 3.11+**, gestión de deps con `uv` o `pip`.

## Estructura de la Documentación

Esta especificación está dividida en 6 documentos. Léelos en este orden:

1. **`01-requirements.md`** — Requerimientos funcionales detallados de cada agente, inputs, outputs, lógica de decisión y reglas duras.
2. **`02-integrations.md`** — Especificación de cada integración externa (Notion, Meta, Google, Slack), endpoints, auth, rate limits.
3. **`03-data-model.md`** — Modelo de datos: tablas SQLite, schemas de Notion, estructura del Brand Vault, formato de credenciales.
4. **`04-project-structure.md`** — Estructura de carpetas FastAPI-way, módulos por responsabilidad, convenciones de código.
5. **`05-agents-spec.md`** — Definición de cada agente: rol, herramientas, prompts base, schemas de input/output.
6. **`06-implementation-plan.md`** — Plan de implementación incremental, orden de construcción, criterios de aceptación por hito.

## Instrucciones para Claude Code

Al construir este proyecto:

- Respeta estrictamente la estructura de carpetas definida en `04-project-structure.md`.
- Cada agente debe estar aislado en su módulo, con su propio archivo de prompts versionables (Markdown, no strings hardcoded).
- Las credenciales SOLO se leen vía `pydantic-settings` desde `.env`. Nunca hardcodear.
- Las "reglas duras" (validadores de Brand Compliance, parsers de naming, límites de plataforma) se implementan como funciones puras de Python, NO como instrucciones al LLM.
- El LLM se usa para generación, razonamiento y diagnóstico. La validación determinística la hace código.
- Toda llamada a APIs externas pasa por una capa `services/` que abstrae el cliente HTTP. Los agentes no llaman APIs directamente.
- Persistir todo el estado relevante: una corrida del agente debe ser auditable después.
- Type hints en todo. `mypy --strict` debe pasar.
- Tests unitarios solo para las reglas duras y los parsers. No tests de los agentes en este prototipo.

## Fuera de Alcance del Prototipo

Está documentado pero NO se implementa en esta iteración:

- CI/CD.
- Deployment (lo gestiona el dev manualmente).
- RBAC y multi-tenancy estricto.
- Vault de secretos.
- Webhooks de Notion (se hace pull manual o por cron simple).
- Publicación automática en Metricool/Later.
- Generación de Google Slides / Canva (el reporte sale en Markdown).
- Evals automatizados de agentes.
- Auditoría inmutable.
- UI custom (se usa AgentOS UI default).
