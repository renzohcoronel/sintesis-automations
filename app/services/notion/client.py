"""Wrapper del cliente Notion con rate limit (3 rps) + backoff exponencial.

Usa el SDK oficial `notion-client` (sync) detrás de un Semaphore para limitar
concurrencia. Para el prototipo es suficiente; si Notion deja de servir, reportar.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from threading import Semaphore
from typing import Any, TypeVar, cast

from notion_client import Client as NotionSDK
from notion_client.errors import APIResponseError, HTTPResponseError

from app.config import settings
from app.core.exceptions import ConfigurationError, ExternalServiceError
from app.core.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T")

_RATE_LIMIT = Semaphore(3)  # 3 requests/seg compartidos en proceso
_MAX_RETRIES = 5
_BASE_BACKOFF_SECONDS = 1.0


class NotionClient:
    """Wrapper unificado: gestión de rate limit + reintentos sobre el SDK."""

    def __init__(self, token: str | None = None) -> None:
        self._token = token or settings.NOTION_TOKEN
        if not self._token:
            raise ConfigurationError("NOTION_TOKEN no configurado")
        self._sdk = NotionSDK(auth=self._token)

    def _execute(self, op: Callable[[], T]) -> T:
        attempt = 0
        while True:
            with _RATE_LIMIT:
                try:
                    return op()
                except APIResponseError as exc:
                    status = getattr(exc, "status", None)
                    if status == 429 and attempt < _MAX_RETRIES:
                        backoff = _BASE_BACKOFF_SECONDS * (2**attempt)
                        logger.warning(
                            "notion_rate_limited", attempt=attempt, backoff_seconds=backoff
                        )
                        time.sleep(backoff)
                        attempt += 1
                        continue
                    raise ExternalServiceError("notion", str(exc)) from exc
                except HTTPResponseError as exc:
                    raise ExternalServiceError("notion", str(exc)) from exc

    def query_database(
        self,
        database_id: str,
        filter_: dict[str, Any] | None = None,
        page_size: int = 100,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            kwargs: dict[str, Any] = {"database_id": database_id, "page_size": page_size}
            if filter_:
                kwargs["filter"] = filter_
            if cursor:
                kwargs["start_cursor"] = cursor
            kw = kwargs

            def _do_query(local_kw: dict[str, Any] = kw) -> dict[str, Any]:
                return cast(dict[str, Any], self._sdk.databases.query(**local_kw))  # type: ignore[attr-defined]

            response = self._execute(_do_query)
            results.extend(response.get("results", []))
            if not response.get("has_more"):
                break
            cursor = response.get("next_cursor")
        return results

    def create_page(
        self,
        parent: dict[str, Any],
        properties: dict[str, Any],
        children: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {"parent": parent, "properties": properties}
        if children:
            kwargs["children"] = children
        return self._execute(lambda: cast(dict[str, Any], self._sdk.pages.create(**kwargs)))

    def update_page(self, page_id: str, properties: dict[str, Any]) -> dict[str, Any]:
        return self._execute(
            lambda: cast(
                dict[str, Any],
                self._sdk.pages.update(page_id=page_id, properties=properties),
            )
        )

    def retrieve_database(self, database_id: str) -> dict[str, Any]:
        return self._execute(
            lambda: cast(dict[str, Any], self._sdk.databases.retrieve(database_id=database_id))
        )

    def health_check(self) -> dict[str, Any]:
        """Verifica que el token y la DB de Clientes son accesibles."""
        if not settings.NOTION_DB_CLIENTS:
            return {"ok": False, "service": "notion", "error": "NOTION_DB_CLIENTS missing"}
        try:
            self.retrieve_database(settings.NOTION_DB_CLIENTS)
        except (ExternalServiceError, ConfigurationError) as exc:
            return {"ok": False, "service": "notion", "error": str(exc)}
        return {"ok": True, "service": "notion"}
