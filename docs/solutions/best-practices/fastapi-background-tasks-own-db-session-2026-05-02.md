---
title: "FastAPI BackgroundTasks must open their own SQLAlchemy session"
date: 2026-05-02
category: best-practices
module: app/api/routes
problem_type: best_practice
component: service_object
severity: high
applies_when:
  - Handler uses `BackgroundTasks.add_task(...)` and the task touches the DB
  - Response advertises an ID that the client will immediately poll for
  - The handler depends on a request-scoped session via `Depends(get_db)`
related_components:
  - api
  - db
  - web
tags:
  - fastapi
  - background-tasks
  - sqlalchemy
  - session-management
  - polling
  - race-condition
---

# FastAPI BackgroundTasks must open their own SQLAlchemy session

## Context

`Depends(get_db)` yields a request-scoped `Session` and closes it as soon as the handler returns. `BackgroundTasks` registered with `background_tasks.add_task(...)` run **after** that return, on the same event loop, so any session captured from the request is already closed by the time the task executes. This causes `DetachedInstanceError`, writes that silently disappear, or attempts to talk to a dead connection — all visible as 500s in background log output but invisible to the client, which already received 200.

A second, related trap: if the handler defers the row-creation into the task itself, the response can return `run_id` before the row exists. The client's first poll (typically at 1–2 seconds) hits a `SELECT` that returns nothing and 404s. By the time the row lands, the UI may have already displayed an error.

This pattern came up while building a manual trigger endpoint for a long-running coordinator that the UI polls every two seconds.

## Guidance

Three rules:

1. **The background callable opens its own `SessionLocal()`** and closes it in `finally`. Never close over the request-scoped session.
2. **Pass primitives, not ORM objects, into the task.** `add_task` arguments survive the request boundary; ORM-attached objects do not.
3. **Insert any row the client will immediately poll for synchronously in the handler**, before `add_task`. The DB write must be visible by the time the response returns the ID.

The background task is responsible for the whole lifecycle of *its own* session: open, use, close. If the orchestrator can leave the run in an inconsistent state (e.g. `running` forever after a crash), wrap the body in `try/except` and mark the run failed before `finally`.

## Why This Matters

Without rule 1: tasks crash on first DB access. Failures are invisible because the HTTP response already succeeded.

Without rule 2: every attempt to use the ORM object inside the task raises `DetachedInstanceError`. Even read-only access to lazy-loaded relationships fails.

Without rule 3: the polling endpoint 404s on the first hits because the row hasn't landed. UIs end up with disable-the-button-with-a-timer hacks; the cleaner fix is to make the row exist by the time the response goes out.

The fundamental tension is that `Depends(get_db)` and `BackgroundTasks` are both convenience features, but their lifecycles don't compose. FastAPI's docs note this in passing; the failure mode is loud in dev once you trigger a real task, but quiet in code review.

## When to Apply

- Any FastAPI handler that dispatches a `BackgroundTask` touching the DB.
- **Doubly so** when the response returns an ID the client will poll.
- Also applies if you swap `BackgroundTasks` for `asyncio.create_task` — same lifecycle pitfall.
- Does NOT apply when the background work is purely CPU/network and never touches the ORM.

If the workload grows beyond a single in-process task, migrate to an external worker (`arq`, `celery`, `dramatiq`). Those have their own session-management story; the rules above stop applying once you cross the process boundary.

## Examples

The shape that works, from `app/api/routes/ui/triggers.py`:

```python
from fastapi import BackgroundTasks, Depends, Form
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.services.strategy_runner import create_agent_run_for_strategy
from app.db.repositories import agent_run_repo, client_repo
from app.db.session import SessionLocal


async def _run_strategy_in_background(
    *,
    run_id: int,
    client_id: int,
    weekly_trends: list[dict[str, object]],
) -> None:
    """Background entry point. Owns its session end-to-end."""
    db_bg = SessionLocal()
    try:
        await run_strategy_coordinator(
            db_bg,
            client_id,
            agent_run_id=run_id,
            weekly_trends=weekly_trends,
        )
    except Exception as exc:  # noqa: BLE001
        # Defense-in-depth: if the coordinator raised before marking the
        # run failed, do it here so the polling client doesn't see
        # `running` forever.
        agent_run_repo.mark_failed(db_bg, run_id, str(exc))
    finally:
        db_bg.close()


@router.post("/clients/{client_slug}/generate")
def trigger_generate_ui(
    client_slug: str,
    background_tasks: BackgroundTasks,
    weekly_trends_json: str = Form(""),
    db: Session = Depends(get_db),
):
    client = client_repo.get_by_slug(db, client_slug)
    weekly_trends = _parse_weekly_trends_json(weekly_trends_json)

    # 1) Insert the row the client will poll for, SYNCHRONOUSLY, on the
    #    request-scoped session. Now the row is committed and visible.
    run = create_agent_run_for_strategy(
        db,
        client_id=client.id,
        client_slug=client.slug,
        weekly_trends=weekly_trends,
    )

    # 2) Hand off only primitive IDs to the background task. Never `run`
    #    itself, never `db`.
    background_tasks.add_task(
        _run_strategy_in_background,
        run_id=run.id,
        client_id=client.id,
        weekly_trends=weekly_trends,
    )

    # Response goes out with run.id already persisted; first poll succeeds.
    return render_polling_partial(run_id=run.id)
```

The shape that breaks (don't ship this):

```python
# Anti-pattern — looks innocent in review.
@router.post("/clients/{client_slug}/generate")
async def trigger_bad(
    client_slug: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),  # <-- closed when handler returns
):
    async def task():
        # 1. `db` is closed here — DetachedInstanceError on any ORM access.
        # 2. Even if it weren't, creating `run` here means the row doesn't
        #    exist yet when the client gets the response and polls.
        run = agent_run_repo.create(db, ...)
        await run_strategy_coordinator(db, ..., agent_run_id=run.id)

    background_tasks.add_task(task)
    return {"status": "started"}  # No run_id to return — client has nothing to poll
```

A small reusable wrapper helps when you have multiple endpoints with this shape:

```python
from collections.abc import Awaitable, Callable
from typing import ParamSpec

P = ParamSpec("P")

def with_own_session(
    func: Callable[P, Awaitable[None]],
) -> Callable[P, Awaitable[None]]:
    """Decorator: the wrapped coroutine receives a fresh SessionLocal()
    and is guaranteed to close it. First positional arg should be `db`."""
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
        db_bg = SessionLocal()
        try:
            await func(db_bg, *args, **kwargs)  # type: ignore[arg-type]
        finally:
            db_bg.close()
    return wrapper
```

## Related

- `brain/components/api.md` — FastAPI route layer conventions.
- `brain/components/db.md` — SQLAlchemy session lifecycle in this project.
- `brain/components/web.md` — concrete consumer (UI polling endpoint).
- FastAPI docs on [Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/) — note the brief warning about resource lifecycle.
