---
type: component
name: jobs
path: app/jobs
status: abandoned
confidence: verified
last_verified: 2026-05-03
depends_on: []
depended_by: []
owners: []
tags: [removed]
---

## Purpose

**Removed.** El paquete `app/jobs/` (APScheduler bootstrap + job `biweekly_cycle_generation`) fue eliminado. La generación de grilla se dispara 100% manualmente:

- `POST /triggers/generate-all` (botón en dashboard) — itera todos los clientes activos.
- `POST /clients/{slug}/generate` (form per-cliente) — con `weekly_trends` / `commercial_dates` / `cycle_focus` / `cycle_pillars` opcionales.
- `POST /api/triggers/generate-cycle/{slug}` (API).

Ver [[components/web]] (botón dashboard + form per-cliente) y [[components/api]] (endpoint API).

## Public API

Vacío. Sin código vivo en `app/jobs/`.

## Dependencies

Ninguna.

## Quirks

Ninguno — el subsistema ya no existe.

## Sources

- Eliminación scheduler — branch `feat/ui-admin-fase1`
- [[components/web]] — botón "Generar grilla a todos los clientes activos"
- [[components/api]] — endpoint `/triggers/generate-all` + `/api/triggers/generate-cycle/{slug}`
