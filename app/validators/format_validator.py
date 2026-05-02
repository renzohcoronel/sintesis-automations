"""Validador determinístico de formato por plataforma."""

from __future__ import annotations

import re

from app.core.constants import PLATFORM_LIMITS
from app.schemas.content_piece import ContentPiece
from app.schemas.validation import ValidationResult
from app.validators import naming_parser

URL_REGEX = re.compile(r"https?://[^\s]+")
INVALID_HASHTAG_CHARS = re.compile(r"[^A-Za-z0-9_]")


def validate_format(piece: ContentPiece, client_slug: str | None = None) -> ValidationResult:
    """Valida límites de plataforma, naming y URLs presentes en el copy/cta."""
    violations: list[str] = []

    limits = PLATFORM_LIMITS.get(piece.platform)
    if limits is None:
        return ValidationResult(
            is_valid=False,
            violations=[f"Plataforma desconocida: {piece.platform}"],
        )

    if piece.copy is not None and len(piece.copy) > limits["copy_max"]:
        violations.append(
            f"Copy excede {limits['copy_max']} chars (tiene {len(piece.copy)})"
        )

    if len(piece.hashtags) > limits["hashtags_max"]:
        violations.append(
            f"Hashtags exceden {limits['hashtags_max']} (tiene {len(piece.hashtags)})"
        )

    for tag in piece.hashtags:
        clean = tag.lstrip("#")
        if not clean:
            violations.append("Hashtag vacío")
            continue
        if INVALID_HASHTAG_CHARS.search(clean):
            violations.append(f"Hashtag con caracteres inválidos: '{tag}'")

    if piece.title:
        try:
            parsed = naming_parser.parse(piece.title)
        except ValueError as exc:
            violations.append(f"Naming inválido: {exc}")
        else:
            if parsed.publication_date != piece.date:
                violations.append(
                    f"Fecha del naming ({parsed.publication_date}) "
                    f"no coincide con piece.date ({piece.date})"
                )
            if client_slug and parsed.client_token != client_slug.upper():
                violations.append(
                    f"Slug del naming ({parsed.client_token}) "
                    f"no coincide con cliente ({client_slug.upper()})"
                )

    for text in (piece.copy, piece.cta):
        if text is None:
            continue
        for url in URL_REGEX.findall(text):
            # validación trivial: debe parsear como URL absoluta sin espacios
            if " " in url or "." not in url:
                violations.append(f"URL malformada: {url}")

    return ValidationResult(is_valid=not violations, violations=violations)
