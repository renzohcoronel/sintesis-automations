"""Parser y validador del naming convention `YYYYMMDD_CLIENTE_PILAR_FORMATO`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from app.core.constants import NAMING_CONVENTION_REGEX

NAMING_RE = re.compile(NAMING_CONVENTION_REGEX)


@dataclass(frozen=True)
class ParsedName:
    publication_date: date
    client_token: str
    pillar_token: str
    format_token: str


def parse(name: str) -> ParsedName:
    """Descompone un nombre que sigue la convención. Lanza ValueError si no matchea."""
    if not NAMING_RE.match(name):
        raise ValueError(f"Naming inválido: {name!r}")
    date_str, client_token, pillar_token, format_token = name.split("_", 3)
    try:
        pub = datetime.strptime(date_str, "%Y%m%d").date()
    except ValueError as exc:
        raise ValueError(f"Fecha inválida en naming {name!r}: {exc}") from exc
    return ParsedName(
        publication_date=pub,
        client_token=client_token,
        pillar_token=pillar_token,
        format_token=format_token,
    )


def is_valid(name: str) -> bool:
    try:
        parse(name)
    except ValueError:
        return False
    return True


def build(
    publication_date: date,
    client_slug: str,
    pillar: str,
    content_format: str,
) -> str:
    return (
        f"{publication_date.strftime('%Y%m%d')}_"
        f"{client_slug.upper()}_{pillar.upper()}_{content_format.upper()}"
    )
