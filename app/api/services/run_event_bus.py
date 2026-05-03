"""Bus de eventos en memoria por agent_run_id.

El productor (workflow corriendo en un BackgroundTask) publica cada evento
de Agno (StepStarted, StepCompleted, etc.) y los consumidores SSE drenan
una `asyncio.Queue` propia. Multi-suscriptor: si dos browsers miran el
mismo run, ambos reciben los mismos eventos.

Limitaciones aceptadas:
- Solo funciona en single-worker. Hoy la app está atada a workers=1
  (SQLite ya lo exige). Migrar a Redis cuando escalemos.
- Drop-on-full: si un consumidor lento llena la queue, perdemos eventos
  para ese consumidor (no para los demás). El cliente debe tolerar gaps.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any

logger = logging.getLogger(__name__)

_QUEUE_MAX_SIZE = 500
_SENTINEL: Any = None  # encolar None = "el run terminó, cerrá el stream"


class RunEventBus:
    def __init__(self) -> None:
        self._subs: dict[int, list[asyncio.Queue[Any]]] = {}

    def subscribe(self, run_id: int) -> asyncio.Queue[Any]:
        queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=_QUEUE_MAX_SIZE)
        self._subs.setdefault(run_id, []).append(queue)
        return queue

    def unsubscribe(self, run_id: int, queue: asyncio.Queue[Any]) -> None:
        queues = self._subs.get(run_id)
        if not queues:
            return
        with contextlib.suppress(ValueError):
            queues.remove(queue)
        if not queues:
            self._subs.pop(run_id, None)

    def publish(self, run_id: int, event: Any) -> None:
        for queue in list(self._subs.get(run_id, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                logger.warning("run_event_bus_queue_full", extra={"run_id": run_id})

    def close(self, run_id: int) -> None:
        """Avisa a todos los consumidores que el run terminó."""
        for queue in list(self._subs.get(run_id, ())):
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(_SENTINEL)


bus = RunEventBus()
