"""Operaciones específicas por DB de Notion (Clientes, Grilla, Tendencias, Fechas)."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.config import settings
from app.services.notion.client import NotionClient


class NotionDatabases:
    """Helpers tipados para CRUD por base de datos."""

    def __init__(self, client: NotionClient | None = None) -> None:
        self.client = client or NotionClient()

    def list_active_clients(self) -> list[dict[str, Any]]:
        if not settings.NOTION_DB_CLIENTS:
            return []
        return self.client.query_database(
            settings.NOTION_DB_CLIENTS,
            filter_={"property": "Active", "checkbox": {"equals": True}},
        )

    def list_weekly_trends(self) -> list[dict[str, Any]]:
        if not settings.NOTION_DB_TRENDS:
            return []
        return self.client.query_database(settings.NOTION_DB_TRENDS)

    def list_commercial_dates(self, client_relation_id: str) -> list[dict[str, Any]]:
        if not settings.NOTION_DB_COMMERCIAL_DATES:
            return []
        return self.client.query_database(
            settings.NOTION_DB_COMMERCIAL_DATES,
            filter_={"property": "Client", "relation": {"contains": client_relation_id}},
        )

    def _piece_properties(
        self,
        *,
        client_relation_id: str | None,
        cycle_relation_id: str | None,
        title: str,
        publication_date: date,
        platform: str,
        pillar: str,
        content_format: str,
        copy: str | None,
        cta: str | None,
        hashtags: list[str],
        design_notes: str | None,
        status: str,
    ) -> dict[str, Any]:
        properties: dict[str, Any] = {
            "Title": {"title": [{"type": "text", "text": {"content": title[:2000]}}]},
            "Date": {"date": {"start": publication_date.isoformat()}},
            "Platform": {"select": {"name": platform}},
            "Pillar": {"select": {"name": pillar}},
            "Format": {"select": {"name": content_format}},
            "Status": {"select": {"name": status}},
            "Hashtags": {
                "rich_text": [
                    {"type": "text", "text": {"content": " ".join(hashtags)[:2000]}}
                ]
            },
        }
        if client_relation_id:
            properties["Client"] = {"relation": [{"id": client_relation_id}]}
        if cycle_relation_id:
            properties["Cycle"] = {"relation": [{"id": cycle_relation_id}]}
        if copy is not None:
            properties["Copy"] = {
                "rich_text": [{"type": "text", "text": {"content": copy[:2000]}}]
            }
        if cta is not None:
            properties["CTA"] = {
                "rich_text": [{"type": "text", "text": {"content": cta[:2000]}}]
            }
        if design_notes is not None:
            properties["Design Notes"] = {
                "rich_text": [{"type": "text", "text": {"content": design_notes[:2000]}}]
            }
        return properties

    def create_content_piece(
        self,
        client_relation_id: str | None,
        cycle_relation_id: str | None,
        title: str,
        publication_date: date,
        platform: str,
        pillar: str,
        content_format: str,
        copy: str | None,
        cta: str | None,
        hashtags: list[str],
        design_notes: str | None,
        status: str = "borrador_ia",
    ) -> dict[str, Any]:
        if not settings.NOTION_DB_CONTENT_GRID:
            raise RuntimeError("NOTION_DB_CONTENT_GRID no configurada")
        properties = self._piece_properties(
            client_relation_id=client_relation_id,
            cycle_relation_id=cycle_relation_id,
            title=title,
            publication_date=publication_date,
            platform=platform,
            pillar=pillar,
            content_format=content_format,
            copy=copy,
            cta=cta,
            hashtags=hashtags,
            design_notes=design_notes,
            status=status,
        )
        return self.client.create_page(
            parent={"database_id": settings.NOTION_DB_CONTENT_GRID},
            properties=properties,
        )

    def update_content_piece(
        self,
        page_id: str,
        *,
        client_relation_id: str | None,
        cycle_relation_id: str | None,
        title: str,
        publication_date: date,
        platform: str,
        pillar: str,
        content_format: str,
        copy: str | None,
        cta: str | None,
        hashtags: list[str],
        design_notes: str | None,
        status: str,
    ) -> dict[str, Any]:
        properties = self._piece_properties(
            client_relation_id=client_relation_id,
            cycle_relation_id=cycle_relation_id,
            title=title,
            publication_date=publication_date,
            platform=platform,
            pillar=pillar,
            content_format=content_format,
            copy=copy,
            cta=cta,
            hashtags=hashtags,
            design_notes=design_notes,
            status=status,
        )
        return self.client.update_page(page_id=page_id, properties=properties)
