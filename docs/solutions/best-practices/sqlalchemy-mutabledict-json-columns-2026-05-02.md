---
title: "MutableDict.as_mutable(JSON) para columnas JSON en SQLAlchemy 2.0"
date: 2026-05-02
category: best-practices
module: app/db/models
problem_type: best_practice
component: database
severity: medium
applies_when:
  - "Una columna SQLAlchemy usa el tipo JSON (o JSONB) y guarda un dict/list mutable"
  - "El código de la app necesita actualizar campos individuales del JSON (no solo reemplazarlo entero)"
  - "Querés evitar que callers tengan que recordar reasignar el dict completo o llamar flag_modified() en cada mutación"
related_components:
  - api
  - db
tags:
  - sqlalchemy
  - mutabledict
  - json-column
  - change-tracking
  - orm
  - persistence
  - python
  - best-practice
---

# MutableDict.as_mutable(JSON) para columnas JSON en SQLAlchemy 2.0

## Context

SQLAlchemy 2.0 detecta cambios en columnas comparando la **identidad** del objeto Python asignado al atributo, no su contenido. Para tipos escalares (`str`, `int`, `bool`) eso es trivial: cualquier reasignación cambia la identidad. Para columnas `JSON` mapeadas a `dict` o `list`, el problema es sutil: el ORM guarda una referencia al dict cargado desde la base. Si el código muta ese dict in-place (`run.metadata_json["x"] = y`, `run.tags.append("foo")`), la identidad del objeto **no cambia** — sigue siendo el mismo dict —, así que el `UnitOfWork` no marca la instancia como dirty y `session.commit()` no emite ningún `UPDATE`.

El gap apareció en `app/db/repositories/agent_run_repo.py::attach_cycle_id`. La solución defensiva inicial era hacer dict-copy + reasignación (`run.metadata_json = {**run.metadata_json, "cycle_id": ...}`) para forzar nueva identidad. Funciona, pero deja una trampa: cualquier dev futuro que escriba `run.metadata_json["foo"] = "bar"` directamente perderá el cambio sin error visible. La fricción es tener que recordar — y comunicar — un patrón no idiomático en cada call site.

## Guidance

Usar **`MutableDict.as_mutable(JSON)`** para toda columna `JSON` tipo dict, y **`MutableList.as_mutable(JSON)`** para toda columna `JSON` tipo lista. Estos wrappers de `sqlalchemy.ext.mutable` envuelven el contenedor y emiten `flag_modified` automáticamente ante cualquier `__setitem__`, `__delitem__`, `update`, `pop`, `append`, `extend`, etc.

Convive sin fricción con `default=dict` / `default=list`: el wrapper se aplica al cargar/asignar, no al construir el default.

```python
from sqlalchemy import JSON
from sqlalchemy.ext.mutable import MutableDict, MutableList
from sqlalchemy.orm import Mapped, mapped_column

metadata_json: Mapped[dict[str, Any]] = mapped_column(
    MutableDict.as_mutable(JSON), default=dict
)
tags: Mapped[list[str]] = mapped_column(
    MutableList.as_mutable(JSON), default=list
)
```

**Alternativas inferiores:**

- `flag_modified(instance, "column")` manual: requiere disciplina en cada mutación, fácil de olvidar, ruidoso.
- Dict-copy + reasignación (`obj.col = {**obj.col, ...}`): funciona pero es no idiomático, copia innecesariamente, y no protege contra el siguiente dev que escriba el patrón natural.
- `JSONB` en Postgres no resuelve esto — el problema vive en el lado Python del ORM, no en la representación SQL.

## Why This Matters

Si no se usa `MutableDict`/`MutableList`, los bugs son **silenciosos**: no hay excepción, no hay warning, los logs muestran un `commit()` exitoso, y el cambio simplemente nunca llegó a la DB. El siguiente `SELECT` devuelve el valor anterior, lo que típicamente se diagnostica primero como "bug del cliente HTTP", "race condition" o "cache stale" antes de mirar el ORM. Horas perdidas.

El compromiso de performance es **marginal**: el tracking se ejecuta en operaciones de escritura sobre el dict/list ya cargado en memoria — no hay round-trip extra, no hay copia. Para columnas JSON que reciben unas pocas mutaciones por request, el overhead es no medible.

## When to Apply

- Cualquier `mapped_column(JSON)` cuyo tipo Python sea `dict[...]` o `list[...]` y donde el código pueda querer mutarlo in-place.
- Columnas como `metadata_json`, `tags`, `overridden_violations`, `findings`, `config` — todo lo que conceptualmente es un payload mutable.
- Antes de exponer un repo a múltiples call sites: el wrapper hace que la API "haga lo obvio" sin contratos implícitos.
- **No aplica** a JSON columns que se reasignan siempre completas (ej. snapshots inmutables) — ahí no hay diferencia, pero tampoco daño en agregarlo defensivamente.

## Examples

**Antes — sin `MutableDict`, con patrón defensivo en el repo:**

```python
# app/db/models/agent_run.py
metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

# app/db/repositories/agent_run_repo.py
def attach_cycle_id(db: Session, run_id: int, cycle_id: int) -> AgentRun | None:
    run = db.get(AgentRun, run_id)
    if run is None:
        return None
    # Dict-copy + reasignación forzada para que el ORM detecte el cambio.
    metadata = dict(run.metadata_json or {})
    metadata["cycle_id"] = cycle_id
    run.metadata_json = metadata
    db.commit()
    db.refresh(run)
    return run
```

**Después — con `MutableDict`, el caller muta in-place sin pensar:**

```python
# app/db/models/agent_run.py
from sqlalchemy.ext.mutable import MutableDict

metadata_json: Mapped[dict[str, Any]] = mapped_column(
    MutableDict.as_mutable(JSON), default=dict
)

# app/db/repositories/agent_run_repo.py
def attach_cycle_id(db: Session, run_id: int, cycle_id: int) -> AgentRun | None:
    run = db.get(AgentRun, run_id)
    if run is None:
        return None
    run.metadata_json["cycle_id"] = cycle_id  # idiomático y seguro
    db.commit()
    db.refresh(run)
    return run
```

**Bug silencioso sin el wrapper:**

```python
run = db.get(AgentRun, run_id)
run.metadata_json["status_detail"] = "retrying"  # mutación in-place
db.commit()  # NO emite UPDATE — la identidad del dict no cambió
# Siguiente request: status_detail no está. Ningún error.
```

Con `MutableDict.as_mutable(JSON)` ese mismo código emite el `UPDATE` correcto.

## Related

- [`fastapi-background-tasks-own-db-session-2026-05-02.md`](./fastapi-background-tasks-own-db-session-2026-05-02.md) — otra trampa de SQLAlchemy en este repo: BackgroundTasks que mantienen referencia a una sesión cerrada. Mismo dominio (ORM lifecycle), modo de falla complementario.
- `brain/components/db.md` — convenciones de modelos y repos en este proyecto.
- SQLAlchemy docs: [Mutable column types](https://docs.sqlalchemy.org/en/20/orm/extensions/mutable.html).
