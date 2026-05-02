"""Parsers de Notion blocks/properties → tipos primitivos."""

from __future__ import annotations

from datetime import date
from typing import Any


def parse_title(prop: dict[str, Any]) -> str:
    items = prop.get("title", [])
    return "".join(item.get("plain_text", "") for item in items)


def parse_rich_text(prop: dict[str, Any]) -> str:
    items = prop.get("rich_text", [])
    return "".join(item.get("plain_text", "") for item in items)


def parse_select(prop: dict[str, Any]) -> str | None:
    sel = prop.get("select")
    return sel.get("name") if sel else None


def parse_multi_select(prop: dict[str, Any]) -> list[str]:
    return [item.get("name", "") for item in prop.get("multi_select", [])]


def parse_checkbox(prop: dict[str, Any]) -> bool:
    return bool(prop.get("checkbox", False))


def parse_relation_ids(prop: dict[str, Any]) -> list[str]:
    return [item.get("id", "") for item in prop.get("relation", [])]


def parse_date(prop: dict[str, Any]) -> date | None:
    payload = prop.get("date")
    if not payload:
        return None
    start = payload.get("start")
    if not start:
        return None
    return date.fromisoformat(start[:10])


def parse_number(prop: dict[str, Any]) -> float | None:
    val = prop.get("number")
    return float(val) if val is not None else None


def parse_url(prop: dict[str, Any]) -> str | None:
    url = prop.get("url")
    return str(url) if url else None
